"""Load documents from DOCS_DIR into Postgres with embeddings.

    python -m app.ingest            # add new or changed files, remove deleted ones
    python -m app.ingest --rebuild  # drop and re-embed everything (after changing the embedding model)
"""

from __future__ import annotations

import argparse
import hashlib
from pathlib import Path

from . import db
from .embeddings import get_embedder
from .privacy import RedactionStats, get_redactor
from .rag import DOCS_DIR, document_schema, parse_front_matter, split_sections, to_pgvector


def ingest(docs_dir: Path = DOCS_DIR, rebuild: bool = False) -> dict:
    embedder = get_embedder()
    redactor = get_redactor(refresh=True)
    stats = {"added": 0, "updated": 0, "unchanged": 0, "removed": 0, "chunks": 0, "masked_items": 0}
    with db.owner_conn() as conn:
        if rebuild:
            conn.execute("DROP TABLE IF EXISTS document_chunks, documents")
        conn.execute(document_schema(embedder.dim))

        existing = {
            r["source"]: r
            for r in conn.execute("SELECT id, source, content_hash, embedding_model FROM documents")
        }
        seen = set()
        for path in sorted(docs_dir.glob("**/*")):
            if path.suffix.lower() not in {".md", ".txt"}:
                continue
            raw = path.read_text(encoding="utf-8")
            source = str(path.relative_to(docs_dir))
            seen.add(source)
            digest = hashlib.sha256(raw.encode()).hexdigest()
            old = existing.get(source)
            if old and old["content_hash"] == digest and old["embedding_model"] == embedder.name:
                stats["unchanged"] += 1
                continue

            meta, body = parse_front_matter(raw)
            # Mask personal data BEFORE it is embedded or stored: the database, the embedding
            # model and later the Claude API only ever see the masked text.
            masked = RedactionStats()
            body = redactor.redact(body, masked)
            stats["masked_items"] += masked.total
            chunks = split_sections(body)
            vectors = embedder.embed_documents([f"{c.section}\n{c.text}" for c in chunks])
            if old:
                conn.execute("DELETE FROM documents WHERE id = %s", (old["id"],))
            doc_id = conn.execute(
                """INSERT INTO documents (source, title, company, year, doc_type, content_hash, embedding_model)
                   VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id""",
                (
                    source,
                    redactor.redact(meta.get("title", path.stem)),
                    meta.get("company", "").upper(),
                    meta.get("year", ""),
                    meta.get("type", ""),
                    digest,
                    embedder.name,
                ),
            ).fetchone()["id"]
            with conn.cursor() as cur:
                cur.executemany(
                    """INSERT INTO document_chunks (document_id, chunk_index, section, content, embedding)
                       VALUES (%s, %s, %s, %s, %s::vector)""",
                    [
                        (doc_id, i, c.section, c.text, to_pgvector(v))
                        for i, (c, v) in enumerate(zip(chunks, vectors, strict=True))
                    ],
                )
            stats["updated" if old else "added"] += 1
            stats["chunks"] += len(chunks)

        for source, old in existing.items():
            if source not in seen:
                conn.execute("DELETE FROM documents WHERE id = %s", (old["id"],))
                stats["removed"] += 1
    return stats


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rebuild", action="store_true")
    parser.add_argument("--docs-dir", type=Path, default=DOCS_DIR)
    args = parser.parse_args()
    print(f"Embedding model: {get_embedder().name}")
    print(ingest(args.docs_dir, rebuild=args.rebuild))
