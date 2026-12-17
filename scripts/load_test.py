"""Load test (NFR-2): 100 payments per second for 1 minute against the mock billers.

    python scripts/load_test.py                      # app on http://localhost:8000
    python scripts/load_test.py --rate 100 --duration 60 --base-url http://host:8000

It needs a running PayLink (``docker compose up``, or ``uvicorn app.main:app``)
and the admin login (ADMIN_PHONE / ADMIN_PASSWORD, default: the demo admin).

1. Setup: makes sure the three mock billers ElectroCo, AquaCo and TopUpNet each
   have a service, then registers and tops up enough customers. A customer may
   make only 5 payments a minute (fraud velocity rule), so the payments are
   spread over many customers instead of switching the rule off.
2. Load: sends POST /payments at a fixed rate for the whole duration (an open
   loop). Each request goes out on schedule even if earlier ones have not
   answered yet, so a slow server cannot quietly lower the load.
3. Report: latency percentiles, throughput, HTTP codes and payment statuses,
   written to docs/load-test/ as JSON and Markdown.

The test passes when the requests were sent at the target rate and every payment
was accepted: 201 with COMPLETED (ElectroCo, AquaCo) or SENT_TO_BILLER (TopUpNet,
which answers later by callback).
"""
import argparse
import asyncio
import json
import os
import platform
import random
import statistics
import sys
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import httpx

BILLERS = [  # code as the integration factory knows it, display name, protocol
    ("ELECTROCO", "ElectroCo", "REST"),
    ("AQUACO", "AquaCo", "SOAP"),
    ("TOPUPNET", "TopUpNet", "REST"),
]
OK_STATUSES = {"COMPLETED", "SENT_TO_BILLER"}
PASSWORD = "load-test-pass-1"
AMOUNT = "50.00"
PER_CUSTOMER = 4  # stays under the velocity rule of 5 payments a minute


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--base-url", default=os.getenv("BASE_URL", "http://localhost:8000"))
    parser.add_argument("--rate", type=float, default=100, help="payments per second")
    parser.add_argument("--duration", type=float, default=60, help="seconds")
    parser.add_argument("--timeout", type=float, default=30, help="seconds per request")
    parser.add_argument("--out", default="docs/load-test", help="folder for the results")
    parser.add_argument("--label", default="", help="describes the stack, for the report")
    return parser.parse_args()


async def call(client, method, path, token=None, expect=(200, 201), **kwargs):
    headers = kwargs.pop("headers", {})
    if token:
        headers["Authorization"] = f"Bearer {token}"
    response = await client.request(method, path, headers=headers, **kwargs)
    if response.status_code not in expect:
        sys.exit(f"setup failed: {method} {path} -> {response.status_code} {response.text}")
    return response.json()


async def login(client, phone, password):
    body = {"phone": phone, "password": password}
    return (await call(client, "POST", "/auth/login", json=body))["token"]


async def setup_services(client, admin):
    """One service per mock biller; reuses them if an earlier run created them."""
    existing = {
        b["code"].upper(): b for b in await call(client, "GET", "/catalog/billers")
    }
    services = []
    for code, name, protocol in BILLERS:
        biller = existing.get(code)
        if biller is None:
            biller = await call(client, "POST", "/admin/billers", admin, json={
                "code": code, "name": name, "protocol": protocol})
            biller["services"] = []
        usable = [
            s for s in biller["services"]
            if float(s["min_amount"]) <= float(AMOUNT) <= float(s["max_amount"])
            and s.get("input_fields") == ["customer_number"]
        ]
        if usable:
            service = usable[0]
        else:
            service = await call(
                client, "POST", f"/admin/billers/{biller['id']}/services", admin,
                json={"name": f"{name} load test", "min_amount": "5.00",
                      "max_amount": "10000.00", "input_fields": ["customer_number"]})
        services.append((name, service["id"]))
    return services


async def setup_customers(client, count, parallel=20):
    """Registers, logs in and tops up `count` customers; returns their tokens."""
    run = random.randrange(1000)
    limit = asyncio.Semaphore(parallel)
    tokens = []

    async def one(i):
        phone = f"015{run:03d}{i:05d}"
        async with limit:
            await call(client, "POST", "/accounts", json={
                "full_name": f"Load Customer {i}", "phone": phone, "password": PASSWORD})
            token = await login(client, phone, PASSWORD)
            await call(client, "POST", "/wallet/top-ups", token, json={
                "amount": "1000.00", "card_number": "4111111111111111"})
            tokens.append(token)
            if len(tokens) % 250 == 0:
                print(f"  {len(tokens)}/{count} customers ready", flush=True)

    await asyncio.gather(*(one(i) for i in range(count)))
    return tokens


async def pay(client, n, token, service_name, service_id, run_id, timeout, results):
    body = {
        "service_id": service_id,
        "fields": {"customer_number": f"0101{n:07d}"},
        "amount": AMOUNT,
    }
    headers = {"Authorization": f"Bearer {token}", "Idempotency-Key": f"load-{run_id}-{n}"}
    started = time.perf_counter()
    result = {"n": n, "biller": service_name, "sent_at": started}
    try:
        response = await client.post("/payments", json=body, headers=headers, timeout=timeout)
        result["http"] = response.status_code
        if response.status_code == 201:
            data = response.json()
            result["status"] = data["status"]
            result["reason"] = data.get("failure_reason")
        else:
            result["status"] = None
            result["reason"] = response.text[:200]
    except httpx.HTTPError as error:
        result["http"] = None
        result["status"] = None
        result["reason"] = type(error).__name__
    result["latency_ms"] = (time.perf_counter() - started) * 1000
    result["done_at"] = time.perf_counter()
    results.append(result)


async def run_load(client, tokens, services, rate, duration, timeout):
    total = int(rate * duration)
    run_id = random.randrange(10**9)
    results, tasks = [], []
    start = time.perf_counter()
    for n in range(total):
        due = start + n / rate
        delay = due - time.perf_counter()
        if delay > 0:
            await asyncio.sleep(delay)
        token = tokens[n % len(tokens)]
        name, service_id = services[n % len(services)]
        tasks.append(asyncio.create_task(
            pay(client, n, token, name, service_id, run_id, timeout, results)))
        if n and n % int(rate * 10) == 0:
            print(f"  {n}/{total} sent, {len(results)} answered", flush=True)
    sending_seconds = time.perf_counter() - start
    await asyncio.gather(*tasks)
    return results, start, sending_seconds, time.perf_counter() - start


def percentile(values, p):
    if not values:
        return None
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, round(p / 100 * len(ordered)) - 1))
    return ordered[index]


def latency_summary(values):
    if not values:
        return {}
    return {
        "min": round(min(values), 1),
        "mean": round(statistics.fmean(values), 1),
        "p50": round(percentile(values, 50), 1),
        "p90": round(percentile(values, 90), 1),
        "p95": round(percentile(values, 95), 1),
        "p99": round(percentile(values, 99), 1),
        "max": round(max(values), 1),
    }


def summarise(args, results, start, sending_seconds, total_seconds):
    target = int(args.rate * args.duration)
    for r in results:
        r["ok"] = r["http"] == 201 and r["status"] in OK_STATUSES
    accepted = [r for r in results if r["ok"]]
    per_second = Counter(int(r["done_at"] - start) for r in accepted)
    in_window = [per_second.get(s, 0) for s in range(int(args.duration))]
    by_biller = {}
    for name in sorted({r["biller"] for r in results}):
        mine = [r for r in results if r["biller"] == name]
        by_biller[name] = {
            "sent": len(mine),
            "accepted": sum(1 for r in mine if r["ok"]),
            "statuses": dict(Counter(str(r["status"]) for r in mine)),
            "latency_ms": latency_summary([r["latency_ms"] for r in mine]),
        }
    send_rate = len(results) / sending_seconds if sending_seconds else 0
    passed = (
        len(results) == target
        and len(accepted) == target
        and send_rate >= args.rate * 0.98
    )
    return {
        "label": args.label,
        "date": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "base_url": args.base_url,
        "client": f"Python {platform.python_version()}, httpx {httpx.__version__}, "
                  f"{platform.system()} {platform.release()}",
        "target": {"rate_per_second": args.rate, "duration_seconds": args.duration,
                   "payments": target},
        "sent": len(results),
        "accepted": len(accepted),
        "error_rate_percent": round(100 * (1 - len(accepted) / max(1, len(results))), 3),
        "send_rate_per_second": round(send_rate, 2),
        "sending_seconds": round(sending_seconds, 2),
        "total_seconds_including_last_answers": round(total_seconds, 2),
        "accepted_per_second_in_window": {
            "mean": round(statistics.fmean(in_window), 1) if in_window else 0,
            "min": min(in_window) if in_window else 0,
            "max": max(in_window) if in_window else 0,
        },
        "http_codes": dict(Counter(str(r["http"]) for r in results)),
        "payment_statuses": dict(Counter(str(r["status"]) for r in results)),
        "failure_reasons": dict(Counter(
            r["reason"] for r in results if not r["ok"]).most_common(10)),
        "latency_ms": latency_summary([r["latency_ms"] for r in results]),
        "by_biller": by_biller,
        "passed": passed,
    }


def markdown(s):
    lat = s["latency_ms"]
    rows = "\n".join(
        f"| {name} | {b['sent']} | {b['accepted']} | "
        f"{b['latency_ms'].get('p50')} | {b['latency_ms'].get('p95')} | "
        f"{b['latency_ms'].get('p99')} | "
        + ", ".join(f"{k} {v}" for k, v in b["statuses"].items()) + " |"
        for name, b in s["by_biller"].items()
    )
    codes = ", ".join(f"{k}: {v}" for k, v in s["http_codes"].items())
    reasons = "\n".join(f"- {v} x {k}" for k, v in s["failure_reasons"].items()) or "- none"
    return f"""# Load test run: {s['date']}

**Result: {'PASSED' if s['passed'] else 'FAILED'}** ({s['label'] or 'no label'})

| Measure | Value |
|---|---|
| Target | {s['target']['rate_per_second']:g} payments/s for {s['target']['duration_seconds']:g} s = {s['target']['payments']} payments |
| Sent | {s['sent']} in {s['sending_seconds']} s ({s['send_rate_per_second']} /s) |
| Accepted (201, COMPLETED or SENT_TO_BILLER) | {s['accepted']} ({100 - s['error_rate_percent']:.2f}%) |
| Accepted per second during the minute | mean {s['accepted_per_second_in_window']['mean']}, min {s['accepted_per_second_in_window']['min']}, max {s['accepted_per_second_in_window']['max']} |
| Last answer after | {s['total_seconds_including_last_answers']} s |
| Latency (ms) | p50 {lat.get('p50')}, p90 {lat.get('p90')}, p95 {lat.get('p95')}, p99 {lat.get('p99')}, max {lat.get('max')} |
| HTTP codes | {codes} |
| Server | {s['base_url']} |
| Client | {s['client']} |

| Biller | Sent | Accepted | p50 ms | p95 ms | p99 ms | Statuses |
|---|---|---|---|---|---|---|
{rows}

Failure reasons:
{reasons}
"""


async def main():
    args = parse_args()
    target = int(args.rate * args.duration)
    customers = -(-target // PER_CUSTOMER)
    limits = httpx.Limits(max_connections=1000, max_keepalive_connections=1000)
    async with httpx.AsyncClient(base_url=args.base_url, limits=limits,
                                 timeout=args.timeout) as client:
        print(f"setup: billers and {customers} customers at {args.base_url}", flush=True)
        admin = await login(client, os.getenv("ADMIN_PHONE", "01000000000"),
                            os.getenv("ADMIN_PASSWORD", "paylink-admin-1"))
        services = await setup_services(client, admin)
        tokens = await setup_customers(client, customers)
        print(f"load: {args.rate:g} payments/s for {args.duration:g} s", flush=True)
        results, start, sending, total = await run_load(
            client, tokens, services, args.rate, args.duration, args.timeout)

    summary = summarise(args, results, start, sending, total)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    (out / f"run-{stamp}.json").write_text(json.dumps(summary, indent=2) + "\n")
    (out / f"run-{stamp}.md").write_text(markdown(summary), encoding="utf-8")
    print(markdown(summary))
    print(f"results written to {out}/run-{stamp}.json and .md")
    sys.exit(0 if summary["passed"] else 1)


if __name__ == "__main__":
    asyncio.run(main())
