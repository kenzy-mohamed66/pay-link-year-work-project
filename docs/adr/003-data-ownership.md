# ADR 3: Who owns which data

Status: proposed (team to confirm). Owner: Member 2.

## Context
One relational database. If every module reads every table, a change in one
module's schema breaks the others.

## Options
| | Shared tables, anyone reads and writes | One owner per table, access through its interface | One database per module |
|---|---|---|---|
| Coupling | High | Low | Lowest |
| Joins and transactions | Free | Transaction shared by passing the session | Not across modules |
| Splitting a module out later | Hard | Moderate | Easy |
| Effort now | Lowest | Low | High |

## Decision
One database, one owner per table.

| Module | Tables |
|---|---|
| Accounts and Wallet | app_user, wallet, ledger_entry |
| Fraud Checks | no table of its own; asks Wallet and Payments |
| Biller Catalog | biller, biller_service, service_input_field |
| Payment Processing | payment, payment_status_history, outbox_event |
| Fees and Commissions | fee_rule, promotion, system_setting |
| Notifications | notification |
| Reconciliation | settlement_file, reconciliation_item, reconciliation_payment (its copy of payment results, filled from events, see ADR 2) |
| Shared, append only | audit_log |

## Consequences
- Other modules store IDs and call the owner instead of joining.
- Foreign keys across modules are kept for integrity, so a later database split
  would have to remove them.
- Daily totals (FR-28) must be built from several owners' interfaces or a read view.
