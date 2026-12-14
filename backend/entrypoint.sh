#!/bin/sh
# Load sample data if the database is empty, sync documents, then start the API.
set -e
python -m app.seed_data --if-empty
python -m app.ingest
exec uvicorn app.main:app --host 0.0.0.0 --port 8000
