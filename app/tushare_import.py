"""Deterministic importer for local Tushare Markdown snapshots."""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class TushareCell:
    section: str
    metric: str
    period: str
    value: str
    quote: str


def parse_tushare_markdown(markdown: str) -> list[TushareCell]:
    """Extract one atomic fact per non-empty table cell, retaining its row."""
    section, header, result = "unclassified", None, []
    for raw_line in markdown.splitlines():
        line = raw_line.strip()
        if line.startswith("## "):
            section, header = line[3:].strip(), None
            continue
        if not line.startswith("|"):
            continue
        cells = [cell.strip() for cell in line.strip("|").split("|")]
        if not cells or all(re.fullmatch(r"[-: ]+", cell or "") for cell in cells):
            continue
        if header is None:
            header = cells
            continue
        if len(cells) < 2:
            continue
        metric = cells[0]
        if not metric or metric in {"项目", "指标"}:
            continue
        for index, value in enumerate(cells[1:], start=1):
            if not value or value in {"—", "-", "N/A"}:
                continue
            period = header[index] if index < len(header) and header[index] else f"column-{index}"
            result.append(TushareCell(section, metric, period, value, raw_line))
    return result
