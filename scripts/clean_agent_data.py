"""Safely remove only the local Turtle Agent runtime directory."""

from __future__ import annotations

import argparse
import os
import shutil
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser(description="Remove local Turtle Agent SQLite/artifact runtime data")
    parser.add_argument("--yes", action="store_true", help="Confirm removal")
    args = parser.parse_args()
    root = Path(os.getenv("TURTLE_AGENT_HOME", Path(__file__).resolve().parents[1] / ".turtle-agent")).resolve()
    project_root = Path(__file__).resolve().parents[1]
    if not args.yes:
        parser.error(f"Refusing to remove {root}. Re-run with --yes after verifying the target.")
    if root == project_root or project_root not in root.parents:
        parser.error("Refusing to remove a directory outside this project.")
    if root.exists():
        shutil.rmtree(root)
        print(f"Removed local Turtle Agent runtime: {root}")
    else:
        print(f"No local Turtle Agent runtime found: {root}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
