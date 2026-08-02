"""Structured qualitative research and report compilation for Turtle v2.

The old project used long Markdown prompts as the contract between agents.  This
module keeps the same D1--D6 and final-report contract, but makes it explicit
and versioned so model prose is a stored research artifact rather than control
flow.
"""

from __future__ import annotations

import json
from typing import Literal

from pydantic import BaseModel, Field

from app.turtle import TurtleResult, TurtleSnapshot


RESEARCH_SCHEMA_VERSION = "1.0"


class ResearchItem(BaseModel):
    statement: str = Field(min_length=1, max_length=1600)
    evidence_ids: list[str] = Field(default_factory=list, max_length=12)
    fact_ids: list[str] = Field(default_factory=list, max_length=12)
    calculation_keys: list[str] = Field(default_factory=list, max_length=12)
    status: Literal["confirmed", "provisional", "missing"] = "provisional"


class QualitativeDimension(BaseModel):
    key: Literal["D1", "D2", "D3", "D4", "D5", "D6"]
    title: str = Field(min_length=2, max_length=80)
    rating: str = Field(min_length=1, max_length=40)
    summary: str = Field(min_length=1, max_length=2400)
    findings: list[ResearchItem] = Field(default_factory=list, max_length=10)
    risks: list[ResearchItem] = Field(default_factory=list, max_length=8)
    monitoring: list[str] = Field(default_factory=list, max_length=6)
    status: Literal["confirmed", "provisional", "missing"] = "provisional"


class ModelRecommendation(BaseModel):
    action: Literal["buy", "watch", "avoid", "wait_for_validation"]
    confidence: Literal["high", "medium", "low"] = "low"
    conclusion: str = Field(min_length=1, max_length=1800)
    rationale: list[ResearchItem] = Field(default_factory=list, max_length=8)
    next_steps: list[str] = Field(default_factory=list, max_length=8)
    observation_conditions: list[str] = Field(default_factory=list, max_length=8)
    risk_boundary: list[str] = Field(default_factory=list, max_length=8)
    divergence_from_turtle: str = Field(default="", max_length=1200)
    status: Literal["confirmed", "provisional", "missing"] = "provisional"


class ResearchSynthesis(BaseModel):
    schema_version: Literal[RESEARCH_SCHEMA_VERSION] = RESEARCH_SCHEMA_VERSION
    executive_summary: str = Field(min_length=1, max_length=2500)
    dimensions: list[QualitativeDimension] = Field(min_length=6, max_length=6)
    thesis: str = Field(min_length=1, max_length=2500)
    catalysts: list[ResearchItem] = Field(default_factory=list, max_length=8)
    counter_thesis: list[ResearchItem] = Field(default_factory=list, max_length=8)
    recommendation: ModelRecommendation
    unresolved_items: list[str] = Field(default_factory=list, max_length=20)

    def by_key(self) -> dict[str, QualitativeDimension]:
        return {item.key: item for item in self.dimensions}


def fallback_synthesis() -> ResearchSynthesis:
    titles = {
        "D1": "商业模式与资本特征", "D2": "竞争优势与护城河", "D3": "外部环境",
        "D4": "管理层与公司治理", "D5": "MD&A 解读", "D6": "控股结构分析",
    }
    return ResearchSynthesis(
        executive_summary="尚未获得模型六维研究。以下报告保留全部龟龟计算，并将定性结论标记为待验证。",
        dimensions=[QualitativeDimension(key=key, title=title, rating="待验证", summary="⚠️ 数据或模型研究尚未完成。", status="missing")
                    for key, title in titles.items()],
        thesis="在补充年报、治理与行业证据前，不应将定性判断视为已确认事实。",
        recommendation=ModelRecommendation(action="wait_for_validation", conclusion="等待补充可追溯资料后再判断。", next_steps=["上传或保存官方年报", "运行六维研究"], status="missing"),
        unresolved_items=["六维商业质量研究尚未生成"],
    )


def _status(value: str) -> str:
    return {"confirmed": "已确认", "provisional": "⚠️ 存疑", "missing": "⚠️ 缺失"}[value]


def _num(value: float | None, digits: int = 2) -> str:
    return "数据不足" if value is None else f"{value:,.{digits}f}"


def _item_line(item: ResearchItem) -> str:
    # Confirmed statements are the report body, not an audit log.  Keep the
    # internal evidence identifiers out of normal reading and surface only
    # items that still require the user's attention.
    if item.status == "confirmed":
        return f"- {item.statement}"
    refs = []
    if item.evidence_ids:
        refs.append("证据 " + ", ".join(value[:8] for value in item.evidence_ids))
    if item.calculation_keys:
        refs.append("计算 " + ", ".join(item.calculation_keys))
    suffix = f"（{_status(item.status)}" + ("；" + "；".join(refs) if refs else "") + "）"
    return f"- {item.statement}{suffix}"


def _calculation_trace(snapshot: TurtleSnapshot, result: TurtleResult, market: str, holding_channel: str | None) -> list[str]:
    """Show the inputs and arithmetic behind the strategy's decision metrics.

    This is deliberately rendered from the immutable snapshot and the Python
    result, never from model prose.  It makes an analyst able to reproduce the
    important metrics with a calculator while keeping the report readable.
    """
    annuals = sorted(snapshot.annuals, key=lambda item: item.year, reverse=True)
    latest = annuals[0]
    payout_parts = [f"{item.year}: {_num(item.dividend_cash_mm / item.net_profit_mm * 100)}%"
                    for item in annuals[:3] if item.dividend_cash_mm is not None and item.net_profit_mm > 0]
    residual_parts: list[str] = []
    for item in annuals[:2]:
        row = next(row for row in result.annual_rows if row["year"] == item.year)
        if row["real_cash_revenue_mm"] is not None and row["operating_cash_expense_mm"] is not None:
            residual_parts.append(
                f"{item.year}: {_num(row['real_cash_revenue_mm'])} + {_num(row['retained_inflows_mm'])} − {_num(row['deducted_inflows_mm'])}"
                f" − {_num(row['operating_cash_expense_mm'])} − {_num(item.capex_mm)} − {_num(row['investment_deduction_mm'])} = {_num(row['residual_mm'])}"
            )
        else:
            residual_parts.append(
                f"{item.year}: OCF {_num(item.operating_cash_flow_mm)} − Capex {_num(item.capex_mm)} = {_num(next(row['residual_mm'] for row in result.annual_rows if row['year'] == item.year))}（降级口径）"
            )
    tax = result.dividend_tax_pct
    threshold_base = "max(3.50%, Rf + 2.00%)" if market == "CN" else "max(5.00%, Rf + 3.00%)"
    lines = [
        "### 关键指标计算过程", "",
        f"1. **Owner Earnings** = 归母净利润 + D&A × (1 − 维持性 Capex 系数) = {_num(latest.net_profit_mm)} + {_num(latest.depreciation_amortization_mm)} × (1 − {_num(snapshot.maintenance_capex_coefficient)}) = **{_num(result.owner_earnings_mm)} 百万{snapshot.currency}**。",
        f"2. **M（支付率锚定）** = 最近三年支付率算术平均：{'；'.join(payout_parts) or '数据不足'} = **{_num(result.payout_anchor_pct)}%**。",
        "3. **AA（真实可支配现金结余）**：" + "；".join(residual_parts) + f"；{result.aa_basis} = **{_num(result.aa_mm)} 百万{snapshot.currency}**。",
        f"4. **R（粗算穿透回报）** = (({_num(latest.net_profit_mm)} × {_num(result.payout_anchor_pct)}% × (1 − {tax:.2f}%)) + {_num(result.canceling_buyback_mm)}) ÷ {_num(snapshot.market_cap_mm)} × 100 = **{_num(result.gross_return_pct)}%**。",
        f"5. **GG（精算穿透回报）** = (({_num(result.aa_mm)} × {_num(result.payout_anchor_pct)}% × (1 − {tax:.2f}%)) + {_num(result.canceling_buyback_mm)}) ÷ {_num(snapshot.market_cap_mm)} × 100 = **{_num(result.penetration_return_pct)}%**。",
        f"6. **II（策略门槛）** = {threshold_base}；Rf = {_num(snapshot.risk_free_rate_pct)}%，所以 II = **{_num(result.threshold_pct)}%**。",
        f"7. **KK（安全边际）** = GG − II = {_num(result.penetration_return_pct)}% − {_num(result.threshold_pct)}% = **{_num(result.safety_margin_pct)} pct**。",
        f"8. **目标买入价** = 当前价 × GG ÷ II = {_num(snapshot.current_price)} × {_num(result.penetration_return_pct)}% ÷ {_num(result.threshold_pct)}% = **{_num(result.target_buy_price)} {snapshot.currency}/股**。",
    ]
    if result.lambda_pairs:
        pair_text = "；".join(
            f"{item['from_year']}→{item['to_year']}：Δ结余 {_num(item['delta_surplus_mm'])} ÷ Δ收入 {_num(item['delta_revenue_mm'])} = {_num(item['value'], 4)}"
            for item in result.lambda_pairs
        )
        warning_text = f"；警告：{'；'.join(result.lambda_warnings)}" if result.lambda_warnings else ""
        lines.append(f"9. **经营杠杆 λ** = 最近三组 ΔSurplus ÷ ΔRevenue 的中位数：{pair_text}；λ = **{_num(result.operating_leverage_lambda, 4)}**；可靠性：**{result.lambda_reliability}**{warning_text}。")
    reserve = result.cash_reserve_breakdown
    lines.append(
        f"10. **FF（可自由支配现金）** = 现金 {_num(reserve['cash_mm'])} + 短期投资 {_num(reserve['short_investments_mm'])}"
        f" − 受限 {_num(reserve['restricted_cash_mm'])} − 专项 {_num(reserve['dedicated_cash_mm'])} − 上游障碍 {_num(reserve['upstream_barrier_mm'])}"
        f" = **{_num(reserve['free_cash_mm'])} 百万{snapshot.currency}**。"
    )
    lines.append("")
    return lines


def render_qualitative_report(run: dict, research: ResearchSynthesis) -> str:
    lines = [
        f"# {run['stock_code']} — 商业模式与护城河定性分析",
        "", "*龟龟投资 Agent｜模型研究建议，待人工确认*", "",
        "## 执行摘要", "", research.executive_summary, "",
    ]
    for dimension in research.dimensions:
        status = "" if dimension.status == "confirmed" else f" ｜ **状态：{_status(dimension.status)}**"
        lines.extend([f"## {dimension.key}. {dimension.title}", "", f"**评级：{dimension.rating}**{status}", "", dimension.summary, ""])
        if dimension.findings:
            lines.extend(["### 关键发现", ""] + [_item_line(item) for item in dimension.findings] + [""])
        if dimension.risks:
            lines.extend(["### 风险与反证", ""] + [_item_line(item) for item in dimension.risks] + [""])
        if dimension.monitoring:
            lines.extend(["### 监控指标", ""] + [f"- {item}" for item in dimension.monitoring] + [""])
    lines.extend(["## 综合论点", "", research.thesis, "", "## 待验证事项", ""])
    lines.extend([f"- {item}" for item in research.unresolved_items] or ["- 无"])
    lines.extend(["", "## 模型研究建议", "", f"- 建议：**{research.recommendation.action}**（{_status(research.recommendation.status)}，置信度 {research.recommendation.confidence}）", f"- {research.recommendation.conclusion}", "", "研究结论，非自动交易指令；正式发布前须人工确认。", ""])
    return "\n".join(lines)


def render_incomplete_turtle_report(run: dict, research: ResearchSynthesis, sources: list[dict]) -> str:
    """Keep the historical report contract when deterministic market data is unavailable."""
    lines = [
        f"# [待补充数据草稿] {run['stock_code']} — 龟龟投资策略分析报告", "",
        "## 0. 执行摘要", "", "⚠️ 未能建立完整的 Tushare/Python 数值快照；以下为模型研究建议，不能视为策略计算结论。", "",
        "## 1. 公司画像", "", f"- 市场：{run['market']}；来源数量：{len(sources)}。", "",
        "## 2. 五年财务全景", "", "⚠️ 数据不足，待重新采集 Tushare 快照。", "",
        "## 3. 四因子分析", "", "⚠️ Owner Earnings、R、GG、II、估值及仓位需由 Python 在完整数据到位后计算。", "",
        "## 4. 定性维度（D1–D6）", "",
    ]
    for dimension in research.dimensions:
        lines.extend([f"### {dimension.key}. {dimension.title}", "", f"**{dimension.rating}**（{_status(dimension.status)}）", "", dimension.summary, ""])
    lines.extend([
        "## 5. 估值结论与情景分析", "", "⚠️ 数据不足，暂不生成数值估值。", "",
        "## 6. 风险登记册", "",
    ])
    risks = [item for dimension in research.dimensions for item in dimension.risks] + research.counter_thesis
    lines.extend([_item_line(item) for item in risks] or ["- ⚠️ 待补充风险证据。"])
    rec = research.recommendation
    lines.extend(["", "## 7. 投资建议", "", f"- **模型研究建议（待人工确认）：{rec.action}**。", f"- {rec.conclusion}"])
    if rec.next_steps:
        lines.extend(["", "下一步："] + [f"- {item}" for item in rec.next_steps])
    lines.extend(["", "## 附录 A：数据校验与来源", ""] + [f"- ⚠️ {item}" for item in research.unresolved_items] + ["", "研究结论，非自动交易指令。", ""])
    return "\n".join(lines)


def render_complete_turtle_report(run: dict, snapshot: TurtleSnapshot, result: TurtleResult, research: ResearchSynthesis,
                                  sources: list[dict], *, draft: bool, reviews: list[dict]) -> str:
    """Compile the historical 0--7 Turtle report with no model-generated numbers."""
    latest = result.annual_rows[0]
    rec = research.recommendation
    d2_status = "" if research.by_key()["D2"].status == "confirmed" else f"（{_status(research.by_key()['D2'].status)}）"
    d4_status = "" if research.by_key()["D4"].status == "confirmed" else f"（{_status(research.by_key()['D4'].status)}）"
    review_status = "待人工确认" if draft else "已锁定"
    lines = [
        f"# {'[待人工确认草稿] ' if draft else ''}{snapshot.company_name}（{run['stock_code']}）— 龟龟投资策略分析报告",
        "", f"*框架版本：龟龟策略 {result.rule_version}｜人工状态：{review_status}*", "",
        "## 0. 执行摘要", "", "| 项目 | 结论 |", "| --- | --- |",
        f"| 公司分类 | {result.company_type} |",
        f"| 当前股价 | {_num(snapshot.current_price)} {snapshot.currency} |",
        f"| 加权内在价值 | {_num(result.intrinsic_value)} {snapshot.currency}/股 |",
        f"| 龟龟策略信号 | **{result.position_advice}** |",
        f"| 模型研究建议 | **{rec.action}**（{_status(rec.status)}，{rec.confidence}） |",
        f"| 人工最终决定 | **{review_status}** |", "",
        "### 模型执行摘要（待人工确认）", "", research.executive_summary, "",
        f"> **模型结论**：{rec.conclusion}", "",
        "## 1. 公司画像", "", "| 项目 | 内容 |", "| --- | --- |",
        f"| 公司 | {snapshot.company_name} |", f"| 行业 | {snapshot.industry or '待补充'} |",
        f"| 市场 / 币种 | {run['market']} / {snapshot.currency} |", f"| 市值 | {_num(snapshot.market_cap_mm)} 百万{snapshot.currency} |",
        f"| 最新财年 | {latest['year']} |", "",
        "## 2. 五年财务全景（单位：百万元）", "", "| 年度 | 营业收入 | 归母净利润 | OCF | Capex | FCF |", "| ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for row in result.annual_rows:
        lines.append(f"| {row['year']} | {_num(row['revenue_mm'])} | {_num(row['net_profit_mm'])} | {_num(row['ocf_mm'])} | {_num(row['capex_mm'])} | {_num(row['fcf_mm'])} |")
    lines.extend([
        "", f"- 营收 5 年 CAGR：{_num(result.revenue_cagr_pct)}%；归母净利润 5 年 CAGR：{_num(result.profit_cagr_pct)}%；平均 ROE：{_num(result.roe_avg_pct)}%。", "",
        "## 3. 四因子分析", "", "### 因子 1 — 业务质量", "",
        f"- 护城河评级：{research.by_key()['D2'].rating}{d2_status}。",
        f"- 管理层与治理：{research.by_key()['D4'].rating}{d4_status}。", "",
        "### 因子 2 — 盈利能力穿透", "", "| 变量 | 值 |", "| --- | ---: |",
        f"| Owner Earnings | {_num(result.owner_earnings_mm)} 百万{snapshot.currency} |",
        f"| M（支付率锚定） | {_num(result.payout_anchor_pct)}% |",
        f"| Q（股息税率） | {_num(result.dividend_tax_pct)}% |",
        f"| O（注销型回购） | {_num(result.canceling_buyback_mm)} 百万{snapshot.currency} |",
        f"| 粗算穿透回报率 R | {_num(result.gross_return_pct)}% |",
        f"| 门槛 II | {_num(result.threshold_pct)}% |", "",
        "### 因子 3 — 现金结余质量", "",
        f"- AA（{result.aa_basis}）：{_num(result.aa_mm)} 百万{snapshot.currency}。",
        f"- 精算穿透回报率 GG：{_num(result.penetration_return_pct)}%；外推可信度：{result.credibility}。", "",
    ])
    lines.extend(_calculation_trace(snapshot, result, run["market"], run.get("holding_channel")))
    lines.extend([
        "### 原版 Step 8–10 明细", "",
        "| AA 口径 | 结果（百万） |", "| --- | ---: |",
        f"| AA_2y | {_num(result.aa_variants['aa_2y'])} |",
        f"| AA_all | {_num(result.aa_variants['aa_all'])} |",
        f"| AA_excl | {_num(result.aa_variants['aa_excl'])} |", "",
        "| 现金储备口径 | 结果（百万） |", "| --- | ---: |",
        f"| 受限现金 | {_num(result.cash_reserve_breakdown['restricted_cash_mm'])} |",
        f"| 专项用途资金 | {_num(result.cash_reserve_breakdown['dedicated_cash_mm'])} |",
        f"| 现金上游障碍 | {_num(result.cash_reserve_breakdown['upstream_barrier_mm'])} |",
        f"| FF 可自由支配现金 | {_num(result.cash_reserve_breakdown['free_cash_mm'])} |", "",
    ])
    if result.sensitivity_rows:
        lines.extend(["#### 收入敏感性（λ）", "", "| 收入情景 | 预估结余 | GG | 相对 II |", "| --- | ---: | ---: | ---: |"])
        for row in result.sensitivity_rows:
            lines.append(f"| {row['revenue_multiplier']:.1f}× | {_num(row['surplus_mm'])} | {_num(row['penetration_return_pct'])}% | {_num(row['vs_threshold_pct'])} pct |")
        lines.append("")
    lines.extend([
        "### 因子 4 — 估值与安全边际", "", "| 方法 | 每股价值/基准价 |", "| --- | ---: |",
    ])
    for row in result.valuation_rows:
        lines.append(f"| {row['method']} | {_num(row['price'])} {snapshot.currency} |")
    lines.extend([
        f"| 综合基准价 | {_num(result.floor_price)} {snapshot.currency} |", "",
        f"- WACC：{_num(result.wacc_pct)}%；安全边际 KK：{_num(result.safety_margin_pct)} pct；价值陷阱风险：{result.value_trap_risk}。", "",
        "## 4. 定性维度（D1–D6）", "",
        "| 维度 | 评级 | 关键判断 | 状态 |", "| --- | --- | --- | --- |",
    ])
    for dimension in research.dimensions:
        status = "" if dimension.status == "confirmed" else _status(dimension.status)
        lines.append(f"| {dimension.key} {dimension.title} | {dimension.rating} | {dimension.summary.replace('|', '／')} | {status} |")
    # The model's original-report-style reasoning is part of the final report,
    # not a separate hidden artifact.  The compiler merely fixes placement and
    # provenance; it never replaces it with template prose or numbers.
    for dimension in research.dimensions:
        status = "" if dimension.status == "confirmed" else f"（{_status(dimension.status)}）"
        heading = "### 企业护城河判断" if dimension.key == "D2" else f"### {dimension.key}. {dimension.title}{status}"
        lines.extend(["", heading, "", dimension.summary, ""])
        if dimension.findings:
            lines.extend(["#### 模型关键判断", ""] + [_item_line(item) for item in dimension.findings] + [""])
        if dimension.risks:
            lines.extend(["#### 模型反证与风险", ""] + [_item_line(item) for item in dimension.risks] + [""])
        if dimension.monitoring:
            lines.extend(["#### 跟踪条件", ""] + [f"- {item}" for item in dimension.monitoring] + [""])
    lines.extend([
        "## 5. 估值结论与情景分析", "", "| 场景 | 内在价值 | 相对当前价 |", "| --- | ---: | ---: |",
        f"| 保守（综合基准价） | {_num(result.floor_price)} {snapshot.currency} | {_num(result.floor_premium_pct)}% 溢价 |",
        f"| 基准（加权内在价值） | {_num(result.intrinsic_value)} {snapshot.currency} | {_num(((result.intrinsic_value / snapshot.current_price - 1) * 100) if result.intrinsic_value else None)}% |",
        f"| 目标买入价（GG / II） | {_num(result.target_buy_price)} {snapshot.currency} | 策略计算 |", "",
        "### 模型估值与投资论点解读（待人工确认）", "", research.thesis, "",
        "## 6. 风险登记册", "",
    ])
    risks = [item for dim in research.dimensions for item in dim.risks] + research.counter_thesis
    lines.extend([_item_line(item) for item in risks] or ["- ⚠️ 尚未完成模型风险登记。"])
    if research.catalysts:
        lines.extend(["", "### 模型识别的催化剂", ""] + [_item_line(item) for item in research.catalysts])
    lines.extend(["", "## 7. 投资建议", "", f"### 龟龟策略信号\n\n- **{result.position_advice}**。", "", "### 模型研究建议（待人工确认）", "", f"- **{rec.action}**：{rec.conclusion}"])
    if rec.rationale:
        lines.extend(["", "依据："] + [_item_line(item) for item in rec.rationale])
    if rec.divergence_from_turtle:
        lines.extend(["", f"- 与龟龟信号的分歧：{rec.divergence_from_turtle}"])
    if rec.next_steps:
        lines.extend(["", "下一步："] + [f"- {item}" for item in rec.next_steps])
    if rec.observation_conditions:
        lines.extend(["", "观察条件："] + [f"- {item}" for item in rec.observation_conditions])
    lines.extend(["", "## 附录 A：数据校验与来源", "", f"- 来源数量：{len(sources)}；支持计算事实：{len(snapshot.supporting_fact_ids)}。"])
    lines.extend(["", "### 来源分级与使用限制", "", "| 来源 | 等级 | 可驱动计算 | 使用注意事项 |", "| --- | --- | --- | --- |"])
    for source in sources:
        tier = source.get("authority_tier", "primary")
        eligible = "可以" if source.get("calculation_eligible", 1) else "不可以（仅线索/定性佐证）"
        caution = source.get("caution_note") or "核对数据时点、单位与披露口径。"
        lines.append(f"| {source.get('title') or '未命名来源'} | {tier} | {eligible} | {caution.replace('|', '／')} |")
    for note in dict.fromkeys(result.warnings + snapshot.data_quality_notes + research.unresolved_items):
        lines.append(f"- ⚠️ {note}")
    lines.extend(["", "## 附录 B：人工审核", "", f"- 审核记录：{len(reviews)} 条。", "- 本报告为研究结论，非自动交易指令；模型建议不替代人工最终决定。", ""])
    return "\n".join(lines)


def synthesis_context(research: ResearchSynthesis) -> str:
    """Compact stable representation used when a report is regenerated."""
    return json.dumps(research.model_dump(mode="json"), ensure_ascii=False)
