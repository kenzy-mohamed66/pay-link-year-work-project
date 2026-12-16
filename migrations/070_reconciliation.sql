CREATE TABLE settlement_file (
    id          UUID PRIMARY KEY,
    biller_code VARCHAR(30) NOT NULL,
    file_date   DATE        NOT NULL,
    uploaded_by VARCHAR(40) NOT NULL,
    uploaded_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE reconciliation_item (
    id                 UUID PRIMARY KEY,
    settlement_file_id UUID         NOT NULL REFERENCES settlement_file,
    position           INT          NOT NULL,
    payment_id         UUID         REFERENCES payment,
    reference          VARCHAR(60)  NOT NULL,
    biller_amount      DECIMAL(12,2),
    paylink_status     VARCHAR(20),
    result             VARCHAR(25)  NOT NULL CHECK (result IN (
        'MATCHED','AMOUNT_MISMATCH','STATUS_MISMATCH','MISSING_IN_PAYLINK',
        'MISSING_IN_SETTLEMENT','DUPLICATE_IN_FILE',
        'RESOLVED_COMPLETED','RESOLVED_FAILED')),
    note               VARCHAR(255) NOT NULL DEFAULT '',
    reviewed           BOOLEAN      NOT NULL DEFAULT FALSE
);

CREATE INDEX reconciliation_item_file ON reconciliation_item (settlement_file_id);
