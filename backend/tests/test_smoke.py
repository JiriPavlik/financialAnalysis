"""Smoke test: the API starts and its security basics hold. Needs no database or API key,
so it runs anywhere (`python -m pytest tests/test_smoke.py`)."""

import os

os.environ.setdefault("EMBEDDING_PROVIDER", "hash")
os.environ.setdefault("APP_ACCESS_TOKEN", "test-token-0123456789abcdefghij")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402

client = TestClient(app)


def test_health_is_up_and_not_cached():
    res = client.get("/api/health")
    assert res.status_code == 200
    assert res.json() == {"status": "ok"}
    assert res.headers["Cache-Control"] == "no-store"
    assert res.headers["X-Content-Type-Options"] == "nosniff"


@pytest.mark.parametrize(
    ("method", "path", "body"),
    [
        ("get", "/api/companies", None),
        ("get", "/api/financials/NWR", None),
        ("post", "/api/documents/search", {"query": "margin"}),
        ("post", "/api/analyze", {"question": "How is revenue trending?"}),
    ],
)
def test_data_endpoints_require_the_access_token(method, path, body):
    no_token = client.request(method, path, json=body)
    wrong_token = client.request(method, path, json=body, headers={"Authorization": "Bearer wrong"})
    assert no_token.status_code == 401
    assert wrong_token.status_code == 401


def test_api_docs_are_off_by_default():
    assert client.get("/api/docs").status_code == 404
    assert client.get("/api/openapi.json").status_code == 404
