"""Tests against a real Postgres + pgvector (no Claude API key needed).

Start the database first (`docker compose up -d db`). The tests seed the sample
data and ingest the sample documents with the offline hash embedder.
"""

import os

os.environ.setdefault("EMBEDDING_PROVIDER", "hash")
os.environ.setdefault("APP_ACCESS_TOKEN", "test-token-0123456789abcdefghij")
AUTH = {"Authorization": f"Bearer {os.environ['APP_ACCESS_TOKEN']}"}

from types import SimpleNamespace as NS  # noqa: E402

import psycopg  # noqa: E402
import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import db, rag  # noqa: E402
from app.agent import FinancialAgent  # noqa: E402
from app.ingest import ingest  # noqa: E402
from app.main import app  # noqa: E402
from app.seed_data import seed  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def database():
    try:
        psycopg.connect(db.DATABASE_URL, connect_timeout=3).close()
    except psycopg.OperationalError:
        pytest.skip("Postgres not reachable; run `docker compose up -d db`", allow_module_level=True)
    seed()
    ingest(rebuild=True)


def test_select_only():
    assert db.run_select("SELECT count(*) AS n FROM companies")[0]["n"] == 3
    for bad in [
        "DELETE FROM companies",
        "SELECT 1; DROP TABLE companies",
        "WITH x AS (DELETE FROM companies RETURNING *) SELECT * FROM x",
        "SELECT * FROM document_chunks",  # not granted to the read-only role
    ]:
        with pytest.raises(ValueError):
            db.run_select(bad)


def test_readonly_role_cannot_write_even_without_the_keyword_filter():
    with pytest.raises(psycopg.Error), db.readonly_conn() as conn:
        conn.execute("UPDATE companies SET name = 'x'")


def test_numeric_values_are_json_numbers():
    row = db.run_select("SELECT ROUND(AVG(revenue), 1) AS avg_rev FROM quarterly_financials")[0]
    assert isinstance(row["avg_rev"], float)


def test_hybrid_search_finds_margin_explanation():
    hits = rag.search("gross margin declined freight costs", top_k=3, company="NWR")
    assert any(h["section"] == "Margin pressure" for h in hits)
    assert all(h["company"] in ("NWR", "ALL") for h in hits)


def test_keyword_side_finds_product_name():
    hits = rag.search("Velorin", top_k=1)
    assert hits[0]["section"] == "Product launch"


def test_api_endpoints():
    client = TestClient(app, headers=AUTH)
    assert client.get("/api/health").json()["status"] == "ok"
    assert len(client.get("/api/companies").json()) == 3
    assert len(client.get("/api/financials/HLX").json()) == 12
    assert client.get("/api/financials/XXX").status_code == 404


def _msg(stop_reason, content):
    return NS(stop_reason=stop_reason, content=content, usage=NS(input_tokens=10, output_tokens=5))


class FakeMessages:
    """Plays back a scripted conversation: DB query, doc search, chart, then answer."""

    def __init__(self):
        self.calls = []
        self.script = [
            _msg(
                "tool_use",
                [
                    NS(
                        type="tool_use",
                        id="t1",
                        name="query_database",
                        input={
                            "sql": "SELECT period, revenue FROM quarterly_financials WHERE ticker='NWR'",
                            "purpose": "revenue",
                        },
                    )
                ],
            ),
            _msg(
                "tool_use",
                [
                    NS(
                        type="tool_use",
                        id="t2",
                        name="search_documents",
                        input={"query": "gross margin freight", "company": "NWR", "top_k": 3},
                    ),
                    NS(
                        type="tool_use",
                        id="t3",
                        name="create_chart",
                        input={
                            "title": "NWR gross margin",
                            "chart_type": "line",
                            "sql": "SELECT period, round(100*gross_profit/revenue,1) AS gross_margin_pct "
                            "FROM quarterly_financials WHERE ticker='NWR' ORDER BY period",
                            "x_key": "period",
                            "y_keys": ["gross_margin_pct"],
                            "y_label": "%",
                        },
                    ),
                ],
            ),
            _msg("end_turn", [NS(type="text", text="Margins dipped in 2024. [source: NWR_annual_report_2024.md]")]),
        ]

    def create(self, **kwargs):
        self.calls.append({**kwargs, "messages": list(kwargs["messages"])})
        return self.script[len(self.calls) - 1]


def test_agent_loop_with_fake_client():
    fake = FakeMessages()
    agent = FinancialAgent(client=NS(beta=NS(messages=fake)))
    result = agent.run("How did Northwind's margins develop?")
    assert result.answer.startswith("Margins dipped")
    assert [s["tool"] for s in result.steps] == ["query_database", "search_documents", "create_chart"]
    assert all(s["ok"] for s in result.steps)
    assert len(result.charts) == 1 and len(result.charts[0]["data"]) == 12
    assert result.sources
    # Both tool results from one turn go back in a single user message
    last_user = fake.calls[2]["messages"][-1]
    assert last_user["role"] == "user" and len(last_user["content"]) == 2
    assert fake.calls[0]["model"] == "claude-opus-5-5"
