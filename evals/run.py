"""Run the agent evals with the real language model.

They use a separate `<db>_eval` database, so the demo data is never touched.

    cd backend
    uv run python ../evals/run.py            # all cases
    uv run python ../evals/run.py S1 INJ2    # only some cases
    uv run python ../evals/run.py --feedback # also the cases from staff feedback
"""

import argparse
import asyncio
import logging
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "backend"), str(ROOT)]

from agents.llm import llm_configured  # noqa: E402
from core.logging import configure_logging  # noqa: E402
from db.admin import prepare_database, use_database_copy  # noqa: E402
from evals.suite import FEEDBACK_FILE, load_cases, report, run_suite  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("cases", nargs="*", help="case IDs to run (default: all)")
    parser.add_argument(
        "--feedback",
        action="store_true",
        help=f"also run the cases in {FEEDBACK_FILE.name} (see export_feedback.py)",
    )
    args = parser.parse_args()

    configure_logging(logging.WARNING)
    if not llm_configured():
        print("Set ANTHROPIC_API_KEY (or LLM_PROVIDER=bedrock) to run the evals.", file=sys.stderr)
        return 2

    cases = load_cases() + (load_cases(FEEDBACK_FILE) if args.feedback else [])
    if args.cases:
        wanted = {c.upper() for c in args.cases}
        cases = [c for c in cases if c.id in wanted]
        if not cases:
            print(f"No cases match {', '.join(sorted(wanted))}.", file=sys.stderr)
            return 2

    if not prepare_database(use_database_copy("eval")):
        print("Postgres is not running. Start it with: docker compose up db", file=sys.stderr)
        return 2

    results = asyncio.run(run_suite(cases))
    print(report(results))
    return 0 if all(r.passed for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
