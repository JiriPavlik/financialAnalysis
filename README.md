# Financial Analysis Agent

An agentic web app for financial analysis. You ask a question in the browser;
a Claude agent in the Python backend decides which tools to use:

1. **query_database**: read-only SQL against PostgreSQL (the numbers),
2. **search_documents**: RAG retrieval over reports and notes with pgvector (the reasons behind the numbers),
3. **create_chart**: chart specs that the React frontend renders,

and then writes a Markdown analysis with citations. The UI shows the answer,
the charts (each with a table view), the document passages used, and every
step the agent took.

> **Sample data.** The database is seeded with three fictional companies and
> synthetic quarterly figures for 2023 to 2025, and `backend/data/docs/` holds
> short made-up reports about them. Replace both with your real data (see
> "Using your own data").

## Architecture

```
Browser (React + Recharts)
   │  /api/*
   ▼
FastAPI backend ── Claude (Messages API, tool use loop)
   │
   ▼
PostgreSQL 17 + pgvector
   ├─ companies, quarterly_financials   ← agent SQL, via a SELECT-only role
   └─ documents, document_chunks        ← embeddings (vector) + full-text (tsvector)
```

- **One database for both.** Financial tables and document embeddings live in
  the same Postgres. That is the common starting point for production RAG apps;
  a dedicated vector DB (Qdrant, Pinecone, ...) is only worth adding for very
  large document sets.
- **Hybrid search.** Each search runs a pgvector cosine search (meaning) and a
  Postgres full-text search (exact terms like product names or tickers) in one
  SQL query, and merges them with Reciprocal Rank Fusion (`rag.py`).
- **Safe SQL.** Agent queries run as the `analyst_ro` role, which can only
  SELECT `companies` and `quarterly_financials`, inside a read-only transaction
  with a 5 s statement timeout. A keyword filter rejects obvious writes first.
- **Embeddings.** Anthropic has no embeddings model, so the default is
  [fastembed](https://github.com/qdrant/fastembed) (`BAAI/bge-small-en-v1.5`,
  runs locally on CPU, no key). Set `EMBEDDING_PROVIDER=voyage` to use Voyage AI
  (`voyage-3.5`, or `voyage-finance-2` for financial text), which Anthropic
  recommends for retrieval.

```
docker-compose.yml   db (pgvector/pgvector:pg17), backend, frontend
.env.example         all settings
backend/
  app/
    main.py          FastAPI endpoints
    agent.py         Claude tool-use loop, tools, system prompt
    db.py            Postgres connections, read-only role, schema for financial tables
    rag.py           Document schema, chunking, hybrid search
    embeddings.py    fastembed / voyage / hash embedders
    ingest.py        Loads data/docs into Postgres with embeddings
    seed_data.py     Sample financial data
  data/docs/         Sample documents (Markdown with front matter)
  tests/             Tests against a real Postgres (no Claude API key needed)
frontend/            React + Vite + Recharts, served by nginx in Docker
```

## Run it with Docker (everything)

Requirements: Docker Desktop (or Docker Engine with Compose v2.24+) and an
Anthropic API key from console.anthropic.com.

```bash
cp .env.example .env          # put your ANTHROPIC_API_KEY in it
docker compose up --build
```

Open http://localhost:8080. On first start the backend seeds the sample data,
downloads the embedding model (~70 MB, cached in a volume) and ingests the
documents. Postgres is also exposed on `localhost:5432`
(user `finance`, password `finance`) for psql or a DB client.

## Run it for development

Database in Docker, backend and frontend on your machine with hot reload:

```bash
cp .env.example .env               # add ANTHROPIC_API_KEY
docker compose up -d db

cd backend
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python -m app.seed_data            # sample data + read-only role
python -m app.ingest               # embed documents
uvicorn app.main:app --reload --port 8000

cd ../frontend                     # second terminal
npm install
npm run dev                        # http://localhost:5173
```

Tests (need the `db` container running; they use the offline hash embedder and
reset the sample data):

```bash
cd backend && python -m pytest
```

## Configuration

Set these in `.env`. The backend loads it for local runs and Docker Compose passes it to the container.

| Variable | Default | Meaning |
|---|---|---|
| `ANTHROPIC_API_KEY` | none | Claude API key |
| `CLAUDE_MODEL` | `claude-opus-5-5` | Model for the agent |
| `CLAUDE_EFFORT` | `high` | `low` / `medium` / `high` / `xhigh` / `max`. Lower is faster and cheaper |
| `AGENT_MAX_STEPS` | `12` | Max model calls per question |
| `EMBEDDING_PROVIDER` | `fastembed` | `fastembed`, `voyage` or `hash` (tests only) |
| `EMBEDDING_MODEL` | provider default | e.g. `BAAI/bge-small-en-v1.5`, `voyage-3.5` |
| `VOYAGE_API_KEY` | none | Needed for `voyage` |
| `DATABASE_URL` | `postgresql://finance:finance@localhost:5432/finance` | Owner connection |
| `READONLY_DATABASE_URL` | `postgresql://analyst_ro:analyst_ro@localhost:5432/finance` | Agent SQL connection |
| `POSTGRES_PASSWORD`, `READONLY_PASSWORD` | `finance`, `analyst_ro` | Change for anything beyond local use. They are applied when the DB volume is first created and when the seed runs |
| `DOCS_DIR` | `backend/data/docs` | Folder of `.md` / `.txt` documents |

The agent uses adaptive thinking and has server-side refusal fallbacks enabled
(`fallbacks="default"`), so a request declined by a safety classifier is
retried on a fallback model in the same call.

## Using your own data

- **Financial data.** Load your tables into Postgres and list them in
  `AGENT_TABLES` in `db.py`; `ensure_readonly_role` grants the read-only role
  access to exactly those. The agent reads the schema, including
  `COMMENT ON` descriptions, into its prompt, so clear column names and
  comments improve its SQL. The overview panel in the UI expects the
  `companies` and `quarterly_financials` tables; adjust `CompanyOverview.jsx`
  if yours differ.
- **Documents.** Put `.md` or `.txt` files in `backend/data/docs` and run
  `python -m app.ingest` (or restart the backend container). Only new or
  changed files are re-embedded; deleted files are removed. Optional front
  matter (`title`, `company`, `year`, `type`) enables company filtering. For
  PDFs, convert to text first (e.g. with `pypdf`).
- **Changing the embedding model** changes the vector size: run
  `python -m app.ingest --rebuild`.

## Not production-ready yet

- No authentication on the API.
- Analyses are not stored; each question is a fresh run.
- Answers arrive in one response after 20 to 60 s; streaming progress to the UI would be the next step.
