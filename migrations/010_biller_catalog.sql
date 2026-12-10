CREATE TABLE biller (
    id        UUID PRIMARY KEY,
    code      VARCHAR(30)  NOT NULL UNIQUE,
    name      VARCHAR(100) NOT NULL,
    protocol  VARCHAR(20)  NOT NULL CHECK (protocol IN ('REST','SOAP','ASYNC','BATCH')),
    is_active BOOLEAN      NOT NULL DEFAULT TRUE
);

CREATE TABLE biller_service (
    id         UUID PRIMARY KEY,
    biller_id  UUID          NOT NULL REFERENCES biller,
    name       VARCHAR(100)  NOT NULL,
    min_amount DECIMAL(12,2) NOT NULL CHECK (min_amount > 0),
    max_amount DECIMAL(12,2) NOT NULL,
    is_active  BOOLEAN       NOT NULL DEFAULT TRUE,
    CHECK (max_amount >= min_amount)
);

CREATE TABLE service_input_field (
    id          UUID PRIMARY KEY,
    service_id  UUID         NOT NULL REFERENCES biller_service,
    field_name  VARCHAR(50)  NOT NULL,
    label       VARCHAR(100) NOT NULL,
    is_required BOOLEAN      NOT NULL DEFAULT TRUE,
    UNIQUE (service_id, field_name)
);
