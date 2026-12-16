-- Payment events go through RabbitMQ (ADR 2).

-- Transactional outbox: an event is stored in the same transaction as the
-- payment change, then sent to the broker and marked sent.
CREATE TABLE outbox_event (
    seq        BIGSERIAL   PRIMARY KEY,  -- sending order
    id         UUID        NOT NULL UNIQUE,  -- event_id, for consumers
    name       VARCHAR(50) NOT NULL,
    payload    JSONB       NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    sent_at    TIMESTAMPTZ
);

CREATE INDEX outbox_event_unsent ON outbox_event (seq) WHERE sent_at IS NULL;

-- Reconciliation's own copy of the payments, filled from events (ADR 3).
-- No foreign key to payment: the copy belongs to Reconciliation.
CREATE TABLE reconciliation_payment (
    payment_id              UUID          PRIMARY KEY,
    reference               VARCHAR(40)   NOT NULL,
    service_id              UUID          NOT NULL,
    amount                  DECIMAL(12,2) NOT NULL,
    status                  VARCHAR(20)   NOT NULL,
    awaiting_reconciliation BOOLEAN       NOT NULL DEFAULT FALSE,
    created_at              TIMESTAMPTZ   NOT NULL,
    updated_at              TIMESTAMPTZ   NOT NULL  -- time of the last event applied
);

-- Payments made before this migration: copied once, so nothing is missing.
INSERT INTO reconciliation_payment (payment_id, reference, service_id, amount,
    status, awaiting_reconciliation, created_at, updated_at)
SELECT id, reference, service_id, amount, status, awaiting_reconciliation,
       created_at, updated_at
FROM payment
ON CONFLICT (payment_id) DO NOTHING;

-- A repeated event must not send the same message twice.
CREATE UNIQUE INDEX notification_once
    ON notification (payment_id, channel, template_code);
