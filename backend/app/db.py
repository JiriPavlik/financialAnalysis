"""PostgreSQL access layer.

Two connections are used:

* DATABASE_URL: the owner role. Creates the schema, loads data, ingests
  documents, and runs document search.
* READONLY_DATABASE_URL: a role that can only SELECT the financial tables.
  Every SQL query the agent writes runs through this one, inside a read-only
  transaction with a statement timeout.

SAMPLE DATA: the database is seeded with three fictional companies and
synthetic quarterly numbers (see seed_data.py).
"""

from __future__ import annotations

import os
import re
from collections.abc import Iterator
from contextlib import contextmanager
from decimal import Decimal

import psycopg
import psycopg.sql
from psycopg.rows import dict_row

READONLY_ROLE = os.environ.get("READONLY_ROLE", "analyst_ro")
READONLY_PASSWORD = os.environ.get("READONLY_PASSWORD") or "analyst_ro"
_OWNER_PASSWORD = os.environ.get("POSTGRES_PASSWORD") or "finance"
# Defaults point at the dev database on localhost, using the passwords from .env.
DATABASE_URL = os.environ.get(
    "DATABASE_URL", f"postgresql://finance:{_OWNER_PASSWORD}@localhost:5432/finance"
)
READONLY_DATABASE_URL = os.environ.get(
    "READONLY_DATABASE_URL", f"postgresql://{READONLY_ROLE}:{READONLY_PASSWORD}@localhost:5432/finance"
)

MAX_ROWS = 500
STATEMENT_TIMEOUT_MS = 5000

# Tables and views the agent may query with SQL. Everything else, including the raw
# customer tables and the document tables, is invisible to the read-only role.
AGENT_TABLES = ("companies", "quarterly_financials", "customer_segment_summary")

# Smallest group the customer view may show (k-anonymity). Smaller groups are suppressed
# so that no row describes one or two identifiable people.
MIN_GROUP_SIZE = int(os.environ.get("MIN_GROUP_SIZE", "5"))

FINANCIAL_SCHEMA = """
CREATE TABLE IF NOT EXISTS companies (
    ticker      TEXT PRIMARY KEY,
    name        TEXT NOT NULL,
    sector      TEXT NOT NULL,
    currency    TEXT NOT NULL DEFAULT 'USD'
);

CREATE TABLE IF NOT EXISTS quarterly_financials (
    ticker              TEXT NOT NULL REFERENCES companies(ticker),
    fiscal_year         INTEGER NOT NULL,
    fiscal_quarter      INTEGER NOT NULL CHECK (fiscal_quarter BETWEEN 1 AND 4),
    period              TEXT NOT NULL,
    revenue             NUMERIC(14, 1) NOT NULL,
    cost_of_revenue     NUMERIC(14, 1) NOT NULL,
    gross_profit        NUMERIC(14, 1) NOT NULL,
    operating_expenses  NUMERIC(14, 1) NOT NULL,
    operating_income    NUMERIC(14, 1) NOT NULL,
    net_income          NUMERIC(14, 1) NOT NULL,
    total_assets        NUMERIC(14, 1) NOT NULL,
    total_liabilities   NUMERIC(14, 1) NOT NULL,
    cash                NUMERIC(14, 1) NOT NULL,
    operating_cash_flow NUMERIC(14, 1) NOT NULL,
    shares_outstanding  NUMERIC(14, 1) NOT NULL,
    PRIMARY KEY (ticker, fiscal_year, fiscal_quarter)
);

COMMENT ON TABLE quarterly_financials IS
  'One row per company and fiscal quarter. Money columns are millions of the company currency; shares_outstanding is millions of shares.';
COMMENT ON COLUMN quarterly_financials.period IS 'Label such as 2024-Q3; sorts chronologically.';
"""

# Raw customer data (personal data). Only the owner role can read these tables.
CUSTOMER_SCHEMA = """
CREATE TABLE IF NOT EXISTS customers (
    id           SERIAL PRIMARY KEY,
    company      TEXT NOT NULL REFERENCES companies(ticker),
    full_name    TEXT NOT NULL,
    email        TEXT NOT NULL,
    phone        TEXT NOT NULL,
    iban         TEXT NOT NULL,
    region       TEXT NOT NULL,
    segment      TEXT NOT NULL,
    signup_date  DATE NOT NULL
);

CREATE TABLE IF NOT EXISTS customer_orders (
    id           BIGSERIAL PRIMARY KEY,
    customer_id  INTEGER NOT NULL REFERENCES customers(id),
    order_date   DATE NOT NULL,
    category     TEXT NOT NULL,
    amount_usd   NUMERIC(12, 2) NOT NULL
);
"""

# The only view of customer data the agent gets: aggregated, no identifiers, and groups
# with fewer than MIN_GROUP_SIZE customers are left out.
CUSTOMER_VIEW = """
CREATE OR REPLACE VIEW customer_segment_summary WITH (security_barrier = true) AS
SELECT c.company,
       c.segment,
       c.region,
       to_char(o.order_date, 'YYYY') || '-Q' || to_char(o.order_date, 'Q') AS period,
       count(DISTINCT o.customer_id)            AS customers,
       count(*)                                 AS orders,
       round(sum(o.amount_usd), 2)              AS revenue_usd,
       round(avg(o.amount_usd), 2)              AS avg_order_usd
FROM customer_orders o
JOIN customers c ON c.id = o.customer_id
GROUP BY 1, 2, 3, 4
HAVING count(DISTINCT o.customer_id) >= {min_group};

COMMENT ON VIEW customer_segment_summary IS
  'Aggregated loyalty-programme sales per company, segment, region and quarter. Groups with fewer than {min_group} customers are suppressed. No personal data.';
"""


_WRITE_KEYWORDS = re.compile(
    r"\b(insert|update|delete|drop|alter|create|truncate|grant|revoke|copy|call|"
    r"lock|vacuum|refresh|listen|notify|prepare|execute)\b",
    re.IGNORECASE,
)


@contextmanager
def owner_conn() -> Iterator[psycopg.Connection]:
    with psycopg.connect(DATABASE_URL, row_factory=dict_row) as conn:
        yield conn


@contextmanager
def readonly_conn() -> Iterator[psycopg.Connection]:
    with psycopg.connect(READONLY_DATABASE_URL, row_factory=dict_row) as conn:
        conn.execute("SET TRANSACTION READ ONLY")
        conn.execute(f"SET LOCAL statement_timeout = {STATEMENT_TIMEOUT_MS}")
        yield conn
        conn.rollback()


def _plain(value):
    """Make values JSON-friendly (NUMERIC comes back as Decimal)."""
    return float(value) if isinstance(value, Decimal) else value


def describe_schema() -> str:
    """Schema text for the agent prompt, read from the catalog."""
    sql = """
        SELECT c.table_name, c.column_name, c.data_type,
               col_description((quote_ident(c.table_name))::regclass, c.ordinal_position) AS col_comment,
               obj_description((quote_ident(c.table_name))::regclass) AS table_comment
        FROM information_schema.columns c
        WHERE c.table_schema = 'public' AND c.table_name = ANY(%s)
        ORDER BY c.table_name, c.ordinal_position
    """
    with owner_conn() as conn:
        rows = conn.execute(sql, (list(AGENT_TABLES),)).fetchall()
    out: list[str] = []
    current = None
    for r in rows:
        if r["table_name"] != current:
            current = r["table_name"]
            out.append(f"\nTABLE {current}" + (f"  -- {r['table_comment']}" if r["table_comment"] else ""))
        comment = f"  -- {r['col_comment']}" if r["col_comment"] else ""
        out.append(f"  {r['column_name']} {r['data_type']}{comment}")
    return "\n".join(out).strip()


def run_select(sql: str, max_rows: int = MAX_ROWS) -> list[dict]:
    """Run one read-only SELECT as the read-only role and return rows as dicts.

    The keyword check is a fast first filter; the real protection is the role's
    privileges plus the read-only transaction.
    """
    stripped = sql.strip().rstrip(";").strip()
    if not re.match(r"^(select|with)\b", stripped, re.IGNORECASE):
        raise ValueError("Only SELECT (or WITH ... SELECT) queries are allowed.")
    if ";" in stripped:
        raise ValueError("Only one statement per query is allowed.")
    if _WRITE_KEYWORDS.search(stripped):
        raise ValueError("Query contains a forbidden keyword.")
    with readonly_conn() as conn:
        try:
            cur = conn.execute(stripped)
            rows = cur.fetchmany(max_rows + 1)
        except psycopg.Error as exc:
            # Give the model the database's own message so it can fix the query.
            raise ValueError(str(exc).strip()) from None
    if len(rows) > max_rows:
        raise ValueError(f"Query returned more than {max_rows} rows. Add filters, aggregation or LIMIT.")
    return [{k: _plain(v) for k, v in r.items()} for r in rows]


def list_companies() -> list[dict]:
    return run_select("SELECT ticker, name, sector, currency FROM companies ORDER BY ticker")


def company_financials(ticker: str) -> list[dict]:
    with readonly_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM quarterly_financials WHERE ticker = %s ORDER BY fiscal_year, fiscal_quarter",
            (ticker.upper(),),
        ).fetchall()
    return [{k: _plain(v) for k, v in r.items()} for r in rows]


def create_customer_schema(conn: psycopg.Connection) -> None:
    conn.execute(CUSTOMER_SCHEMA)
    conn.execute(CUSTOMER_VIEW.format(min_group=MIN_GROUP_SIZE))


def ensure_readonly_role(conn: psycopg.Connection) -> None:
    """Create the read-only role (if missing) and grant it SELECT on the agent tables only.

    The view runs with its owner's rights, so the read-only role can read the
    aggregates without any access to the customer tables underneath.
    """
    exists = conn.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (READONLY_ROLE,)).fetchone()
    role = psycopg.sql.Identifier(READONLY_ROLE)
    verb = "ALTER" if exists else "CREATE"
    # Re-applying the password each time lets you rotate it by changing READONLY_PASSWORD.
    conn.execute(
        psycopg.sql.SQL(verb + " ROLE {} LOGIN PASSWORD {}").format(
            role, psycopg.sql.Literal(READONLY_PASSWORD)
        )
    )
    conn.execute(psycopg.sql.SQL("REVOKE ALL ON ALL TABLES IN SCHEMA public FROM {}").format(role))
    conn.execute(psycopg.sql.SQL("GRANT USAGE ON SCHEMA public TO {}").format(role))
    for table in AGENT_TABLES:
        conn.execute(
            psycopg.sql.SQL("GRANT SELECT ON {} TO {}").format(psycopg.sql.Identifier(table), role)
        )
    conn.execute(
        psycopg.sql.SQL("ALTER ROLE {} SET default_transaction_read_only = on").format(role)
    )
