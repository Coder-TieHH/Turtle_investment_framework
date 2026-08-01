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
        if line.startswith("#"):
            # A subheading generally starts a new table with a different
            # orientation while remaining in the same high-level section.
            header = None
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
        # Some derived tables are transposed: each row is a year and each
        # subsequent column is a metric (for example §17.3 real cash income).
        # Preserve those cells in the same metric/period form as normal tables.
        if header[0] in {"年份", "年度", "年"}:
            period = cells[0]
            if not re.fullmatch(r"\d{4}(?:Q[1-4]|H1)?", period):
                continue
            for index, metric in enumerate(header[1:], start=1):
                if index >= len(cells):
                    continue
                value = cells[index]
                if not metric or not value or value in {"—", "-", "N/A"}:
                    continue
                result.append(TushareCell(section, metric, period, value, raw_line))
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
