"""Pays one bill through the running stack: login, top up, inquiry, pay, repeat,
then waits for the SMS and push sent by the notifications worker via RabbitMQ."""
import json
import os
import random
import sys
import time
import urllib.error
import urllib.request

BASE = os.getenv("BASE_URL", "http://localhost:8000")
PASSWORD = "smoke-pass-123"


def call(method, path, body=None, token=None, headers=None):
    request = urllib.request.Request(BASE + path, method=method)
    request.add_header("Content-Type", "application/json")
    if token:
        request.add_header("Authorization", f"Bearer {token}")
    for name, value in (headers or {}).items():
        request.add_header(name, value)
    data = json.dumps(body).encode() if body is not None else None
    try:
        with urllib.request.urlopen(request, data) as response:
            return json.load(response)
    except urllib.error.HTTPError as error:
        sys.exit(f"FAILED {method} {path}: {error.code} {error.read().decode()}")


def login(phone, password):
    return call("POST", "/auth/login", {"phone": phone, "password": password})["token"]


def check(label, actual, expected):
    if actual != expected:
        sys.exit(f"FAILED {label}: expected {expected!r}, got {actual!r}")
    print(f"ok  {label}")


admin = login(os.environ["ADMIN_PHONE"], os.environ["ADMIN_PASSWORD"])
suffix = random.randrange(10**8)
biller = call("POST", "/admin/billers", token=admin, body={
    "code": f"SMOKE{suffix}", "name": "Smoke Biller", "protocol": "REST"})
service = call("POST", f"/admin/billers/{biller['id']}/services", token=admin, body={
    "name": "Bill", "min_amount": "5.00", "max_amount": "10000.00",
    "input_fields": ["meter_number"]})

phone = f"010{suffix:08d}"
call("POST", "/accounts", body={
    "full_name": "Smoke Customer", "phone": phone, "password": PASSWORD})
customer = login(phone, PASSWORD)
call("POST", "/wallet/top-ups", token=customer, body={
    "amount": "1000.00", "card_number": "4111111111111111"})

bill = {"service_id": service["id"], "fields": {"meter_number": "123"}}
quote = call("POST", "/bills/inquiry", body=bill)
check("inquiry total", quote["total"], "352.50")

pay = {**bill, "amount": "350.00"}
key = {"Idempotency-Key": f"smoke-{suffix}"}
first = call("POST", "/payments", pay, customer, key)
check("payment status", first["status"], "COMPLETED")
again = call("POST", "/payments", pay, customer, key)
check("repeated request returns the same payment", again["id"], first["id"])
check("wallet", call("GET", "/wallet", token=customer),
      {"available": "647.50", "held": "0.00"})

# app -> outbox -> RabbitMQ -> notifications worker -> SMS and push
for _ in range(30):
    sent = [n for n in call("GET", "/notifications", token=customer)
            if n["payment_id"] == first["id"] and n["status"] == "SENT"]
    if len(sent) == 2:
        break
    time.sleep(1)
check("SMS and push sent through RabbitMQ", sorted(n["channel"] for n in sent),
      ["PUSH", "SMS"])
print("smoke test passed")
