"""Financial analysis agent backend."""

from pathlib import Path

from dotenv import load_dotenv

# For local runs: read the repo-root .env (Docker Compose passes the same values as env vars).
load_dotenv(Path(__file__).resolve().parents[2] / ".env")
