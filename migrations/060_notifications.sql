CREATE TABLE notification (
    id              UUID PRIMARY KEY,
    user_id         UUID        NOT NULL REFERENCES app_user,
    payment_id      UUID        REFERENCES payment,
    channel         VARCHAR(10) NOT NULL CHECK (channel IN ('SMS','EMAIL','PUSH')),
    template_code   VARCHAR(50) NOT NULL,
    message         TEXT        NOT NULL,
    status          VARCHAR(15) NOT NULL DEFAULT 'PENDING'
                    CHECK (status IN ('PENDING','SENT','UNDELIVERED')),
    attempts        INT         NOT NULL DEFAULT 0,
    last_attempt_at TIMESTAMPTZ,
    next_attempt_at TIMESTAMPTZ,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX notification_due ON notification (next_attempt_at)
    WHERE status = 'PENDING';
