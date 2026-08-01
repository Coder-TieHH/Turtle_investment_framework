"""Start the local Turtle Investment Agent on the loopback interface only."""

from __future__ import annotations

import os
from pathlib import Path

import uvicorn


if __name__ == "__main__":
    project_root = Path(__file__).resolve().parents[1]
    # `scripts/` is otherwise the import root when this file is executed directly.
    # app_dir is also propagated to Uvicorn's Windows reload subprocess.
    uvicorn.run(
        "app.main:app",
        host="127.0.0.1",
        port=int(os.getenv("TURTLE_AGENT_PORT", "8000")),
        reload=True,
        app_dir=str(project_root),
        reload_dirs=[str(project_root)],
    )
