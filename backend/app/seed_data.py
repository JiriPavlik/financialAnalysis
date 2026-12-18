"""Create and seed the SAMPLE SQLite database.

Everything here is synthetic: the companies are fictional and the numbers are
generated. Replace this with a load of your real data set.

Run:  python -m app.seed_data            # create schema + load sample data (replaces it)
      python -m app.seed_data --if-empty # only when the tables are empty (used by Docker)
"""

from __future__ import annotations

import argparse
import random
import unicodedata

from . import db

COMPANIES = [
    # ticker, name, sector, base quarterly revenue ($M), q/q growth, gross margin, opex ratio
    ("NWR", "Northwind Retail Group", "Consumer Retail", 1850.0, 0.012, 0.31, 0.24),
    ("AUE", "Aurora Renewable Energy", "Utilities / Renewables", 640.0, 0.045, 0.42, 0.27),
    ("HLX", "Helix Biotherapeutics", "Healthcare / Biotech", 210.0, 0.065, 0.71, 0.66),
]

YEARS = [2023, 2024, 2025]
SEASONALITY = {
    "NWR": [0.92, 0.97, 1.0, 1.18],  # holiday quarter
    "AUE": [1.05, 0.97, 0.93, 1.05],
    "HLX": [1.0, 1.0, 1.0, 1.0],
}


def generate_rows() -> list[tuple]:
    rng = random.Random(42)
    rows = []
    for ticker, _name, _sector, base, growth, gm, opex_ratio in COMPANIES:
        assets = base * 6.0
        liabilities = assets * 0.55
        cash = base * 0.8
        shares = {"NWR": 410.0, "AUE": 220.0, "HLX": 95.0}[ticker]
        q_index = 0
        for year in YEARS:
            for q in range(1, 5):
                trend = base * (1 + growth) ** q_index
                revenue = trend * SEASONALITY[ticker][q - 1] * rng.uniform(0.97, 1.03)
                margin = gm + rng.uniform(-0.015, 0.015)
                # Helix: a margin step-up after a product launch in 2024-Q3 (mentioned in docs)
                if ticker == "HLX" and (year, q) >= (2024, 3):
                    margin += 0.04
                # Northwind: freight cost squeeze in 2024 (mentioned in docs)
                if ticker == "NWR" and year == 2024:
                    margin -= 0.025
                cost = revenue * (1 - margin)
                gross = revenue - cost
                opex = revenue * (opex_ratio + rng.uniform(-0.01, 0.01))
                op_income = gross - opex
                tax_and_interest = max(op_income, 0) * 0.24 + base * 0.01
                net = op_income - tax_and_interest
                ocf = net * rng.uniform(1.05, 1.35) + revenue * 0.03
                assets *= 1 + growth * 0.6
                liabilities = assets * (0.55 + rng.uniform(-0.03, 0.03))
                cash = max(cash + ocf * 0.4 - base * 0.05, base * 0.2)
                if ticker == "AUE":
                    shares *= 1.004  # mild dilution from equity raises
                rows.append(
                    (
                        ticker,
                        year,
                        q,
                        f"{year}-Q{q}",
                        round(revenue, 1),
                        round(cost, 1),
                        round(gross, 1),
                        round(opex, 1),
                        round(op_income, 1),
                        round(net, 1),
                        round(assets, 1),
                        round(liabilities, 1),
                        round(cash, 1),
                        round(ocf, 1),
                        round(shares, 1),
                    )
                )
                q_index += 1
    return rows


NAMES = [
    (
        ["Jana", "Eva", "Lucie", "Kateřina", "Tereza", "Anna", "Veronika", "Barbora", "Michaela"],
        ["Nováková", "Dvořáková", "Procházková", "Veselá", "Němcová", "Pokorná", "Jelínková", "Benešová"],
    ),
    (
        ["Petr", "Tomáš", "Martin", "Jakub", "Lukáš", "David", "Ondřej", "Jan", "Filip"],
        ["Novák", "Svoboda", "Černý", "Kučera", "Horák", "Marek", "Král", "Růžička"],
    ),
]
# Liberec gets very few customers on purpose: its groups fall below MIN_GROUP_SIZE and are
# suppressed by the customer_segment_summary view.
REGIONS = [("Prague", 0.38), ("Brno", 0.22), ("Ostrava", 0.15), ("Plzeň", 0.12), ("Olomouc", 0.12), ("Liberec", 0.01)]
SEGMENTS = [("Standard", 0.6), ("Silver", 0.28), ("Gold", 0.12)]
CATEGORIES = ["Grocery", "Home", "Apparel", "Electronics"]


def _ascii(text: str) -> str:
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()


def generate_customers(rng: random.Random, n: int = 400) -> tuple[list[tuple], list[tuple]]:
    """Synthetic loyalty-programme customers of Northwind Retail. All personal data is fake;
    emails use the reserved example.com domain."""
    customers, orders = [], []
    for cid in range(1, n + 1):
        firsts, lasts = rng.choice(NAMES)
        first, last = rng.choice(firsts), rng.choice(lasts)
        region = rng.choices([r for r, _ in REGIONS], [w for _, w in REGIONS])[0]
        segment = rng.choices([s for s, _ in SEGMENTS], [w for _, w in SEGMENTS])[0]
        customers.append(
            (
                cid,
                "NWR",
                f"{first} {last}",
                _ascii(f"{first}.{last}{cid}@example.com".lower()),
                f"+420 6{rng.randint(0, 99):02d} {rng.randint(100, 999)} {rng.randint(100, 999)}",
                f"CZ{rng.randint(10, 99)} 0800 0000 "
                f"{rng.randint(1000, 9999)} {rng.randint(1000, 9999)} {rng.randint(1000, 9999)}",
                region,
                segment,
                f"202{rng.randint(0, 2)}-{rng.randint(1, 12):02d}-{rng.randint(1, 28):02d}",
            )
        )
        base = {"Standard": 35, "Silver": 60, "Gold": 110}[segment]
        for _ in range(rng.randint(4, 40)):
            year, month = rng.choice([2023, 2024, 2025]), rng.randint(1, 12)
            orders.append(
                (
                    cid,
                    f"{year}-{month:02d}-{rng.randint(1, 28):02d}",
                    rng.choice(CATEGORIES),
                    round(base * rng.uniform(0.3, 2.5), 2),
                )
            )
    return customers, orders


def _count(conn, table: str) -> int:
    return conn.execute(f"SELECT count(*) AS n FROM {table}").fetchone()["n"]  # noqa: S608  (fixed table names only)


def seed(only_if_empty: bool = False) -> None:
    """Create the schema, load sample data and (re)apply the read-only role.

    With only_if_empty, tables that already hold data are left alone. That makes it safe
    to run on every start, and it also upgrades a database created by an older version.
    """
    with db.owner_conn() as conn:
        conn.execute(db.FINANCIAL_SCHEMA)
        db.create_customer_schema(conn)
        with conn.cursor() as cur:
            if not only_if_empty or _count(conn, "companies") == 0:
                cur.execute("TRUNCATE customer_orders, customers, quarterly_financials, companies RESTART IDENTITY")
                cur.executemany(
                    "INSERT INTO companies (ticker, name, sector, currency) VALUES (%s, %s, %s, 'USD')",
                    [(t, n, s) for t, n, s, *_ in COMPANIES],
                )
                cur.executemany(
                    "INSERT INTO quarterly_financials VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                    generate_rows(),
                )
                print("Loaded sample financial data.")
            if not only_if_empty or _count(conn, "customers") == 0:
                cur.execute("TRUNCATE customer_orders, customers RESTART IDENTITY")
                customers, orders = generate_customers(random.Random(7))
                cur.executemany("INSERT INTO customers VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)", customers)
                cur.executemany(
                    "INSERT INTO customer_orders (customer_id, order_date, category, amount_usd) VALUES (%s,%s,%s,%s)",
                    orders,
                )
                print("Loaded sample customer data.")
        db.ensure_readonly_role(conn)
    print("Schema and read-only role are up to date.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--if-empty", action="store_true", help="only load tables that are empty")
    args = parser.parse_args()
    seed(only_if_empty=args.if_empty)
