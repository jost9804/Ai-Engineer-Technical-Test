"""The API for the end-to-end tests: its own database with fresh demo data, and the fake model.

uv run python -m e2e.serve   # http://127.0.0.1:8001
"""

import os
import sys

import uvicorn

from db.admin import prepare_database, use_database_copy


def main() -> None:
    # Always the fake model and a fake key, whatever the shell has: these tests must never
    # reach the real API.
    os.environ["ANTHROPIC_API_KEY"] = "e2e-test-key"
    os.environ["ANTHROPIC_BASE_URL"] = "http://127.0.0.1:8790"
    os.environ["LLM_PROVIDER"] = "anthropic"
    if not prepare_database(use_database_copy("e2e")):
        sys.exit("Postgres is not running.")

    from api.main import app  # after the database switch, so the app uses the e2e copy

    uvicorn.run(app, host="127.0.0.1", port=int(os.environ.get("E2E_API_PORT", "8001")))


if __name__ == "__main__":
    main()
