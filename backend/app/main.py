"""FastAPI app: REST API for the React frontend.

Run:  uvicorn app.main:app --reload --port 8000
"""

from __future__ import annotations

import os
from dataclasses import asdict

import anthropic
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from . import db, rag

app = FastAPI(title="Financial Analysis Agent")
app.add_middleware(
    CORSMiddleware,
    allow_origins=os.environ.get("CORS_ORIGINS", "http://localhost:5173").split(","),
    allow_methods=["*"],
    allow_headers=["*"],
)

_agent = None


def get_agent():
    global _agent
    if _agent is None:
        from .agent import FinancialAgent

        _agent = FinancialAgent()
    return _agent


class AnalyzeRequest(BaseModel):
    question: str = Field(min_length=3, max_length=4000)


@app.get("/api/health")
def health():
    return {"status": "ok", "document_chunks": rag.chunk_count()}


@app.get("/api/companies")
def companies():
    return db.list_companies()


@app.get("/api/financials/{ticker}")
def financials(ticker: str):
    rows = db.company_financials(ticker)
    if not rows:
        raise HTTPException(404, f"No data for {ticker}")
    return rows


@app.get("/api/documents/search")
def search_documents(q: str, company: str | None = None, top_k: int = 5):
    return rag.search(q, top_k=min(top_k, 20), company=company)


@app.post("/api/analyze")
def analyze(req: AnalyzeRequest):
    try:
        result = get_agent().run(req.question)
    except anthropic.AuthenticationError:
        raise HTTPException(401, "Anthropic credentials missing or invalid. Set ANTHROPIC_API_KEY.")
    except anthropic.RateLimitError:
        raise HTTPException(429, "Rate limited by the Anthropic API. Try again shortly.")
    except anthropic.APIStatusError as exc:
        raise HTTPException(502, f"Anthropic API error {exc.status_code}: {exc.message}")
    except anthropic.APIConnectionError:
        raise HTTPException(503, "Could not reach the Anthropic API.")
    except anthropic.AnthropicError as exc:
        raise HTTPException(500, f"Anthropic client error: {exc}")
    except TypeError as exc:
        # The SDK raises TypeError before sending when no credentials are configured.
        if "authentication" in str(exc):
            raise HTTPException(401, "No Anthropic credentials. Set ANTHROPIC_API_KEY in .env.")
        raise
    return asdict(result)
