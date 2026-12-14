"""Create and seed the SAMPLE SQLite database.

Everything here is synthetic: the companies are fictional and the numbers are
generated. Replace this with a load of your real data set.

Run:  python -m app.seed_data            # create schema + load sample data (replaces it)
      python -m app.seed_data --if-empty # only when the tables are empty (used by Docker)
"""

from __future__ import annotations

import argparse
import random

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
                        ticker, year, q, f"{year}-Q{q}",
                        round(revenue, 1), round(cost, 1), round(gross, 1),
                        round(opex, 1), round(op_income, 1), round(net, 1),
                        round(assets, 1), round(liabilities, 1), round(cash, 1),
                        round(ocf, 1), round(shares, 1),
                    )
                )
                q_index += 1
    return rows


def is_empty() -> bool:
    with db.owner_conn() as conn:
        if not conn.execute("SELECT to_regclass('quarterly_financials') AS t").fetchone()["t"]:
            return True
        return not conn.execute("SELECT 1 FROM quarterly_financials LIMIT 1").fetchone()


def seed() -> None:
    with db.owner_conn() as conn:
        conn.execute(db.FINANCIAL_SCHEMA)
        conn.execute("TRUNCATE quarterly_financials, companies")
        with conn.cursor() as cur:
            cur.executemany(
                "INSERT INTO companies (ticker, name, sector, currency) VALUES (%s, %s, %s, 'USD')",
                [(t, n, s) for t, n, s, *_ in COMPANIES],
            )
            cur.executemany(
                "INSERT INTO quarterly_financials VALUES "
                "(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                generate_rows(),
            )
        db.ensure_readonly_role(conn)
    print("Seeded sample financial data and the read-only role.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--if-empty", action="store_true")
    args = parser.parse_args()
    if args.if_empty and not is_empty():
        print("Financial tables already have data; skipping seed.")
    else:
        seed()
