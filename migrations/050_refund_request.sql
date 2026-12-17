-- A refund puts one entry on the customer and one on PayLink for the same payment.
ALTER TABLE ledger_entry DROP CONSTRAINT ledger_entry_payment_id_entry_type_bucket_key;
ALTER TABLE ledger_entry ADD CONSTRAINT ledger_entry_once_per_wallet
    UNIQUE (wallet_id, payment_id, entry_type, bucket);

CREATE TABLE refund_request (
    id              UUID PRIMARY KEY,
    payment_id      UUID          NOT NULL REFERENCES payment,
    customer_id     UUID          NOT NULL REFERENCES app_user,
    amount          DECIMAL(12,2) NOT NULL CHECK (amount > 0),
    reason          VARCHAR(255)  NOT NULL,
    status          VARCHAR(10)   NOT NULL
                    CHECK (status IN ('PENDING','APPROVED','REJECTED')),
    decided_by      VARCHAR(40),
    decision_reason VARCHAR(255),
    requested_at    TIMESTAMPTZ   NOT NULL DEFAULT now(),
    decided_at      TIMESTAMPTZ
);

-- One pending or approved request per payment, even when two arrive together.
CREATE UNIQUE INDEX refund_open_per_payment ON refund_request (payment_id)
    WHERE status IN ('PENDING', 'APPROVED');
