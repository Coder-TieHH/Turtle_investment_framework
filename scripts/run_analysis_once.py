"""Run one persisted Turtle analysis task outside Uvicorn's reload process."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

# Direct execution makes ``scripts/`` the import root on Windows.
PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.main import make_services


def main() -> None:
    parser = argparse.ArgumentParser(description="Run one local Turtle research task")
    parser.add_argument("run_id")
    parser.add_argument("--final-report-only", action="store_true")
    args = parser.parse_args()
    db, artifacts, service = make_services()
    if args.final_report_only:
        service.run_model_final_report(args.run_id)
        service.generate_draft_report(args.run_id)
    else:
        service.run_full_research(args.run_id)
    print(artifacts.draft_report_path(args.run_id))


if __name__ == "__main__":
    main()
