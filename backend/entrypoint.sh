#!/bin/sh
# Create missing tables, load sample data where tables are empty, refresh the read-only
# role, sync documents (masking personal data), then start the API.
set -e
python -m app.seed_data --if-empty
python -m app.ingest
exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --no-server-header
