# Financial Analysis Agent

An agentic web app for financial analysis. You ask a question in the browser;
a Claude agent in the Python backend decides which tools to use:

1. **query_database**: read-only SQL against PostgreSQL (the numbers),
2. **search_documents**: RAG retrieval over reports and notes with pgvector (the reasons behind the numbers),
3. **create_chart**: chart specs that the React frontend renders,

and then writes a Markdown analysis with citations. The UI shows the answer,
the charts (each with a table view), the document passages used, and every
step the agent took.

> **Sample data.** The database is seeded with three fictional companies,
> synthetic quarterly figures for 2023 to 2025, and 400 fake loyalty-programme
> customers (names, e-mails, phones, IBANs) to exercise the privacy controls.
> `backend/data/docs/` holds short made-up reports, including a customer
> service log with personal data. Replace all of it with your real data (see
> "Using your own data").

> **Customer data protection.** Personal data never reaches Claude: the agent
> sees customers only as aggregated, k-anonymous statistics, and all text is
> masked for personal data before it is embedded, stored or sent. Every API
> call needs an access token. See [PRIVACY.md](PRIVACY.md) for each measure.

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
   ├─ customer_segment_summary (view)   ← agent SQL: aggregated, groups of 5+ only
   ├─ customers, customer_orders        ← personal data: not readable by the agent
   └─ documents, document_chunks        ← masked text: embeddings + full-text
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
    privacy.py       Personal-data masking (known customers, patterns, NER)
    logging_setup.py Log filter that masks personal data
    seed_data.py     Sample financial and customer data
  data/docs/         Sample documents (Markdown with front matter)
  tests/             Tests against a real Postgres (no Claude API key needed)
frontend/            React + Vite + Recharts, served by nginx in Docker
```

## Run it with Docker (everything)

Requirements: Docker Desktop (or Docker Engine with Compose v2.24+) and an
Anthropic API key from console.anthropic.com.

```bash
cp .env.example .env
# Fill in ANTHROPIC_API_KEY, APP_ACCESS_TOKEN, POSTGRES_PASSWORD and READONLY_PASSWORD.
# Generate random values with: python -c "import secrets; print(secrets.token_urlsafe(32))"
docker compose up --build
```

Open http://localhost:8080 and sign in with your `APP_ACCESS_TOKEN`. On first
start the backend seeds the sample data, downloads the embedding model (~70 MB,
cached in a volume) and ingests the documents, masking personal data on the
way. Only the frontend is published, on `127.0.0.1:8080`; the database and the
backend are not reachable from outside Docker.

## Run it for development

Database in Docker, backend and frontend on your machine with hot reload:

```bash
cp .env.example .env               # fill in the keys and passwords; uncomment CORS_ORIGINS
docker compose -f docker-compose.yml -f docker-compose.dev.yml up -d db   # Postgres on localhost:5432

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
reset the sample data). `tests/test_privacy.py` checks each privacy control:

```bash
cd backend && python -m pytest
```

`tests/test_smoke.py` needs no database or API key: it checks that the API starts, that
every data endpoint rejects a missing or wrong token, and that the API docs are off.

### Formatting, lint and frontend tests

```bash
cd backend && pip install -r requirements-dev.txt && ruff format . && ruff check .   # settings in backend/pyproject.toml
cd frontend && npm run format && npm run lint && npm test                          # Prettier: frontend/.prettierrc.json
```

The frontend needs Node 22.12 or later (`nvm use` reads `.nvmrc`). In VS Code, install the
recommended extensions (Prettier, Ruff, ESLint) and files are formatted on save
(`.vscode/settings.json`).

### Pre-commit hook

`npm install` in `frontend/` turns on the hook in `.githooks/pre-commit` (or run
`git config core.hooksPath .githooks`). Before each commit it checks only the parts the
commit touches:

- **backend/**: formats the staged Python files with Ruff, then runs `ruff check .` and `pytest`
- **frontend/**: formats the staged files with Prettier, then runs `npm run lint` and `npm test`

Formatted files are staged again automatically. A file that also has unstaged changes is only
checked, not rewritten, so the hook never commits work you didn't stage. If Postgres isn't
running, the database tests are skipped and listed as SKIPPED. If it is running, they reset
the sample data, just like running `pytest` by hand. The hook expects the backend venv in
`backend/.venv`. Skip it in an emergency with `git commit --no-verify`. CI runs the same
checks, including `ruff format --check` and `npm run format:check`.

ESLint (`frontend/eslint.config.js`) also fails on any literal text in JSX, so every
user-facing string has to go through react-intl. `npm test` runs a Vitest smoke test that
renders the app with a stubbed API (sign-in, main screen, 401 handling) and checks that
`en.json` and the code use exactly the same message ids. GitHub Actions
(`.github/workflows/ci.yml`) runs all of this on every pull request.

### Commits and changelog

Commit messages start with a [Conventional Commits](https://www.conventionalcommits.org) prefix,
optionally with a scope: `feat: export charts`, `fix(backend): handle empty results`. The
`.githooks/commit-msg` hook rejects other messages.

| Prefix | In the changelog |
|---|---|
| `feat`, `fix`, `perf`, `refactor`, `docs`, `revert` | yes, each in its own section |
| `chore`, `ci`, `build`, `test`, `style` | no |
| any type with `!`, e.g. `feat!:` | yes, marked as breaking |

[CHANGELOG.md](CHANGELOG.md) is generated from those messages by git-cliff (settings in
`cliff.toml`), so don't edit it by hand. Update it from the repository root after committing:

```bash
npx git-cliff@2.14.2 -o CHANGELOG.md
```

For a release, put the unreleased changes under a version, commit, and tag that commit:

```bash
npx git-cliff@2.14.2 --tag v0.1.0 -o CHANGELOG.md
git add CHANGELOG.md && git commit -m "chore: release v0.1.0" && git tag v0.1.0
```

### Translations

All UI text lives in `frontend/src/i18n/en.json`, keyed by id and written in ICU message
syntax (plurals, numbers, rich-text tags). To add a language, copy it to e.g. `cs.json`,
translate the values and register it in `frontend/src/i18n/locales.js`; the browser's
language picks it. Error details sent by the backend stay in English.

## Configuration

Set these in `.env`. The backend loads it for local runs and Docker Compose passes it to the container.

| Variable | Default | Meaning |
|---|---|---|
| `ANTHROPIC_API_KEY` | none | Claude API key |
| `APP_ACCESS_TOKEN` | none (required) | Token for the web UI and API, at least 24 characters |
| `CLAUDE_MODEL` | `claude-opus-5-5` | Model for the agent |
| `CLAUDE_EFFORT` | `high` | `low` / `medium` / `high` / `xhigh` / `max`. Lower is faster and cheaper |
| `AGENT_MAX_STEPS` | `12` | Max model calls per question |
| `EMBEDDING_PROVIDER` | `fastembed` | `fastembed`, `voyage` or `hash` (tests only) |
| `EMBEDDING_MODEL` | provider default | e.g. `BAAI/bge-small-en-v1.5`, `voyage-3.5` |
| `VOYAGE_API_KEY` | none | Needed for `voyage` |
| `ALLOW_EXTERNAL_EMBEDDINGS` | `false` | Must be `true` to use `voyage`, because masked document text then leaves your infrastructure |
| `POSTGRES_PASSWORD`, `READONLY_PASSWORD` | none (required in Docker) | Database passwords. The owner password is applied when the DB volume is first created; the read-only one on every start |
| `DATABASE_URL`, `READONLY_DATABASE_URL` | localhost, built from the passwords above | Override to use another database |
| `MIN_GROUP_SIZE` | `5` | Smallest customer group the agent can see |
| `PII_NER` | `spacy` | Mask names of people in free text with spaCy, or `off` |
| `PII_NER_MODEL` | `en_core_web_sm` | e.g. `xx_ent_wiki_sm` for multilingual documents |
| `PII_ALLOWLIST` | none | Comma-separated terms that must never be masked |
| `CORS_ORIGINS` | `http://localhost:8080` in Docker | Browser origins allowed to call the API |
| `ENABLE_API_DOCS` | `false` | Serve OpenAPI docs at `/api/docs` |
| `DOCS_DIR` | `backend/data/docs` | Folder of `.md` / `.txt` documents |

The agent uses adaptive thinking and has server-side refusal fallbacks enabled
(`fallbacks="default"`), so a request declined by a safety classifier is
retried on a fallback model in the same call.

## Using your own data

- **Financial data.** Load your tables into Postgres and list them in
  `AGENT_TABLES` in `db.py`; `ensure_readonly_role` grants the read-only role
  access to exactly those. **Never list a table with personal data there.**
  Expose customer data through an aggregated view like
  `customer_segment_summary` instead. The agent reads the schema, including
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

- One shared access token instead of per-user sign-in (see PRIVACY.md for the list of steps before real customer data).
- No HTTPS in the Compose setup; put a TLS-terminating proxy in front.
- Analyses are not stored; each question is a fresh run.
- Answers arrive in one response after 20 to 60 s; streaming progress to the UI would be the next step.
