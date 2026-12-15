import psycopg


class PostgresSettings:
    def __init__(self, dsn):
        self.dsn = dsn

    def read(self, name):
        with psycopg.connect(self.dsn) as conn:
            row = conn.execute(
                "SELECT setting_value FROM system_setting WHERE setting_key = %s",
                (name,),
            ).fetchone()
        return row[0] if row else None

    def write(self, name, value, actor):
        with psycopg.connect(self.dsn) as conn:
            conn.execute(
                "INSERT INTO system_setting (setting_key, setting_value, updated_by)"
                " VALUES (%s, %s, %s) ON CONFLICT (setting_key) DO UPDATE SET"
                " setting_value = EXCLUDED.setting_value,"
                " updated_by = EXCLUDED.updated_by, updated_at = now()",
                (name, value, actor),
            )
