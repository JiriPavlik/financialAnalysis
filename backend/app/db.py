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
from contextlib import contextmanager
from decimal import Decimal
from typing import Iterator

import psycopg
import psycopg.sql
from psycopg.rows import dict_row

DATABASE_URL = os.environ.get(
    "DATABASE_URL", "postgresql://finance:finance@localhost:5432/finance"
)
READONLY_DATABASE_URL = os.environ.get(
    "READONLY_DATABASE_URL", "postgresql://analyst_ro:analyst_ro@localhost:5432/finance"
)
READONLY_ROLE = os.environ.get("READONLY_ROLE", "analyst_ro")
READONLY_PASSWORD = os.environ.get("READONLY_PASSWORD", "analyst_ro")

MAX_ROWS = 500
STATEMENT_TIMEOUT_MS = 5000

# Tables the agent may query with SQL. Document tables are reached through search only.
AGENT_TABLES = ("companies", "quarterly_financials")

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


def ensure_readonly_role(conn: psycopg.Connection) -> None:
    """Create the read-only role (if missing) and grant it SELECT on the agent tables only."""
    exists = conn.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (READONLY_ROLE,)).fetchone()
    role = psycopg.sql.Identifier(READONLY_ROLE)
    if not exists:
        conn.execute(
            psycopg.sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(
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
