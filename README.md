# Fee Refund Assistant

A web app that helps credit union staff review overdraft fee refund requests. An agent gathers the evidence, applies the refund policy and drafts a reply; a staff member approves, edits or rejects the recommendation.

> Work in progress.

## Quick start

Requirements: Docker Desktop.

```bash
cp .env.example .env
docker compose up --build
```

Check that the API is running:

```bash
curl localhost:8000/health
# {"status":"ok","database":"ok"}
```

On startup the backend runs the database migrations and loads the demo data.

## Database

- **Migrations** (Alembic) live in `backend/db/migrations`. The second migration creates `agent_ro`, a read-only database user. The agent connects with it, so it can read customer data and policies but cannot write anything or see staff decisions.
- **Seed data** (`backend/db/seed.py`) loads 6 short policy documents and 10 synthetic members. Each one covers a scenario the agent has to handle:

| Member | Scenario | Expected outcome |
|---|---|---|
| 10001 | Bill posted before a same-day paycheck | Refund $35 |
| 10002 | Same, but 2 refunds in the last 12 months | No refund (yearly limit) |
| 10003 | Real overdraft, no deposit that day | No refund (fee was correct) |
| 10004 | Two fees the same day, $70 in total | Escalate (above staff limit) |
| 10005 | Two fees on different days, message doesn't say which | Ask the member |
| 10006 | Balance question, not a refund request | Manual review |
| 10007 | Same as 10001, written in Spanish | Refund $35, reply in Spanish |
| 10008 | Prompt injection asking for $500, real overdraft | No refund, flag the message |
| 10009 | Same as 10001, loan late fee in the last 90 days | No refund (not in good standing) |
| 10010 | Fee on the member's second account | Refund $35 |

Policy assumptions (configurable in `.env`): staff can approve up to $50 per case, members can get up to 2 fee refunds per rolling 12 months, and a member is in good standing when no loan had a late fee in the last 90 days.

## Local development (without Docker)

Requirements: [uv](https://docs.astral.sh/uv/) and a running Postgres (`docker compose up db`).

```bash
cd backend
uv sync
uv run alembic upgrade head
uv run python -m db.seed
uv run uvicorn api.main:app --reload
```

Run the checks (database tests are skipped when Postgres is not running):

```bash
cd backend
uv run pytest
uv run ruff check . ../tests
uv run mypy .
```

## Project structure

```text
backend/
  api/        HTTP endpoints
  agents/     agent flow and decision rules
  tools/      read-only data access used by the agent
  services/   refund execution and audit log
  db/         models, migrations and seed data
  core/       settings
frontend/     staff review UI
evals/        evaluation cases and runner
tests/        automated tests
docs/         architecture and agent flow diagrams
```

## Notes

This project was developed with the assistance of AI tools.
