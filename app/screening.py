"""Adapter that exposes the existing deterministic Turtle Screener as an app task."""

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
    """No LLM participates in the screener; failures remain visible to the UI."""
    db.update_screening(screening_id, status="running")
    scripts_dir = str(project_root / "scripts")
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    try:
        from screener_config import ScreenerConfig
        from screener_core import TushareScreener

        # Caches are runtime data, never source-controlled project output.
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
