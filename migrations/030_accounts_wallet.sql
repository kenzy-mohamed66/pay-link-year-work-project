CREATE TABLE app_user (
    id              UUID PRIMARY KEY,
    full_name       VARCHAR(100) NOT NULL,
    phone           VARCHAR(20)  NOT NULL UNIQUE,
    role            VARCHAR(20)  NOT NULL
                    CHECK (role IN ('CUSTOMER','AGENT','ADMIN','SUPPORT','SYSTEM')),
    verified        BOOLEAN      NOT NULL DEFAULT FALSE,
    support_blocked BOOLEAN      NOT NULL DEFAULT FALSE,
    blocked_until   TIMESTAMPTZ
);

CREATE TABLE wallet (
    id       UUID PRIMARY KEY,
    user_id  UUID    NOT NULL UNIQUE REFERENCES app_user,
    currency CHAR(3) NOT NULL DEFAULT 'EGP'
);

CREATE TABLE ledger_entry (
    id         UUID PRIMARY KEY,
    wallet_id  UUID          NOT NULL REFERENCES wallet,
    payment_id UUID          REFERENCES payment,
    agent_id   UUID          REFERENCES app_user,
    entry_type VARCHAR(20)   NOT NULL,
    bucket     VARCHAR(10)   NOT NULL CHECK (bucket IN ('AVAILABLE','HELD')),
    amount     DECIMAL(12,2) NOT NULL,
    created_at TIMESTAMPTZ   NOT NULL DEFAULT now(),
    UNIQUE (payment_id, entry_type, bucket)
);

CREATE TABLE audit_log (
    id          UUID PRIMARY KEY,
    actor_id    VARCHAR(40) NOT NULL,
    action      VARCHAR(60) NOT NULL,
    entity_type VARCHAR(40) NOT NULL,
    entity_id   VARCHAR(40) NOT NULL,
    details     TEXT        NOT NULL DEFAULT '',
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE FUNCTION refuse_change() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION '% is append only', TG_TABLE_NAME;
END $$;

CREATE TRIGGER ledger_append_only BEFORE UPDATE OR DELETE ON ledger_entry
    FOR EACH ROW EXECUTE FUNCTION refuse_change();
CREATE TRIGGER audit_append_only BEFORE UPDATE OR DELETE ON audit_log
    FOR EACH ROW EXECUTE FUNCTION refuse_change();

INSERT INTO app_user (id, full_name, phone, role)
VALUES ('00000000-0000-0000-0000-000000000001', 'PayLink', 'PAYLINK', 'SYSTEM');
INSERT INTO wallet (id, user_id)
VALUES (gen_random_uuid(), '00000000-0000-0000-0000-000000000001');
