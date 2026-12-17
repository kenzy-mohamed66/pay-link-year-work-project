# Biller changes: which files changed (NFR-4, hard case #8)

NFR-4 asks that a biller change touches only the Biller Integration module
(`app/integrations/`) and configuration. This report lists every file each change
touched, taken from `git show --numstat`. Line counts are added / removed.

## 1. ElectroCo API v2 (the change request)

Commit `7f301b8`, *feat: upgrade ElectroCo integration to API v2*.

**What ElectroCo v2 changed:** new field names (camelCase), the amount sent in
piasters instead of pounds, and every request signed with HMAC-SHA256.

| File | Module | Lines | Why |
|---|---|---|---|
| `app/integrations/electroco.py` | Biller Integration | +36 / −6 | v2 field names, piasters, signature, `api_version` |
| `tests/test_electroco.py` | Tests | +56 / −2 | checks the v2 fields, that the v1 names are gone, the signature and the piaster conversion |

**Files outside `app/integrations/`: none** (apart from its test).
Payment Processing, the Wallet, the catalog, the database and the API were not
touched. The adapter maps PayLink's payment to whatever the biller expects, so a
change in ElectroCo's format stays inside `ElectroCoIntegration`.

## 2. A new biller: NetCo (hard case #8)

Commit `aec312e`, *feat(integrations): NetCo batch biller, touching only the
integration module*.

NetCo is the hardest kind of biller to add: it has no live API, no bill inquiry, and
takes payments in a daily batch CSV file.

| File | Module | Lines | Why |
|---|---|---|---|
| `app/integrations/netco.py` | Biller Integration | +97 (new) | the NetCo integration: batch lines, the batch CSV, no inquiry |
| `app/integrations/factory.py` | Biller Integration | +3 / −1 | one import and one line: `"netco": NetCoIntegration` |
| `tests/test_netco.py` | Tests | +130 (new) | unit tests and a run through the whole app |

**Configuration, not code:** the biller and its service are created by an admin at
run time (`POST /admin/billers` with protocol `BATCH`, then
`POST /admin/billers/{id}/services`). The catalog already accepted the `BATCH`
protocol, so no catalog change was needed.

**Files outside `app/integrations/`: none** (apart from its test).

The proof is `test_netco_end_to_end_with_only_catalog_configuration` in
`tests/test_netco.py`. With only that configuration, it runs the whole path:

1. The bill inquiry is refused with "enter the amount manually; the payment is
   processed in the daily batch" (US-8).
2. The customer pays, and the payment is `COMPLETED` with a `NET-` reference.
3. The payment is in the batch CSV file sent to NetCo.
4. NetCo's settlement file is uploaded, and reconciliation reports it as `MATCHED`.

### What made this possible, and was done once for every biller

The commit before NetCo, `6ce5183` (re-query support), made two general changes that
NetCo relies on. They are listed here so the report is complete:

| File | Module | Change |
|---|---|---|
| `app/integrations/base.py` | Biller Integration | `supports_inquiry` flag (False for a batch biller) and the biller's own payment records, used by re-query |
| `app/integrations/adapter.py` | Biller Integration | the adapter refuses inquiry for a biller with `supports_inquiry = False`, and implements `query()` |
| `app/main.py` | API | a refused inquiry returns 400 instead of a 500 server error |

The `app/main.py` line is a bug fix for all billers: before it, an inquiry with
no customer data also returned 500. It is a one-time change that the next biller
will not need. A third new biller would again change only `app/integrations/`.

## Summary

| Change | Files in `app/integrations/` | Tests | Any other file |
|---|---|---|---|
| ElectroCo v2 | 1 | 1 | none |
| NetCo (new biller) | 2 (1 new, `factory.py` +1 line) | 1 | none |

Both changes meet NFR-4: the Biller Integration module and configuration only.
