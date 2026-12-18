"""FastAPI app: REST API for the React frontend.

Run:  uvicorn app.main:app --reload --port 8000
"""

from __future__ import annotations

import hmac
import logging
import os
from dataclasses import asdict

import anthropic
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field

from . import db, rag
from .logging_setup import configure_logging

configure_logging()
log = logging.getLogger("app")

# ---------- authentication ----------
# A shared access token keeps the API (and the customer data behind it) private.
# For real users, replace this with your identity provider (OIDC / SSO) and per-user roles.
ACCESS_TOKEN = os.environ.get("APP_ACCESS_TOKEN", "")
if len(ACCESS_TOKEN) < 24:
    raise RuntimeError(
        "Set APP_ACCESS_TOKEN to a random value of at least 24 characters, "
        "e.g. `python -c \"import secrets; print(secrets.token_urlsafe(32))\"`."
    )

_bearer = HTTPBearer(auto_error=False)


def require_token(creds: HTTPAuthorizationCredentials | None = Depends(_bearer)) -> None:
    if creds is None or not hmac.compare_digest(creds.credentials.encode(), ACCESS_TOKEN.encode()):
        raise HTTPException(401, "Missing or invalid access token.", headers={"WWW-Authenticate": "Bearer"}) from None


# ---------- app ----------

docs_enabled = os.environ.get("ENABLE_API_DOCS", "").lower() == "true"
app = FastAPI(
    title="Financial Analysis Agent",
    docs_url="/api/docs" if docs_enabled else None,
    redoc_url=None,
    openapi_url="/api/openapi.json" if docs_enabled else None,
)
app.add_middleware(
    CORSMiddleware,
    # Only the listed frontend origins may call the API from a browser. Never use "*".
    allow_origins=[o for o in os.environ.get("CORS_ORIGINS", "http://localhost:5173").split(",") if o],
    allow_methods=["GET", "POST"],
    allow_headers=["Authorization", "Content-Type"],
    allow_credentials=False,
)


@app.middleware("http")
async def no_store(request: Request, call_next):
    response = await call_next(request)
    # Analysis results can contain business data: browsers and proxies must not cache them.
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


@app.exception_handler(Exception)
async def unhandled(request: Request, exc: Exception):
    # Log the error type and location only; exception text can contain data values.
    log.error("Unhandled %s on %s %s", type(exc).__name__, request.method, request.url.path)
    return JSONResponse({"detail": "Internal error."}, status_code=500)


_agent = None


def get_agent():
    global _agent
    if _agent is None:
        from .agent import FinancialAgent

        _agent = FinancialAgent()
    return _agent


class AnalyzeRequest(BaseModel):
    question: str = Field(min_length=3, max_length=4000)


class SearchRequest(BaseModel):
    query: str = Field(min_length=2, max_length=1000)
    company: str | None = Field(default=None, max_length=10)
    top_k: int = Field(default=5, ge=1, le=20)


@app.get("/api/health")
def health():
    # Unauthenticated, so it reveals nothing about the data.
    return {"status": "ok"}


@app.get("/api/companies", dependencies=[Depends(require_token)])
def companies():
    return db.list_companies()


@app.get("/api/financials/{ticker}", dependencies=[Depends(require_token)])
def financials(ticker: str):
    rows = db.company_financials(ticker[:10])
    if not rows:
        raise HTTPException(404, "No data for this ticker.") from None
    return rows


# POST, not GET: search text in a URL ends up in access logs and browser history.
@app.post("/api/documents/search", dependencies=[Depends(require_token)])
def search_documents(req: SearchRequest):
    return rag.search(req.query, top_k=req.top_k, company=req.company)


@app.post("/api/analyze", dependencies=[Depends(require_token)])
def analyze(req: AnalyzeRequest):
    try:
        result = get_agent().run(req.question)
    except anthropic.AuthenticationError:
        raise HTTPException(503, "The server's Anthropic credentials are missing or invalid.") from None
    except anthropic.RateLimitError:
        raise HTTPException(429, "Rate limited by the Anthropic API. Try again shortly.") from None
    except anthropic.APIStatusError as exc:
        raise HTTPException(502, f"Anthropic API error {exc.status_code}.") from None
    except anthropic.APIConnectionError:
        raise HTTPException(503, "Could not reach the Anthropic API.") from None
    except anthropic.AnthropicError:
        raise HTTPException(500, "Anthropic client error.") from None
    except TypeError as exc:
        # The SDK raises TypeError before sending when no credentials are configured.
        if "authentication" in str(exc):
            raise HTTPException(503, "The server has no Anthropic credentials. Set ANTHROPIC_API_KEY.") from None
        raise
    return asdict(result)
