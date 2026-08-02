"""Build a Turtle calculation snapshot from verified Tushare atomic facts."""

from __future__ import annotations

import re
from typing import Iterable


def _number(value: str) -> float:
    match = re.search(r"-?[\d,]+(?:\.\d+)?", value)
    if not match:
        raise ValueError(f"Cannot parse numeric value: {value}")
    return float(match.group(0).replace(",", ""))


def build_snapshot_data(facts: Iterable[dict]) -> dict:
    verified = [fact for fact in facts if fact.get("validation_status") == "verified"]

    def value(metric: str, period: str) -> float:
        suffix = f" | {metric} | {period}"
        match = next((fact for fact in verified if fact["name"].endswith(suffix)), None)
        if not match:
            raise ValueError(f"Tushare snapshot missing: {metric} / {period}")
        return _number(match["value"])

    def maybe(metric: str, period: str, default=None):
        try:
            return value(metric, period)
        except ValueError:
            return default

    def maybe_any(metrics: list[str], period: str, default=None):
        for metric in metrics:
            candidate = maybe(metric, period)
            if candidate is not None:
                return candidate
        return default

    def latest_metric(metric: str) -> float | None:
        """Read a dated metric such as §14's treasury yield from the snapshot."""
        matches = [fact for fact in verified if f" | {metric} | " in fact["name"]]
        if not matches:
            return None
        # Tushare dates are YYYYMMDD; lexical order is chronological.
        matches.sort(key=lambda fact: fact["name"].rsplit(" | ", 1)[-1], reverse=True)
        try:
            return _number(matches[0]["value"])
        except ValueError:
            return None

    years = ["2025", "2024", "2023", "2022", "2021"]
    annuals = []
    for year in years:
        annuals.append({
            "year": int(year), "revenue_mm": value("营业收入", year), "net_profit_mm": value("归母净利润", year),
            "operating_cash_flow_mm": value("经营活动现金流 (OCF)", year), "capex_mm": value("资本支出(购建固定资产等)", year),
            "depreciation_amortization_mm": value("折旧与摊销 (D&A)", year), "total_equity_mm": value("归母所有者权益", year),
            "gross_margin_pct": maybe("毛利率 (%)", year),
        })
    # §6 and §17 contain the inputs that turn the cash-flow analysis into the
    # actual Turtle penetration-return calculation. Earlier agent snapshots
    # dropped them, leaving M/R/GG empty even though Tushare had supplied them.
    for annual in annuals:
        year = str(annual["year"])
        payout_pct = maybe("股息支付率（%）", year)
        # §17's payout ratio is aligned to the corresponding fiscal profit.
        # The announcement table can include a distribution declared in one
        # year but paid in the next, so it is only a fallback here.
        dividend_cash = annual["net_profit_mm"] * payout_pct / 100 if payout_pct is not None else None
        if dividend_cash is None:
            dividend_cash = maybe("总分红 (百万元)", year)
        annual["dividend_cash_mm"] = dividend_cash
        annual["real_cash_revenue_mm"] = maybe("真实现金收入", year)
        annual["operating_cash_expense_mm"] = maybe("W 合计", year)
        # Keep every original §17 component when Tushare provided it.  The
        # deterministic engine can then show the full Step 3–8 calculation,
        # rather than silently falling back to a short FCF approximation.
        annual["accounts_receivable_change_mm"] = maybe_any(["T 应收变动", "应收变动"], year)
        annual["contract_liability_change_mm"] = maybe_any(["U 合同负债变动", "合同负债变动"], year)
        annual["asset_disposal_cash_mm"] = maybe_any(["V1 资产处置收回现金", "处置固定资产收回现金"], year, 0)
        annual["investment_income_cash_mm"] = maybe_any(["V5 投资收益收到现金", "取得投资收益收到现金"], year, 0)
        annual["government_subsidy_cash_mm"] = maybe_any(["V2 政府补助", "政府补助收到现金"], year, 0)
        annual["insurance_compensation_cash_mm"] = maybe_any(["V3 保险赔款", "保险赔款"], year, 0)
        annual["other_oneoff_cash_mm"] = maybe_any(["V4 其他一次性", "其他一次性现金流入"], year, 0)
        annual["investment_outflow_mm"] = maybe_any(["X1 投资性购买", "投资性购买"], year, 0)
        annual["implicit_required_spending_mm"] = maybe_any(["X2 隐性必要支出", "隐性必要支出"], year, 0)
    price = value("当前价格", "内容")
    market_cap_mm = value("总市值 (万元)", "内容") / 100
    risk_free_rate = latest_metric("10年期国债收益率 (%)") or latest_metric("美国10年期国债收益率 (%)")
    notes = []
    if risk_free_rate is None:
        risk_free_rate = 1.75
        notes.append("无风险利率接口缺失，本次计算使用 1.75% 的明示假设。")
    if any("回购金额" in fact["name"] for fact in verified):
        notes.append("回购用途未区分，O暂记0；将检索官方公告核实注销、员工持股或市值管理用途。")
    return {
        "company_name": next(f["value"] for f in verified if f["name"].endswith(" | 公司名称 | 内容")),
        "industry": next(f["value"] for f in verified if f["name"].endswith(" | 行业 | 内容")), "currency": "CNY",
        "market_cap_mm": market_cap_mm, "current_price": price, "total_shares_mm": market_cap_mm / price,
        "risk_free_rate_pct": risk_free_rate, "cash_mm": value("货币资金", "2025"),
        "short_investments_mm": maybe("交易性金融资产", "2025", 0), "interest_bearing_debt_mm": value("有息负债（百万元）", "2025"),
        "restricted_cash_mm": maybe_any(["受限货币资金", "受限现金"], "2025", 0),
        "parent_cash_mm": maybe_any(["母公司货币资金", "货币资金（母公司）"], "2025"),
        "historical_low_price": maybe("10年最低", "值"), "maintenance_capex_coefficient": 1.0,
        "latest_dividend_per_share": maybe("每股现金分红(税前)", "2025"),
        "annuals": annuals, "supporting_fact_ids": [fact["id"] for fact in verified], "data_quality_notes": notes,
    }
