"""Document retrieval (the "R" in RAG) on PostgreSQL + pgvector.

Documents are split into sections, embedded, and stored in `document_chunks`
with a pgvector column and a full-text `tsvector` column. Search is hybrid:
a vector (meaning) search and a keyword search run in one SQL query and are
merged with Reciprocal Rank Fusion. Keyword search catches exact terms such as
product names and tickers that embeddings can miss.

Ingest documents with:  python -m app.ingest
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path

from . import db
from .embeddings import get_embedder
from .privacy import get_redactor

DOCS_DIR = Path(
    os.environ.get("DOCS_DIR", Path(__file__).resolve().parent.parent / "data" / "docs")
)
MAX_CHUNK_CHARS = 1500
RRF_K = 60          # standard Reciprocal Rank Fusion constant
CANDIDATES = 20     # how many hits each search contributes before fusion


def document_schema(dim: int) -> str:
    return f"""
CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS documents (
    id              SERIAL PRIMARY KEY,
    source          TEXT NOT NULL UNIQUE,      -- file name
    title           TEXT NOT NULL,
    company         TEXT NOT NULL DEFAULT '',  -- ticker, or 'ALL'
    year            TEXT NOT NULL DEFAULT '',
    doc_type        TEXT NOT NULL DEFAULT '',
    content_hash    TEXT NOT NULL,
    embedding_model TEXT NOT NULL,
    ingested_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS document_chunks (
    id           BIGSERIAL PRIMARY KEY,
    document_id  INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    chunk_index  INTEGER NOT NULL,
    section      TEXT NOT NULL,
    content      TEXT NOT NULL,
    embedding    vector({dim}) NOT NULL,
    tsv          tsvector GENERATED ALWAYS AS (to_tsvector('english', section || ' ' || content)) STORED
);

CREATE INDEX IF NOT EXISTS document_chunks_embedding_idx
    ON document_chunks USING hnsw (embedding vector_cosine_ops);
CREATE INDEX IF NOT EXISTS document_chunks_tsv_idx ON document_chunks USING gin (tsv);
"""


# ---------- chunking ----------

@dataclass
class Chunk:
    section: str
    text: str


def parse_front_matter(raw: str) -> tuple[dict, str]:
    meta: dict[str, str] = {}
    if raw.startswith("---"):
        end = raw.find("\n---", 3)
        if end != -1:
            for line in raw[3:end].strip().splitlines():
                if ":" in line:
                    k, v = line.split(":", 1)
                    meta[k.strip()] = v.strip()
            raw = raw[end + 4 :]
    raw = re.sub(r"<!--.*?-->", "", raw, flags=re.DOTALL)
    return meta, raw


def split_sections(body: str) -> list[Chunk]:
    """Split Markdown by headings, then split long sections by paragraph."""
    parts = re.split(r"^#+\s+(.*)$", body, flags=re.MULTILINE)
    pairs = [("Introduction", parts[0])] + list(zip(parts[1::2], parts[2::2], strict=True))
    chunks: list[Chunk] = []
    for heading, text in pairs:
        text = text.strip()
        if not text:
            continue
        buf = ""
        for para in re.split(r"\n\s*\n", text):
            if buf and len(buf) + len(para) > MAX_CHUNK_CHARS:
                chunks.append(Chunk(heading.strip(), buf.strip()))
                buf = ""
            buf += para + "\n\n"
        if buf.strip():
            chunks.append(Chunk(heading.strip(), buf.strip()))
    return chunks


# ---------- search ----------

# Only integer constants are interpolated; user input is always passed as a query parameter.
SEARCH_SQL = f"""
WITH q AS (
    SELECT %(embedding)s::vector AS emb,
           replace(plainto_tsquery('english', %(text)s)::text, '&', '|') AS tsq_text
),
filtered AS (
    SELECT c.* FROM document_chunks c JOIN documents d ON d.id = c.document_id
    WHERE %(company)s::text IS NULL OR d.company IN (%(company)s, 'ALL')
),
vec AS (
    SELECT f.id, row_number() OVER (ORDER BY f.embedding <=> q.emb) AS rnk
    FROM filtered f, q
    ORDER BY f.embedding <=> q.emb
    LIMIT {CANDIDATES}
),
kw AS (
    SELECT f.id, row_number() OVER (ORDER BY ts_rank_cd(f.tsv, q.tsq_text::tsquery) DESC) AS rnk
    FROM filtered f, q
    WHERE q.tsq_text <> '' AND f.tsv @@ q.tsq_text::tsquery
    ORDER BY ts_rank_cd(f.tsv, q.tsq_text::tsquery) DESC
    LIMIT {CANDIDATES}
)
SELECT c.id, d.source, d.title, d.company, d.year, c.section, c.content AS text,
       COALESCE(1.0 / ({RRF_K} + vec.rnk), 0) + COALESCE(1.0 / ({RRF_K} + kw.rnk), 0) AS score,
       vec.rnk AS vector_rank, kw.rnk AS keyword_rank
FROM vec FULL OUTER JOIN kw ON kw.id = vec.id
JOIN document_chunks c ON c.id = COALESCE(vec.id, kw.id)
JOIN documents d ON d.id = c.document_id
ORDER BY score DESC
LIMIT %(top_k)s
"""  # noqa: S608


def to_pgvector(values: list[float]) -> str:
    return "[" + ",".join(f"{x:.7g}" for x in values) + "]"


def search(query: str, top_k: int = 5, company: str | None = None) -> list[dict]:
    query = get_redactor().redact(query)  # the query may go to an external embeddings API
    emb = get_embedder().embed_query(query)
    with db.owner_conn() as conn:
        rows = conn.execute(
            SEARCH_SQL,
            {
                "embedding": to_pgvector(emb),
                "text": query,
                "company": company.upper() if company else None,
                "top_k": top_k,
            },
        ).fetchall()
    return [
        {**r, "id": f"{r['source']}#{r['id']}", "score": round(float(r["score"]), 4)}
        for r in rows
    ]


def chunk_count() -> int:
    with db.owner_conn() as conn:
        if not conn.execute("SELECT to_regclass('document_chunks') AS t").fetchone()["t"]:
            return 0
        return conn.execute("SELECT count(*) AS n FROM document_chunks").fetchone()["n"]
