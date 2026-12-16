CREATE TABLE fee_rule (
    biller_code    VARCHAR(30) PRIMARY KEY,
    fee_type       VARCHAR(10) NOT NULL CHECK (fee_type IN ('FIXED','PERCENT','TIERED')),
    fixed_amount   DECIMAL(12,2) CHECK (fixed_amount >= 0),
    percent_rate   DECIMAL(5,2)  CHECK (percent_rate >= 0),
    min_fee        DECIMAL(12,2) CHECK (min_fee >= 0),
    tier_threshold DECIMAL(12,2) CHECK (tier_threshold >= 0),
    tier_low_fee   DECIMAL(12,2) CHECK (tier_low_fee >= 0),
    tier_high_fee  DECIMAL(12,2) CHECK (tier_high_fee >= 0)
);

-- There is at most one promotion at a time, so id is always 1.
CREATE TABLE promotion (
    id          SMALLINT    PRIMARY KEY CHECK (id = 1),
    biller_code VARCHAR(30) NOT NULL,
    start_date  DATE        NOT NULL,
    end_date    DATE        NOT NULL CHECK (end_date >= start_date)
);

INSERT INTO fee_rule (biller_code, fee_type, fixed_amount) VALUES
    ('ELECTROCO', 'FIXED', 2.50),
    ('AQUACO', 'FIXED', 2.50);
INSERT INTO fee_rule (biller_code, fee_type, percent_rate, min_fee) VALUES
    ('TOPUPNET', 'PERCENT', 1.50, 1.00);
INSERT INTO fee_rule (biller_code, fee_type, tier_threshold, tier_low_fee, tier_high_fee)
VALUES ('NETCO', 'TIERED', 200.00, 2.00, 4.00);
