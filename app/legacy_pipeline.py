"""Compatibility contracts for the original Turtle research pipeline.

The original project used separate prompts to turn pre-located annual-report
sections into a small, strategy-specific data pack.  This module preserves
that responsibility without reviving a Markdown prompt coordinator: a model
may extract source text into this schema, while all later calculations remain
deterministic and auditable.
"""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field


LEGACY_PIPELINE_SCHEMA_VERSION = "1.0"


class EvidenceBackedValue(BaseModel):
    """One source value; uncertainty is explicit rather than filled in."""

    label: str = Field(min_length=1, max_length=120)
    value: str = Field(min_length=1, max_length=500)
    unit: Optional[str] = Field(default=None, max_length=40)
    evidence_id: str
    quote: str = Field(min_length=3, max_length=1000)
    status: Literal["confirmed", "provisional", "uncertain", "missing"] = "confirmed"
    note: Optional[str] = Field(default=None, max_length=300)


class PdfStrategySection(BaseModel):
    """One of the legacy P2/P3/P4/P6/P13/SUB extraction targets."""

    key: Literal["P2", "P3", "P4", "P6", "P13", "SUB"]
    title: str = Field(min_length=1, max_length=100)
    status: Literal["available", "missing", "uncertain"]
    summary: str = Field(default="", max_length=900)
    # The source data pack is a decision input, not a transcription of every
    # annual-report table.  Keeping the most material 12 rows per target also
    # avoids Claude-compatible gateways truncating an otherwise valid schema
    # response halfway through JSON.
    values: list[EvidenceBackedValue] = Field(default_factory=list, max_length=12)
    warnings: list[str] = Field(default_factory=list, max_length=10)


class PdfStrategyExtraction(BaseModel):
    """Typed equivalent of the legacy ``data_pack_report.md`` artifact."""

    schema_version: Literal["1.0"] = LEGACY_PIPELINE_SCHEMA_VERSION
    document_kind: Literal["annual_report", "interim_report", "unknown"] = "unknown"
    sections: list[PdfStrategySection] = Field(default_factory=list, max_length=6)
    unresolved_items: list[str] = Field(default_factory=list, max_length=30)

    def by_key(self, key: str) -> Optional[PdfStrategySection]:
        return next((section for section in self.sections if section.key == key), None)


def render_pdf_strategy_data_pack(extraction: PdfStrategyExtraction) -> str:
    """Human-readable compatibility artifact, never a calculation input parser."""

    lines = [
        "# 年报附注策略数据包（结构化提取）", "",
        f"> Schema：{extraction.schema_version}；报告类型：{extraction.document_kind}",
        "> 仅记录原文提取；存疑或缺失数据不作补全。", "",
    ]
    for key in ("P2", "P3", "P4", "P6", "P13", "SUB"):
        section = extraction.by_key(key)
        if not section:
            lines.extend([f"## {key}", "- ⚠️ 未提取。", ""])
            continue
        lines.extend([f"## {key}. {section.title}", f"- 状态：{section.status}"])
        if section.summary:
            lines.extend(["", section.summary])
        if section.values:
            lines.extend(["", "| 字段 | 值 | 单位 | 状态 |", "|---|---:|---|---|"])
            for item in section.values:
                lines.append(f"| {item.label} | {item.value} | {item.unit or '-'} | {item.status} |")
        lines.extend([f"- ⚠️ {warning}" for warning in section.warnings])
        lines.append("")
    if extraction.unresolved_items:
        lines.extend(["## 待补充", ""] + [f"- ⚠️ {item}" for item in extraction.unresolved_items] + [""])
    return "\n".join(lines)


PDF_EXTRACTION_SYSTEM_PROMPT = """你是龟龟投资策略的年报附注数据提取员。
任务仅是将已提供、带 evidence_id 的年报页文本提取为 JSON；不得投资分析、估值、计算、联网或编造数据。

必须覆盖以下旧版字段：
- P2 受限现金：总额、构成、用途；
- P3 应收账款：总额、账龄、坏账准备、关联方应收；
- P4 关联交易：主要交易、关系、性质、金额、定价依据；
- P6 或有负债与承诺：担保、诉讼仲裁、资本和租赁承诺；
- P13 非经常性损益：资产处置、补贴、公允价值、汇兑、赔款、投资收益等；
- SUB 主要控股/参股公司及合并范围变化（仅适用时）。

每一个提取值必须给出原文 quote 和 evidence_id。每个章节最多保留12个对龟龟计算或风险判断最重要的字段；
表格其余行用 summary 概括且不填数字。quote 必须是单行原文，正确转义 JSON 字符。无法确认填 missing/uncertain，不得猜测。只返回 JSON。"""
