ALTER TABLE app_user ADD COLUMN password_hash VARCHAR(200);

CREATE TABLE system_setting (
    setting_key   VARCHAR(60)  PRIMARY KEY,
    setting_value VARCHAR(100) NOT NULL,
    updated_by    VARCHAR(40)  NOT NULL,
    updated_at    TIMESTAMPTZ  NOT NULL DEFAULT now()
);
