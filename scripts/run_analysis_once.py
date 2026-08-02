"""在 Uvicorn 重载进程外运行一项已持久化的龟龟分析任务。"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

# Windows 直接执行时 ``scripts/`` 会成为导入根目录，需补入项目根目录。
PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.main import make_services


def main() -> None:
    parser = argparse.ArgumentParser(description="运行一项本地龟龟研究任务")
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
