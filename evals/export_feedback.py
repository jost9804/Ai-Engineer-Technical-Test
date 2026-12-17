"""Add eval cases for every reply staff edited and every recommendation they rejected.

cd backend
uv run python ../evals/export_feedback.py
uv run python ../evals/run.py --feedback
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "backend"), str(ROOT)]

from evals.feedback import cases_from_decisions, merge, write_cases  # noqa: E402
from evals.suite import FEEDBACK_FILE, load_cases  # noqa: E402


def main() -> int:
    cases, added = merge(load_cases(FEEDBACK_FILE), cases_from_decisions())
    write_cases(cases)
    print(f"{added} new case(s) from staff feedback; {len(cases)} in {FEEDBACK_FILE.name}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
