"""仅在回环地址启动本地龟龟投资 Agent。"""

from __future__ import annotations

import os
from pathlib import Path

import uvicorn


if __name__ == "__main__":
    project_root = Path(__file__).resolve().parents[1]
    # 直接执行时 ``scripts/`` 会成为导入根目录；app_dir 也会传给 Uvicorn 的 Windows 重载子进程。
    uvicorn.run(
        "app.main:app",
        host="127.0.0.1",
        port=int(os.getenv("TURTLE_AGENT_PORT", "8000")),
        reload=True,
        app_dir=str(project_root),
        reload_dirs=[str(project_root)],
    )
