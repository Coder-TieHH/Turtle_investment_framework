"""Versioned, deterministic implementation of the Turtle investment rules.

This module deliberately contains no model calls.  Given the same verified
snapshot, it produces the same financial metrics, signal and report values.
"""

from __future__ import annotations

import math
import statistics
from dataclasses import asdict, dataclass
from typing import List, Literal, Optional

from pydantic import BaseModel, Field, field_validator, model_validator


TURTLE_RULE_VERSION = "2.0.0"


class TurtleAnnual(BaseModel):
    year: int = Field(ge=1990, le=2100)
    revenue_mm: float
    net_profit_mm: float
    operating_cash_flow_mm: float
    capex_mm: float = Field(ge=0)
    depreciation_amortization_mm: float = Field(default=0, ge=0)
    total_equity_mm: Optional[float] = Field(default=None, ge=0)
    gross_margin_pct: Optional[float] = Field(default=None, ge=0, le=100)
    dividend_cash_mm: Optional[float] = Field(default=None, ge=0)
    canceling_buyback_mm: float = Field(default=0, ge=0)
    real_cash_revenue_mm: Optional[float] = Field(default=None, ge=0)
    operating_cash_expense_mm: Optional[float] = Field(default=None, ge=0)
    investment_outflow_mm: float = Field(default=0, ge=0)
    nonrecurring_cash_inflow_mm: float = Field(default=0, ge=0)


class MoatAssessment(BaseModel):
    """Evidence-linked Greenwald-style moat assessment used in report D2."""

    rating: Literal["优质", "中性", "负面"]
    industry_structure: str = Field(min_length=3, max_length=500)
    nontechnical_claim_ids: list[str] = Field(default_factory=list)
    technical_claim_ids: list[str] = Field(default_factory=list)
    competitor_claim_ids: list[str] = Field(min_length=1)
    durability_claim_ids: list[str] = Field(min_length=1)
    disconfirming_claim_ids: list[str] = Field(min_length=1)

    @model_validator(mode="after")
    def require_moat_mechanism(self) -> "MoatAssessment":
        if not self.nontechnical_claim_ids and not self.technical_claim_ids:
            raise ValueError("护城河评估至少需要一条技术或非技术机制声明")
        return self


class TurtleQualitative(BaseModel):
    moat_rating: Optional[Literal["优质", "中性", "负面"]] = None
    cyclicality: Optional[Literal["强周期", "弱周期", "非周期"]] = None
    cycle_position: Optional[Literal["底部", "中段", "顶部"]] = None
    management_rating: Optional[Literal["优秀", "合格", "损害价值", "观察期"]] = None
    business_change: Optional[Literal["无重大变化", "有调整", "转型中"]] = None
    payout_willingness: Optional[Literal["强", "中", "弱"]] = None


class TurtleSnapshot(BaseModel):
    """Canonical inputs for the legacy Turtle v2 report.

    Amounts are always in millions of ``currency``.  Facts referenced by
    ``supporting_fact_ids`` are checked by the service before persistence.
    """

    schema_version: Literal["1.0"] = "1.0"
    company_name: str = Field(min_length=1, max_length=200)
    industry: Optional[str] = Field(default=None, max_length=200)
    currency: Literal["CNY", "HKD", "USD"]
    market_cap_mm: float = Field(gt=0)
    current_price: float = Field(gt=0)
    total_shares_mm: float = Field(gt=0)
    risk_free_rate_pct: float = Field(ge=0, le=30)
    cash_mm: float = Field(default=0, ge=0)
    short_investments_mm: float = Field(default=0, ge=0)
    restricted_cash_mm: float = Field(default=0, ge=0)
    interest_bearing_debt_mm: float = Field(default=0, ge=0)
    current_assets_mm: Optional[float] = Field(default=None, ge=0)
    total_liabilities_mm: Optional[float] = Field(default=None, ge=0)
    historical_low_price: Optional[float] = Field(default=None, gt=0)
    price_percentile_pct: Optional[float] = Field(default=None, ge=0, le=100)
    historical_pe_median: Optional[float] = Field(default=None, gt=0)
    beta: Optional[float] = Field(default=None, gt=0, le=5)
    debt_cost_pct: Optional[float] = Field(default=None, ge=0, le=30)
    effective_tax_rate_pct: Optional[float] = Field(default=None, ge=0, le=100)
    terminal_growth_pct: Optional[float] = Field(default=None, ge=0, le=10)
    dividend_growth_pct: Optional[float] = Field(default=None, ge=-20, le=30)
    latest_dividend_per_share: Optional[float] = Field(default=None, ge=0)
    normalized_eps: Optional[float] = Field(default=None, gt=0)
    floor_dividend_per_share: Optional[float] = Field(default=None, ge=0)
    maintenance_capex_coefficient: float = Field(default=1.0, ge=0.5, le=2.0)
    annuals: list[TurtleAnnual] = Field(min_length=3, max_length=6)
    qualitative: TurtleQualitative = Field(default_factory=TurtleQualitative)
    moat: Optional[MoatAssessment] = None
    supporting_fact_ids: list[str] = Field(min_length=1, max_length=2000)
    data_quality_notes: list[str] = Field(default_factory=list, max_length=100)

    @field_validator("supporting_fact_ids")
    @classmethod
    def unique_fact_ids(cls, values: list[str]) -> list[str]:
        return list(dict.fromkeys(values))

    @model_validator(mode="after")
    def validate_years(self) -> "TurtleSnapshot":
        years = [entry.year for entry in self.annuals]
        if len(set(years)) != len(years):
            raise ValueError("年度数据不得重复")
        return self


@dataclass(frozen=True)
class TurtleResult:
    rule_version: str
    company_type: str
    revenue_cagr_pct: float | None
    profit_cagr_pct: float | None
    roe_avg_pct: float | None
    payout_anchor_pct: float | None
    canceling_buyback_mm: float
    dividend_tax_pct: float
    threshold_pct: float
    owner_earnings_mm: float
    aa_mm: float
    aa_basis: str
    gross_return_pct: float | None
    penetration_return_pct: float | None
    safety_margin_pct: float | None
    free_cash_mm: float
    net_cash_mm: float
    fcf_yield_pct: float | None
    credibility: str
    value_trap_risk: str
    position_advice: str
    target_buy_price: float | None
    floor_price: float | None
    floor_premium_pct: float | None
    wacc_pct: float
    dcf_value: float | None
    ddm_value: float | None
    pe_band_value: float | None
    intrinsic_value: float | None
    operating_leverage_lambda: float | None
    lambda_reliability: str
    lambda_warnings: list[str]
    lambda_pairs: list[dict]
    annual_rows: list[dict]
    valuation_rows: list[dict]
    warnings: list[str]

    def to_dict(self) -> dict:
        return asdict(self)


def _mean(values: list[float]) -> float | None:
    return statistics.mean(values) if values else None


def _cagr(values: list[float]) -> float | None:
    clean = [value for value in values if value > 0]
    if len(clean) < 2:
        return None
    return ((clean[0] / clean[-1]) ** (1 / (len(clean) - 1)) - 1) * 100


def _tax_rate(market: str, channel: str | None) -> float:
    channel = (channel or "").lower()
    if market == "CN":
        return 0.0
    if market == "HK":
        return 20.0 if "港股通" in channel else 28.0
    return 10.0 if "w-8ben" in channel or "w8" in channel else 30.0


def _threshold(market: str, rf: float) -> float:
    if market == "CN":
        return max(3.5, rf + 2.0)
    return max(5.0, rf + 3.0)


def _company_type(roe: float | None, payout: float | None, revenue_cagr: float | None, profit_cagr: float | None) -> str:
    blue = int((roe or 0) > 15) + int((payout or 0) > 30) + int(revenue_cagr is not None and revenue_cagr < 20)
    growth = int(revenue_cagr is not None and revenue_cagr > 20) + int(profit_cagr is not None and profit_cagr > 25)
    if blue >= 2 and growth == 0:
        return "蓝筹价值型"
    if growth >= 2 and blue <= 1:
        return "成长型"
    return "混合型"


def _valuation(market: str, snapshot: TurtleSnapshot, annuals: list[TurtleAnnual], company_type: str) -> tuple[float, float | None, float | None, float | None, float | None]:
    """Legacy v2 valuation family using only explicit snapshot assumptions."""
    erp, tax_default, terminal_default = {"CN": (6.0, 25.0, 3.0), "HK": (5.5, 16.5, 2.5), "US": (5.0, 21.0, 2.5)}[market]
    beta = snapshot.beta if snapshot.beta is not None else (0.8 if snapshot.market_cap_mm >= 1_000_000 else 1.0 if snapshot.market_cap_mm >= 100_000 else 1.2)
    ke = snapshot.risk_free_rate_pct + beta * erp
    debt_weight = snapshot.interest_bearing_debt_mm / (snapshot.market_cap_mm + snapshot.interest_bearing_debt_mm)
    debt_cost = snapshot.debt_cost_pct if snapshot.debt_cost_pct is not None else snapshot.risk_free_rate_pct + 2.0
    effective_tax = snapshot.effective_tax_rate_pct if snapshot.effective_tax_rate_pct is not None else tax_default
    wacc = ke * (1 - debt_weight) + debt_cost * (1 - effective_tax / 100) * debt_weight
    terminal_growth = snapshot.terminal_growth_pct if snapshot.terminal_growth_pct is not None else terminal_default
    fcf_series = [entry.operating_cash_flow_mm - entry.capex_mm for entry in annuals]
    fcf_base = _mean(fcf_series[:3])
    fcf_growth = _cagr(fcf_series)
    g_conservative = (fcf_growth if fcf_growth is not None and fcf_growth > 0 else 5.0) * .8
    projected: list[float] = []
    if fcf_base is not None and wacc > terminal_growth:
        growths = [g_conservative, g_conservative, (g_conservative + terminal_growth) / 2,
                   ((g_conservative + terminal_growth) / 2 + terminal_growth) / 2, terminal_growth]
        previous = fcf_base
        for growth in growths:
            previous *= 1 + growth / 100
            projected.append(previous)
        terminal_value = projected[-1] * (1 + terminal_growth / 100) / (wacc / 100 - terminal_growth / 100)
        enterprise_value = sum(value / (1 + wacc / 100) ** (index + 1) for index, value in enumerate(projected)) + terminal_value / (1 + wacc / 100) ** 5
        dcf = (enterprise_value + snapshot.cash_mm - snapshot.interest_bearing_debt_mm) / snapshot.total_shares_mm
    else:
        dcf = None
    dps = snapshot.latest_dividend_per_share if snapshot.latest_dividend_per_share is not None else _mean([(entry.dividend_cash_mm or 0) / snapshot.total_shares_mm for entry in annuals[:3] if entry.dividend_cash_mm is not None])
    dividend_growth = snapshot.dividend_growth_pct if snapshot.dividend_growth_pct is not None else min(max((_cagr([entry.dividend_cash_mm or 0 for entry in annuals]) or 0), 0), terminal_growth)
    if dps and ke > terminal_growth:
        dividend = dps
        phase_one = 0.0
        for year in range(1, 6):
            dividend *= 1 + dividend_growth / 100
            phase_one += dividend / (1 + ke / 100) ** year
        year_six_dividend = dividend * (1 + terminal_growth / 100)
        ddm = phase_one + (year_six_dividend / (ke / 100 - terminal_growth / 100)) / (1 + ke / 100) ** 5
    else:
        ddm = None
    normalized_eps = snapshot.normalized_eps if snapshot.normalized_eps is not None else _mean([entry.net_profit_mm / snapshot.total_shares_mm for entry in annuals[:3]])
    pe = (normalized_eps * snapshot.historical_pe_median if snapshot.historical_pe_median else None)
    candidates = {"蓝筹价值型": [(dcf, .4), (ddm, .3), (pe, .3)], "成长型": [(dcf, .7), (pe, .3)], "混合型": [(dcf, .5), (ddm, .2), (pe, .3)]}[company_type]
    available = [(value, weight) for value, weight in candidates if value is not None]
    intrinsic = sum(value * weight for value, weight in available) / sum(weight for _, weight in available) if available else None
    return wacc, dcf, ddm, pe, intrinsic


def calculate_turtle(snapshot: TurtleSnapshot, market: str, holding_channel: str | None) -> TurtleResult:
    annuals = sorted(snapshot.annuals, key=lambda entry: entry.year, reverse=True)
    warnings: list[str] = []
    revenue_cagr = _cagr([entry.revenue_mm for entry in annuals])
    profit_cagr = _cagr([entry.net_profit_mm for entry in annuals])
    roe_values = [entry.net_profit_mm / entry.total_equity_mm * 100 for entry in annuals if entry.total_equity_mm]
    roe_avg = _mean(roe_values)
    payout_values = [entry.dividend_cash_mm / entry.net_profit_mm * 100 for entry in annuals[:3] if entry.dividend_cash_mm is not None and entry.net_profit_mm > 0]
    payout = _mean(payout_values)
    if payout is None:
        warnings.append("缺少同币种股息现金流，无法计算支付率锚定值 M。")
    latest = annuals[0]
    owner_earnings = latest.net_profit_mm + latest.depreciation_amortization_mm * (1 - snapshot.maintenance_capex_coefficient)
    residuals: list[float] = []
    annual_rows: list[dict] = []
    recent_cash_breakdown_complete = all(entry.real_cash_revenue_mm is not None and entry.operating_cash_expense_mm is not None for entry in annuals[:2])
    for entry in annuals:
        fcf = entry.operating_cash_flow_mm - entry.capex_mm
        if entry.real_cash_revenue_mm is not None and entry.operating_cash_expense_mm is not None:
            residual = (entry.real_cash_revenue_mm - entry.operating_cash_expense_mm - entry.capex_mm
                        - entry.investment_outflow_mm - entry.nonrecurring_cash_inflow_mm)
            basis = "真实现金收入－经营支出－资本开支－投资支出－一次性流入"
        else:
            residual, basis = fcf, "经营现金流－资本开支（缺少现金收入拆分，降级）"
        residuals.append(residual)
        annual_rows.append({"year": entry.year, "revenue_mm": entry.revenue_mm, "net_profit_mm": entry.net_profit_mm,
                            "ocf_mm": entry.operating_cash_flow_mm, "capex_mm": entry.capex_mm, "fcf_mm": fcf,
                            "residual_mm": residual, "gross_margin_pct": entry.gross_margin_pct})
    if not recent_cash_breakdown_complete:
        warnings.append("AA 使用 FCF 降级计算；完整龟龟精算需补充真实现金收入与经营性现金支出。")
    aa = statistics.mean(residuals[:2])

    # Legacy §17.5: operating leverage is derived from the deterministic
    # cash-surplus series, not from a model judgement.  It deliberately uses
    # the base surplus (before optional V/X adjustments) to preserve the
    # original sensitivity-analysis convention.
    lambda_annuals = sorted(
        [entry for entry in annuals if entry.real_cash_revenue_mm is not None and entry.operating_cash_expense_mm is not None],
        key=lambda entry: entry.year,
    )
    lambda_pairs: list[dict] = []
    for index in range(1, len(lambda_annuals)):
        previous, current = lambda_annuals[index - 1], lambda_annuals[index]
        previous_surplus = previous.real_cash_revenue_mm - previous.operating_cash_expense_mm - previous.capex_mm
        current_surplus = current.real_cash_revenue_mm - current.operating_cash_expense_mm - current.capex_mm
        revenue_change = current.revenue_mm - previous.revenue_mm
        if revenue_change == 0:
            continue
        surplus_change = current_surplus - previous_surplus
        lambda_pairs.append({"from_year": previous.year, "to_year": current.year,
                             "delta_revenue_mm": revenue_change, "delta_surplus_mm": surplus_change,
                             "value": surplus_change / revenue_change})
    lambda_pairs = lambda_pairs[-3:]
    operating_leverage = statistics.median([entry["value"] for entry in lambda_pairs]) if lambda_pairs else None
    lambda_warnings: list[str] = []
    lambda_revenues = [entry.revenue_mm for entry in lambda_annuals]
    if len(lambda_revenues) >= 3 and min(lambda_revenues) > 0 and max(lambda_revenues) / min(lambda_revenues) - 1 < .10:
        lambda_warnings.append("历史收入波幅不足10%，λ外推可靠性低")
    if lambda_pairs and len({1 if entry["value"] >= 0 else -1 for entry in lambda_pairs}) > 1:
        lambda_warnings.append("ΔSurplus/ΔRevenue符号不一致，成本结构可能变化")
    if operating_leverage is not None and (operating_leverage > 3 or operating_leverage < 0):
        lambda_warnings.append(f"λ={operating_leverage:.2f}异常，建议人工核查")
    lambda_reliability = ("多项警告或异常" if len(lambda_warnings) >= 2 or (operating_leverage is not None and (operating_leverage > 3 or operating_leverage < 0))
                          else "有一项警告" if lambda_warnings else "正常")
    warnings.extend(lambda_warnings)
    buyback = statistics.mean([entry.canceling_buyback_mm for entry in annuals[:3]])
    tax, threshold = _tax_rate(market, holding_channel), _threshold(market, snapshot.risk_free_rate_pct)
    gross_return = ((latest.net_profit_mm * payout / 100 * (1 - tax / 100) + buyback) / snapshot.market_cap_mm * 100) if payout is not None else None
    penetration = ((aa * payout / 100 * (1 - tax / 100) + buyback) / snapshot.market_cap_mm * 100) if payout is not None else None
    margin = penetration - threshold if penetration is not None else None
    free_cash = max(0, snapshot.cash_mm + snapshot.short_investments_mm - snapshot.restricted_cash_mm)
    net_cash = free_cash - snapshot.interest_bearing_debt_mm
    fcf_yield = annual_rows[0]["fcf_mm"] / snapshot.market_cap_mm * 100
    revenue_changes = [abs((annuals[i].revenue_mm - annuals[i + 1].revenue_mm) / annuals[i + 1].revenue_mm) for i in range(len(annuals) - 1) if annuals[i + 1].revenue_mm]
    quality_points = int((statistics.pstdev([entry.revenue_mm for entry in annuals]) / _mean([entry.revenue_mm for entry in annuals])) < .1) if len(annuals) > 2 else 0
    quality_points += int(abs((gross_return or 0) - (penetration or 0)) < 1)
    quality_points += int(not revenue_changes or max(revenue_changes) < .25)
    credibility = "高" if quality_points >= 3 else ("中" if quality_points >= 1 else "低")
    trap_count = int(sum(1 for row in annual_rows[:2] if row["fcf_mm"] < 0) >= 2)
    trap_count += int(snapshot.qualitative.management_rating in {"损害价值", "观察期"})
    trap_count += int(snapshot.qualitative.business_change == "转型中")
    trap_count += int(snapshot.qualitative.payout_willingness == "弱")
    trap = "高" if trap_count >= 3 else ("中" if trap_count >= 1 else "低")
    adjusted_margin = margin
    if snapshot.qualitative.cyclicality == "强周期":
        adjusted_margin = None if margin is None else margin + (1 if snapshot.qualitative.cycle_position == "底部" else -2 if snapshot.qualitative.cycle_position == "顶部" else 0)
    if adjusted_margin is None:
        position = "数据不足：禁止给出仓位"
    elif trap == "高" and penetration is not None and penetration < threshold * 1.5:
        position = "排除"
    elif credibility == "低" or adjusted_margin < 0:
        position = "不建仓"
    elif adjusted_margin < .5:
        position = "观察或等待"
    elif adjusted_margin < 1.5:
        position = "观察（30%）" if credibility == "中" else "50% 标准仓位"
    elif credibility == "高" and trap == "低":
        position = "标准仓位"
    else:
        position = "70% 标准仓位"
    target = snapshot.current_price * penetration / threshold if penetration is not None else None
    company_type = _company_type(roe_avg, payout, revenue_cagr, profit_cagr)
    wacc, dcf, ddm, pe_band, intrinsic = _valuation(market, snapshot, annuals, company_type)
    floors: list[tuple[str, float]] = []
    floors.append(("净流动资产/股", net_cash / snapshot.total_shares_mm))
    if latest.total_equity_mm is not None:
        floors.append(("每股净资产", latest.total_equity_mm / snapshot.total_shares_mm))
    if snapshot.historical_low_price is not None:
        floors.append(("历史最低价", snapshot.historical_low_price))
    dividend_floor = snapshot.floor_dividend_per_share
    if dividend_floor is None and payout_values:
        dividend_floor = statistics.mean([entry.dividend_cash_mm or 0 for entry in annuals[:3]]) / snapshot.total_shares_mm
    if dividend_floor:
        floors.append(("股息隐含价", dividend_floor / (max(snapshot.risk_free_rate_pct, 3) / 100)))
    positive_fcf = [row["fcf_mm"] for row in annual_rows if row["fcf_mm"] > 0]
    if positive_fcf and all(row["fcf_mm"] >= 0 for row in annual_rows):
        floors.append(("悲观 FCF 资本化", min(positive_fcf) / (threshold / 100) / snapshot.total_shares_mm))
    floor = _mean([value for _, value in floors])
    premium = (snapshot.current_price / floor - 1) * 100 if floor and floor > 0 else None
    valuation_rows = [{"method": method, "price": value} for method, value in floors]
    valuation_rows.extend({"method": method, "price": value} for method, value in [("DCF", dcf), ("DDM", ddm), ("PE Band", pe_band)] if value is not None)
    aa_basis = "真实现金收入－经营支出－资本开支－投资支出－一次性流入" if recent_cash_breakdown_complete else "经营现金流－资本开支（缺少现金收入拆分，降级）"
    return TurtleResult(TURTLE_RULE_VERSION, company_type, revenue_cagr, profit_cagr,
                        roe_avg, payout, buyback, tax, threshold, owner_earnings, aa, aa_basis, gross_return, penetration, adjusted_margin,
                        free_cash, net_cash, fcf_yield, credibility, trap, position, target, floor, premium, wacc, dcf, ddm, pe_band,
                        intrinsic, operating_leverage, lambda_reliability, lambda_warnings, lambda_pairs,
                        annual_rows, valuation_rows, warnings)


def _number(value: float | None, decimals: int = 2) -> str:
    return "数据不足" if value is None else f"{value:,.{decimals}f}"


def _approved_claims(claims: list[dict], reviews: list[dict]) -> list[dict]:
    decisions = {(item["target_type"], item["target_id"]): item["decision"] for item in reviews}
    return [claim for claim in claims if claim["verification_status"] == "verified" and decisions.get(("claim", claim["id"])) in {"approve", "waive"}]


def _claims_for_ids(claims: list[dict], ids: list[str]) -> list[dict]:
    by_id = {claim["id"]: claim for claim in claims}
    return [by_id[claim_id] for claim_id in ids if claim_id in by_id]


def render_turtle_report(run: dict, snapshot: TurtleSnapshot, result: TurtleResult, claims: list[dict], reviews: list[dict], *, draft: bool = False) -> str:
    """Compile the fixed Turtle v2 report; no prose is generated by a model here."""
    approved = _approved_claims(claims, reviews)
    qualitative_claims = approved if not draft else [claim for claim in claims if claim["verification_status"] == "verified"]
    warnings = result.warnings or ["无"]
    lines = [
        f"# {'[待人工确认草稿] ' if draft else ''}{snapshot.company_name}（{run['stock_code']}）— 龟龟投资策略分析报告",
        "",
        f"*规则版本：龟龟策略 v{result.rule_version} ｜ 数据币种：{snapshot.currency} ｜ 数据快照版本：由系统审计库锁定*",
        "", "> 研究结论，非自动交易指令。数值由 Python 确定性计算；定性判断须经证据复核与人工确认。", "",
        "## 0. 执行摘要", "", "| 项目 | 结果 |", "| --- | --- |",
        f"| 公司分类 | {result.company_type} |",
        f"| Owner Earnings | {_number(result.owner_earnings_mm)} 百万元 |",
        f"| 加权内在价值 | {_number(result.intrinsic_value)} {snapshot.currency} / 股 |",
        f"| 精算穿透回报率 GG | {_number(result.penetration_return_pct)}% |",
        f"| 门槛 II | {_number(result.threshold_pct)}% |",
        f"| 安全边际 KK | {_number(result.safety_margin_pct)} pct |",
        f"| 价值陷阱风险 | {result.value_trap_risk} |",
        f"| 外推可信度 | {result.credibility} |",
        f"| 仓位建议 | **{'待人工确认：' if draft else ''}{result.position_advice}** |", "",
        "## 1. 公司画像", "", "| 项目 | 内容 |", "| --- | --- |",
        f"| 公司 | {snapshot.company_name} |", f"| 行业 | {snapshot.industry or '待补充'} |",
        f"| 当前价格 | {_number(snapshot.current_price)} {snapshot.currency} |",
        f"| 当前市值 | {_number(snapshot.market_cap_mm)} 百万元 |",
        f"| 可自由支配现金 | {_number(result.free_cash_mm)} 百万元 |",
        f"| 净现金 | {_number(result.net_cash_mm)} 百万元 |", "",
        "## 2. 五年财务全景（单位：百万元）", "", "| 年份 | 营业收入 | 归母净利润 | 经营现金流 | 资本开支 | 自由现金流 | 现金结余 |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for row in result.annual_rows:
        lines.append(f"| {row['year']} | {_number(row['revenue_mm'])} | {_number(row['net_profit_mm'])} | {_number(row['ocf_mm'])} | {_number(row['capex_mm'])} | {_number(row['fcf_mm'])} | {_number(row['residual_mm'])} |")
    lines.extend([
        "", f"- 营收 CAGR：{_number(result.revenue_cagr_pct)}%", f"- 净利润 CAGR：{_number(result.profit_cagr_pct)}%",
        f"- 平均 ROE：{_number(result.roe_avg_pct)}%", f"- FCF 收益率：{_number(result.fcf_yield_pct)}%", "",
        "## 3. 四因子分析", "", "### 因子 1 — 业务质量", "",
        f"- ROE 持续性（平均）：{_number(result.roe_avg_pct)}%",
        f"- 最新年度毛利率：{_number(result.annual_rows[0]['gross_margin_pct'])}%",
        f"- 已审核护城河评级：{(snapshot.moat.rating if snapshot.moat else snapshot.qualitative.moat_rating) or '待人工确认'}", "",
        "### 因子 1 / D2 — 企业护城河（证据化 Greenwald 框架）", "",
    ])
    if snapshot.moat:
        lines.extend([f"- 行业结构：{snapshot.moat.industry_structure}", "- 非技术护城河："])
        for claim in _claims_for_ids(approved, snapshot.moat.nontechnical_claim_ids):
            lines.append(f"  - {claim['text']}（证据：{', '.join(__import__('json').loads(claim['evidence_ids_json']))}）")
        lines.append("- 技术护城河：")
        for claim in _claims_for_ids(approved, snapshot.moat.technical_claim_ids):
            lines.append(f"  - {claim['text']}（证据：{', '.join(__import__('json').loads(claim['evidence_ids_json']))}）")
        lines.append("- 竞争对手与相对优势：")
        for claim in _claims_for_ids(approved, snapshot.moat.competitor_claim_ids):
            lines.append(f"  - {claim['text']}（证据：{', '.join(__import__('json').loads(claim['evidence_ids_json']))}）")
        lines.append("- 可持续性与反证条件：")
        for claim in _claims_for_ids(approved, snapshot.moat.durability_claim_ids + snapshot.moat.disconfirming_claim_ids):
            lines.append(f"  - {claim['text']}（证据：{', '.join(__import__('json').loads(claim['evidence_ids_json']))}）")
    else:
        lines.append("- 未完成。系统禁止将此状态发布为完整正式报告。")
    lines.extend([
        "",
        "### 因子 2 — 盈利能力穿透", "",
        "| 变量 | 值 | 公式/口径 |", "| --- | ---: | --- |",
        f"| M（支付率锚定） | {_number(result.payout_anchor_pct)}% | 最近三年同币种股息现金 / 归母净利润均值 |",
        f"| Q（股息税率） | {_number(result.dividend_tax_pct)}% | 市场与持股渠道规则 |",
        f"| O（注销型回购） | {_number(result.canceling_buyback_mm)} 百万元 | 当前快照近三年均值 |",
        f"| R（粗算穿透回报） | {_number(result.gross_return_pct)}% | (净利润 × M × (1-Q) + O) / 市值 |",
        f"| II（门槛） | {_number(result.threshold_pct)}% | 市场无风险利率规则 |", "",
        "### 因子 3 — 现金结余质量", "",
        f"- AA（真实可支配现金结余基准）：{_number(result.aa_mm)} 百万元。", f"- AA 口径：{result.aa_basis}。",
        f"- GG（精算穿透回报率）：{_number(result.penetration_return_pct)}%。", "",
        "### 因子 4 — 估值与基准价", "", "| 方法 | 每股价值/基准价 |", "| --- | ---: |",
    ])
    for row in result.valuation_rows:
        lines.append(f"| {row['method']} | {_number(row['price'])} {snapshot.currency} |")
    lines.extend([
        f"| 综合基准价 | {_number(result.floor_price)} {snapshot.currency} |",
        f"| 当前溢价 | {_number(result.floor_premium_pct)}% |", "",
        f"- WACC：{_number(result.wacc_pct)}%；DCF：{_number(result.dcf_value)}；DDM：{_number(result.ddm_value)}；PE Band：{_number(result.pe_band_value)} {snapshot.currency} / 股。",
        f"- 可用估值方法按龟龟公司分类权重重新归一后，加权内在价值为 {_number(result.intrinsic_value)} {snapshot.currency} / 股。", "",
        "## 4. 定性维度（仅已审核证据结论）", "",
    ])
    if qualitative_claims:
        for claim in qualitative_claims:
            lines.append(f"- {claim['text']}（证据：{', '.join(__import__('json').loads(claim['evidence_ids_json']))}）")
    else:
        lines.append("- 无。缺少经人工确认的定性结论时，不得补写。")
    lines.extend([
        "", "## 5. 估值结论与仓位", "",
        f"- 目标买入价：{_number(result.target_buy_price)} {snapshot.currency}（当前价格按 GG / II 调整）。",
        f"- 安全边际 KK：{_number(result.safety_margin_pct)} pct。",
        f"- 价值陷阱风险：{result.value_trap_risk}；外推可信度：{result.credibility}。",
        f"- **龟龟策略仓位矩阵输出：{result.position_advice}。**", "",
        "## 6. 数据质量与待验证事项", "",
    ])
    lines.extend(f"- ⚠ {warning}" for warning in warnings + snapshot.data_quality_notes)
    if draft:
        lines.append("- ⚠ 本报告为待人工确认草稿；存疑数据和未通过复核的结论不作为正式策略依据。")
    lines.extend(["", "## 7. 审计附录", "", f"- 支撑事实数量：{len(snapshot.supporting_fact_ids)}", f"- 已审核定性声明数量：{len(approved)}", f"- 规则版本：{result.rule_version}", ""])
    return "\n".join(lines)
