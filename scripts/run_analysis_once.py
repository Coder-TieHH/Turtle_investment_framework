"""Run one persisted Turtle analysis task outside Uvicorn's reload process."""

from __future__ import annotations

import argparse

from app.main import make_services


def main() -> None:
    parser = argparse.ArgumentParser(description="Run one local Turtle research task")
    parser.add_argument("run_id")
    args = parser.parse_args()
    db, artifacts, service = make_services()
    service.run_full_research(args.run_id)
    print(artifacts.draft_report_path(args.run_id))


if __name__ == "__main__":
    main()
