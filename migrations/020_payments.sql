-- customer_id and agent_id get foreign keys once app_user (Member 1) exists.
CREATE TABLE payment (
    id                      UUID PRIMARY KEY,
    reference               VARCHAR(40)   NOT NULL UNIQUE,
    customer_id             UUID          NOT NULL,
    agent_id                UUID,
    service_id              UUID          NOT NULL REFERENCES biller_service,
    input_values            JSONB         NOT NULL DEFAULT '{}',
    amount                  DECIMAL(12,2) NOT NULL CHECK (amount > 0),
    fee_amount              DECIMAL(12,2) NOT NULL CHECK (fee_amount >= 0),
    total_amount            DECIMAL(12,2) NOT NULL
                            CHECK (total_amount = amount + fee_amount),
    status                  VARCHAR(20)   NOT NULL CHECK (status IN (
        'INITIATED','FUNDS_HELD','SENT_TO_BILLER','COMPLETED',
        'FAILED','UNKNOWN','REJECTED','REFUNDED')),
    idempotency_key         VARCHAR(64),  -- set to NULL once expired
    request_hash            CHAR(64)      NOT NULL,
    key_expires_at          TIMESTAMPTZ   NOT NULL,
    biller_reference        VARCHAR(60),
    failure_reason          VARCHAR(255),
    retry_count             INT           NOT NULL DEFAULT 0,
    next_retry_at           TIMESTAMPTZ,
    awaiting_reconciliation BOOLEAN       NOT NULL DEFAULT FALSE,
    created_at              TIMESTAMPTZ   NOT NULL DEFAULT now(),
    updated_at              TIMESTAMPTZ   NOT NULL DEFAULT now(),
    UNIQUE (customer_id, idempotency_key)  -- hard case 1
);

CREATE INDEX payment_retry_due ON payment (next_retry_at)
    WHERE next_retry_at IS NOT NULL;

CREATE TABLE payment_status_history (
    id          UUID PRIMARY KEY,
    payment_id  UUID        NOT NULL REFERENCES payment,
    from_status VARCHAR(20),
    to_status   VARCHAR(20) NOT NULL,
    reason      VARCHAR(255),
    changed_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
