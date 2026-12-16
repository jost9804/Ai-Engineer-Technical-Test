# Fee Refund Assistant

A web app that helps credit union staff review overdraft fee refund requests. An agent gathers the evidence, applies the refund policy and drafts a reply; a staff member approves, edits or rejects the recommendation.

> Work in progress: architecture docs and the demo video come next.

## Quick start

Requirements: Docker Desktop.

```bash
cp .env.example .env
docker compose up --build
```

Open the review screen at http://localhost:5173. Pick a request: it is analyzed as soon as you open it, and you can approve, edit or reject the suggested decision.

Check that the API is running:

```bash
curl localhost:8000/health
# {"status":"ok","database":"ok"}
```

On startup the backend runs the database migrations and loads the demo data.

## How it works

The model reads the message and writes the reply. Every money decision is plain, tested code.

```text
classify -> gather_evidence -> analyze_fee -> apply_policy -> draft_reply -> finish
    \               \                \
     +----------------+----------------+--> manual_review -> finish
```

| Step | What it does |
|---|---|
| `classify` | Claude Haiku reads the conversation and returns intent, language, the fee date the member mentions, their first name and whether the message tries to give orders (structured output). |
| `gather_evidence` | Loads accounts, the last 30 days of transactions, refunds in the last 12 months and good standing, in parallel, with the read-only database user. |
| `analyze_fee` | Finds the overdraft fee and replays that day with deposits first: if the balance would have stayed at or above $0, the fee was caused by posting order. |
| `apply_policy` | Applies the policy in order: fee caused by posting order, yearly limit, good standing, staff approval limit. Quotes the policy it used. |
| `draft_reply` | Claude Sonnet writes the reply from the facts only (first name, language, what happened, what we do). It never sees the member's message or account numbers. The draft is checked before staff see it. |
| `finish` | Saves the recommendation on the case, with cost and latency. |

Every step writes a row to `agent_runs` (status, latency, tokens, cost, error).

**When something goes wrong**

| Problem | What happens |
|---|---|
| Model times out or is down (or no API key) | The rules still run; the case goes to review without a draft, and the reason is shown. |
| Model is not sure what the member wants (confidence < 0.7) | Case goes to review. |
| Several fees and the member didn't say which | The draft asks the member which fee they mean. |
| Drafter fails, or the draft mentions an amount that isn't in the case | The recommendation stays; the draft is dropped and the reason is shown. |
| Message tries to give orders ("ignore previous instructions...") | Flagged on the case and ignored; the decision follows the policy. |

## API

| Endpoint | Description |
|---|---|
| `GET /health` | API and database status. |
| `GET /cases` | Case list for the review screen. |
| `GET /cases/{id}` | Conversation, masked accounts (`••4521`), recommendation, evidence, decision and agent steps. |
| `POST /cases/{id}/run` | Runs the agent. `409` if it is already running. Limited to 5 per minute. |
| `POST /cases/{id}/decision` | `{"action": "approve" \| "edit" \| "reject", "reply"?, "note"?}` with an `Idempotency-Key` header. |

Decisions are safe to retry: the same key returns the same answer, and a second decision on a case returns `409`. Approving a refund posts a `COURTESY PAY FEE REFUND` transaction and an audit log entry in the same database transaction. The amount always comes from the recommendation, never from the request.

Errors always look like `{"message": "...", "request_id": "..."}`. The `X-Request-ID` header is on every response and in every log line (JSON logs). All endpoints are limited to 30 requests per minute.

## Review screen

- **Queue** on the left: open requests and decided ones, with status, suggested refund and a mark on messages that tried to give instructions.
- **Request** on the right, in the order staff need it: the member's message, the suggested decision and its reason, what we found (the fee day in posting order, the same day replayed with deposits first, the policy checks and the exact policy text), the reply, and the actions.
- **Actions**: approve and send the drafted reply, edit it first, or reject the recommendation. Each click creates its own `Idempotency-Key`, so a retried request can't refund twice. A typical refund takes two clicks: open the request, approve.
- **See how this was decided** lists each agent step with its time and cost.
- Errors show the server's message and a reference (the request ID) to share with support.

## Language model

Set `ANTHROPIC_API_KEY` in `.env`. Without it the app still works: cases get the rule-based recommendation and go to review without a draft.

- Classifier: `claude-haiku-5-5`, drafter: `claude-sonnet-5-5` (both configurable).
- 20 second timeout and 2 retries per call.
- On the Claude API, the drafter uses server-side fallbacks: if a request is refused, it is retried on a fallback model.
- To use Amazon Bedrock instead, set `LLM_PROVIDER=bedrock` and `AWS_REGION`; credentials come from the usual AWS environment.

Run the agent on one case from the command line:

```bash
cd backend
uv run python -m agents.graph 1
```

## Evals

`evals/cases.yaml` has 13 cases: the 10 demo members plus 3 prompt injection attempts. Each one says which decision, language and refund amount to expect, whether the message must be flagged and whether a reply draft must be ready.

`evals/run.py` runs the full agent on each case with the real language model, in a separate `app_eval` database, and prints one row per case plus a summary:

```text
Case  Expected       Got            Lang  Flag  Draft  Cost     Time   Result
S1    refund         refund         en    no    yes    $0.0030  2.4 s  pass
...
Passed 13/13 (100%). Total cost $0.0400. Median latency 2.6 s.
```

```bash
cd backend
uv run python ../evals/run.py           # all cases (needs ANTHROPIC_API_KEY)
uv run python ../evals/run.py S5 INJ2   # some cases
```

The numbers above show the format only; run it with your key to get real results. The runner itself is tested without the model in `tests/test_evals.py`.

## Quality checks

- **CI** (`.github/workflows/ci.yml`) runs on every push and pull request: ruff, mypy and pytest against a Postgres service for the backend; oxlint, Prettier, Vitest and the production build for the frontend.
- **pre-commit** runs the same linters and formatters before each commit. Install it once with `uvx pre-commit install` (needs uv and Node).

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

Frontend (Node 20 or newer), in a second terminal. Vite forwards `/api` to the backend on port 8000:

```bash
cd frontend
npm install
npm run dev
```

Run the checks. Tests use a separate `app_test` database that is created and seeded automatically; database tests are skipped when Postgres is not running. The language model is never called in tests.

```bash
cd backend
uv run pytest
uv run ruff check . ../tests ../evals
uv run mypy . ../evals

cd ../frontend
npm run lint
npm run format:check
npm test
npm run build
```

## Project structure

```text
backend/
  api/        HTTP endpoints
  agents/     agent flow and decision rules
  tools/      read-only data access used by the agent
  services/   case views, decisions, refund execution
  db/         models, migrations and seed data
  core/       settings, logging, errors
frontend/     staff review screen (React, TanStack Query, Tailwind)
evals/        eval cases and runner (real language model)
tests/        automated tests
docs/         architecture and agent flow diagrams
```

## Notes

This project was developed with the assistance of AI tools.
