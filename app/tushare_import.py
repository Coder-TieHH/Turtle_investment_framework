"""本地 Tushare Markdown 快照的确定性导入器。"""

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
    """从每个非空表格单元提取一条原子事实，并保留所在行。"""
    section, header, result = "unclassified", None, []
    for raw_line in markdown.splitlines():
        line = raw_line.strip()
        if line.startswith("## "):
            section, header = line[3:].strip(), None
            continue
        if line.startswith("#"):
            # 子标题通常表示同一大节内开始了一张方向不同的新表。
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
        # 部分衍生表采用转置布局：每行一个年度，后续列为指标（如 §17.3 实际现金收入）。
        # 仍以普通表的“指标/期间”形式保留这些单元格。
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
