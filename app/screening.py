"""将既有确定性龟龟选股器暴露为应用任务的适配层。"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

from app.database import Database


def run_screening(
    db: Database,
    screening_id: str,
    config: dict[str, Any],
    project_root: Path,
    runtime_root: Path,
) -> None:
    """选股器不使用 LLM；失败状态会明确展示在界面上。"""
    db.update_screening(screening_id, status="running")
    scripts_dir = str(project_root / "scripts")
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    try:
        from screener_config import ScreenerConfig
        from screener_core import TushareScreener

        # 缓存属于运行时数据，绝不作为受版本控制的项目产物。
        screener_config = ScreenerConfig(cache_dir=str(runtime_root / "screener-cache"))
        for key in ("min_roe", "max_pe", "min_gross_margin"):
            if config.get(key) is not None:
                setattr(screener_config, key, config[key])
        result = TushareScreener(config=screener_config).run(
            tier1_only=config.get("tier1_only", False), tier2_limit=config.get("tier2_limit"),
        )
        columns = [str(column) for column in result.columns]
        records = result.head(500).where(result.notna(), None).to_dict(orient="records")
        db.update_screening(screening_id, status="completed", result={"columns": columns, "rows": records, "total": len(result)})
    except Exception as exc:
        db.update_screening(screening_id, status="failed", error=str(exc))
