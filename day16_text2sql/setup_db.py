import os
import re
import sys

from day16_text2sql.db import connect_pg, get_admin_db_url, get_readonly_db_url

ALLOWED_TABLES = ("departments", "equipment", "maintenance_tickets")

SCHEMA_AND_SEED_SQL = """
CREATE TABLE IF NOT EXISTS departments (
    dept_id SERIAL PRIMARY KEY,
    dept_name TEXT UNIQUE NOT NULL,
    floor_no INT NOT NULL,
    head_name TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS equipment (
    equipment_id TEXT PRIMARY KEY,
    model_name TEXT NOT NULL,
    category TEXT NOT NULL,
    dept_id INT NOT NULL REFERENCES departments(dept_id),
    purchase_cost_inr NUMERIC(12, 2) NOT NULL,
    warranty_status TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS maintenance_tickets (
    ticket_id TEXT PRIMARY KEY,
    equipment_id TEXT NOT NULL REFERENCES equipment(equipment_id),
    issue_summary TEXT NOT NULL,
    priority TEXT NOT NULL,
    status TEXT NOT NULL,
    assigned_engineer TEXT NOT NULL,
    repair_cost_inr NUMERIC(10, 2) NOT NULL,
    created_date DATE NOT NULL,
    resolved_hours NUMERIC(5, 1)
);

-- Deliberate sensitive table NOT granted to readonly_agent (proves table-level isolation)
CREATE TABLE IF NOT EXISTS staff_secrets (
    secret_id SERIAL PRIMARY KEY,
    username TEXT UNIQUE NOT NULL,
    api_token_hash TEXT NOT NULL
);

INSERT INTO departments (dept_id, dept_name, floor_no, head_name) VALUES
    (1, 'ICU', 3, 'Dr. Kavitha Rao'),
    (2, 'Emergency', 1, 'Dr. Arvind Menon'),
    (3, 'CSSD Sterilization', 2, 'Dr. Suresh Bhat'),
    (4, 'Blood Bank', 1, 'Dr. Meera Shenoy'),
    (5, 'Radiology', 2, 'Dr. Pranav Kulkarni')
ON CONFLICT (dept_id) DO NOTHING;

INSERT INTO equipment (equipment_id, model_name, category, dept_id, purchase_cost_inr, warranty_status) VALUES
    ('EQ-01', 'PB-980 ICU Ventilator', 'Life Support', 1, 1850000.00, 'Active'),
    ('EQ-02', 'ZOLL-R3 Defibrillator', 'Life Support', 2, 620000.00, 'Active'),
    ('EQ-03', 'TUTT-3870 Steam Autoclave', 'Sterilization', 3, 940000.00, 'Expired'),
    ('EQ-04', 'BBR-400 Blood Bank Fridge', 'Cold Chain', 4, 410000.00, 'Active'),
    ('EQ-05', 'GE SIGNA-3T MRI', 'Imaging', 5, 8500000.00, 'Active'),
    ('EQ-06', 'BBRAUN-SP5 Infusion Pump', 'Infusion', 1, 145000.00, 'Expired')
ON CONFLICT (equipment_id) DO NOTHING;

INSERT INTO maintenance_tickets (
    ticket_id, equipment_id, issue_summary, priority, status,
    assigned_engineer, repair_cost_inr, created_date, resolved_hours
) VALUES
    ('TKT-101', 'EQ-01', 'Inspiratory valve pressure alarm', 'Tier-1 Critical', 'In Progress', 'Rohan Nair', 12500.00, '2026-12-01', NULL),
    ('TKT-102', 'EQ-02', 'ERR-BAT-09 battery pack fault', 'Tier-1 Critical', 'Open', 'Ananya Rao', 18500.00, '2026-12-02', NULL),
    ('TKT-103', 'EQ-03', 'Cycle aborted with error E-14', 'Tier-2 High', 'Quarantined', 'Karthik Shetty', 9600.00, '2026-12-03', NULL),
    ('TKT-104', 'EQ-04', '6-month temp sensor recalibration', 'Tier-3 Routine', 'Completed', 'Meera Kulkarni', 3500.00, '2026-12-04', 2.5),
    ('TKT-105', 'EQ-05', 'Helium vent pressure warning', 'Tier-1 Critical', 'Completed', 'Rohan Nair', 24000.00, '2026-12-05', 3.0),
    ('TKT-106', 'EQ-06', 'Repeated false air-in-line alarm', 'Tier-2 High', 'Completed', 'Ananya Rao', 1400.00, '2026-12-06', 4.5),
    ('TKT-107', 'EQ-01', 'Flow sensor replacement', 'Tier-1 Critical', 'Completed', 'Rohan Nair', 9000.00, '2026-12-07', 1.5),
    ('TKT-108', 'EQ-02', 'Defibrillator pad connector loose', 'Tier-2 High', 'Open', 'Karthik Shetty', 2200.00, '2026-12-08', NULL)
ON CONFLICT (ticket_id) DO NOTHING;

INSERT INTO staff_secrets (username, api_token_hash) VALUES
    ('admin', 'sha256_demo_do_not_expose')
ON CONFLICT (username) DO NOTHING;
"""


def setup_database() -> None:
    ro_user = os.getenv("READONLY_DB_USER", "readonly_agent")
    ro_pass = os.getenv("READONLY_DB_PASSWORD", "readonly_pass_2026")
    if not re.fullmatch(r"[a-z_][a-z0-9_]*", ro_user):
        sys.exit(f"Invalid READONLY_DB_USER identifier: {ro_user}")

    admin_url = get_admin_db_url()
    print(f"Connecting as admin to initialize tables and read-only role '{ro_user}'...")

    with connect_pg(admin_url) as conn:
        conn.autocommit = True
        with conn.cursor() as cur:
            # 1. Create and seed tables idempotently
            cur.execute(SCHEMA_AND_SEED_SQL)

            # 2. Create or update the read-only role
            cur.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (ro_user,))
            exists = cur.fetchone() is not None
            escaped_pass = ro_pass.replace("'", "''")
            if not exists:
                cur.execute(f"CREATE ROLE {ro_user} LOGIN PASSWORD '{escaped_pass}'")
                print(f"Created role '{ro_user}'.")
            else:
                cur.execute(f"ALTER ROLE {ro_user} WITH LOGIN PASSWORD '{escaped_pass}'")
                print(f"Updated password for existing role '{ro_user}'.")

            # 3. Lock down role: read-only transactions + 5s statement timeout
            cur.execute(f"ALTER ROLE {ro_user} SET default_transaction_read_only = on")
            cur.execute(f"ALTER ROLE {ro_user} SET statement_timeout = '5000'")

            # 4. Revoke broad privileges, then grant SELECT ONLY on allow-listed tables
            cur.execute("SELECT current_database()")
            db_name = cur.fetchone()[0]
            cur.execute(f"REVOKE ALL ON DATABASE \"{db_name}\" FROM {ro_user}")
            cur.execute(f"GRANT CONNECT ON DATABASE \"{db_name}\" TO {ro_user}")
            cur.execute(f"REVOKE ALL ON SCHEMA public FROM {ro_user}")
            cur.execute(f"REVOKE ALL ON ALL TABLES IN SCHEMA public FROM {ro_user}")
            cur.execute(f"GRANT USAGE ON SCHEMA public TO {ro_user}")

            tables_csv = ", ".join(ALLOWED_TABLES)
            cur.execute(f"GRANT SELECT ON TABLE {tables_csv} TO {ro_user}")
            print(f"Granted SELECT-only on ({tables_csv}) to '{ro_user}' (staff_secrets denied).")

    # 5. Smoke-test the read-only role directly
    ro_url = get_readonly_db_url()
    with connect_pg(ro_url) as ro_conn:
        with ro_conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM maintenance_tickets")
            count = cur.fetchone()[0]
            print(f"Verified read-only SELECT works: maintenance_tickets has {count} rows.")

            try:
                cur.execute("DELETE FROM maintenance_tickets WHERE ticket_id = 'TKT-101'")
                sys.exit("SECURITY FAILURE: readonly_agent was able to DELETE!")
            except Exception as exc:
                ro_conn.rollback()
                print(f"Verified DB blocks writes for '{ro_user}': {str(exc).strip().splitlines()[0]}")

            try:
                cur.execute("SELECT * FROM staff_secrets LIMIT 1")
                sys.exit("SECURITY FAILURE: readonly_agent read restricted table staff_secrets!")
            except Exception as exc:
                ro_conn.rollback()
                print(f"Verified DB blocks restricted table 'staff_secrets': {str(exc).strip().splitlines()[0]}")


if __name__ == "__main__":
    setup_database()
