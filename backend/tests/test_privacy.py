"""Tests for the customer-data protections."""

import logging
import os

os.environ.setdefault("EMBEDDING_PROVIDER", "hash")
os.environ.setdefault("APP_ACCESS_TOKEN", "test-token-0123456789abcdefghij")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import db  # noqa: E402
from app.agent import FinancialAgent  # noqa: E402
from app.logging_setup import PiiMaskingFilter  # noqa: E402
from app.main import app  # noqa: E402
from app.privacy import RedactionStats, Redactor, get_redactor  # noqa: E402

from .test_app import (  # noqa: E402
    AUTH,
    NS,
    FakeMessages,
    _msg,
    database,  # noqa: F401  (reuses the seeded DB fixture)
)

# ---------- masking ----------


def test_patterns_are_masked_but_financial_figures_are_not():
    text = (
        "Reach me at jan.novak@example.com or +420 602 123 456. Card 4111 1111 1111 1111, "
        "IBAN CZ65 0800 0000 1920 0014 5399, birth number 905512/1234, SSN 123-45-6789. "
        "Revenue was 1,850.0 million in 2024-Q3, up 4.1%, order 12345678, shares 410.0."
    )
    stats = RedactionStats()
    out = Redactor().redact(text, stats)
    for secret in ["jan.novak@", "602 123", "4111", "CZ65", "905512", "123-45"]:
        assert secret not in out
    for figure in ["1,850.0", "2024-Q3", "4.1%", "12345678", "410.0"]:
        assert figure in out
    assert stats.counts == {"EMAIL": 1, "PHONE": 1, "CARD_NUMBER": 1, "IBAN": 1, "NATIONAL_ID": 2}


def test_known_customer_names_are_masked():
    redactor = get_redactor(refresh=True)
    with db.owner_conn() as conn:
        name = conn.execute("SELECT full_name FROM customers LIMIT 1").fetchone()["full_name"]
    assert redactor.redact(f"Complaint from {name} about delivery") == "Complaint from [CUSTOMER_NAME] about delivery"


# ---------- database ----------


@pytest.mark.parametrize("table", ["customers", "customer_orders", "documents", "document_chunks"])
def test_agent_role_cannot_read_raw_tables(table):
    with pytest.raises(ValueError, match="permission denied"):
        db.run_select(f"SELECT * FROM {table} LIMIT 1")  # noqa: S608  (table names come from the test parameters)


def test_customer_view_has_no_identifiers_and_suppresses_small_groups():
    rows = db.run_select("SELECT * FROM customer_segment_summary")
    assert rows
    assert set(rows[0]) == {
        "company",
        "segment",
        "region",
        "period",
        "customers",
        "orders",
        "revenue_usd",
        "avg_order_usd",
    }
    assert min(r["customers"] for r in rows) >= db.MIN_GROUP_SIZE
    # Liberec has too few customers for any group to be shown.
    assert not any(r["region"] == "Liberec" for r in rows)


def test_stored_document_chunks_contain_no_personal_data():
    with db.owner_conn() as conn:
        text = " ".join(r["content"] for r in conn.execute("SELECT content FROM document_chunks"))
        names = [r["full_name"] for r in conn.execute("SELECT full_name FROM customers")]
    assert "@example" not in text
    assert "+420" not in text and "CZ65" not in text
    assert not any(name in text for name in names)
    assert "[CUSTOMER_NAME]" in text and "[EMAIL]" in text
    assert "Karel Dušek" not in text and "[PERSON]" in text


# ---------- API ----------


def test_api_requires_token():
    client = TestClient(app)
    assert client.get("/api/health").status_code == 200
    for method, path in [
        ("get", "/api/companies"),
        ("get", "/api/financials/NWR"),
        ("post", "/api/analyze"),
        ("post", "/api/documents/search"),
    ]:
        assert getattr(client, method)(path).status_code == 401
        assert getattr(client, method)(path, headers={"Authorization": "Bearer wrong"}).status_code == 401


def test_cors_rejects_unknown_origins():
    client = TestClient(app)
    r = client.options(
        "/api/analyze", headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "POST"}
    )
    assert "access-control-allow-origin" not in r.headers


def test_responses_are_not_cached():
    r = TestClient(app, headers=AUTH).get("/api/companies")
    assert r.headers["cache-control"] == "no-store"


def test_api_docs_are_off_by_default():
    assert TestClient(app).get("/api/docs").status_code == 404


def test_log_records_are_masked():
    record = logging.LogRecord(
        "x", logging.INFO, __file__, 1, "user %s called from %s", ("eva.novakova@example.com", "+420 602 123 456"), None
    )
    PiiMaskingFilter().filter(record)
    assert record.getMessage() == "user [EMAIL] called from [PHONE]"


# ---------- what reaches Claude ----------


def test_claude_only_sees_masked_data():
    with db.owner_conn() as conn:
        c = conn.execute("SELECT full_name, email FROM customers LIMIT 1").fetchone()
    fake = FakeMessages()
    fake.script = [
        _msg(
            "tool_use",
            [
                NS(
                    type="tool_use",
                    id="t1",
                    name="search_documents",
                    input={"query": "loyalty points complaint", "company": "NWR", "top_k": 8},
                )
            ],
        ),
        _msg("end_turn", [NS(type="text", text="Done.")]),
    ]
    agent = FinancialAgent(client=NS(beta=NS(messages=fake)))
    result = agent.run(f"Why did {c['full_name']} ({c['email']}) complain?")

    sent = str([call["messages"] for call in fake.calls]) + str([call["system"] for call in fake.calls])
    assert c["full_name"] not in sent and c["email"] not in sent
    assert "@example" not in sent and "+420" not in sent
    assert result.question_sent.startswith("Why did [CUSTOMER_NAME] ([EMAIL])")
    assert result.masked["CUSTOMER_NAME"] >= 1


def test_unknown_names_in_free_text_are_masked_but_business_terms_are_not():
    r = get_redactor(refresh=True)
    out = r.redact("Karel Dušek complained about the Brno store; Northwind Retail Group fixed it in Q3.")
    assert out == "[PERSON] complained about the Brno store; Northwind Retail Group fixed it in Q3."
    # SQL values are structured data: no NER there, so region names stay intact.
    assert r.redact_value({"region": "Brno"}, RedactionStats(), free_text=False) == {"region": "Brno"}
