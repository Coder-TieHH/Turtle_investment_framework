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

    years = ["2025", "2024", "2023", "2022", "2021"]
    annuals = []
    for year in years:
        annuals.append({
            "year": int(year), "revenue_mm": value("营业收入", year), "net_profit_mm": value("归母净利润", year),
            "operating_cash_flow_mm": value("经营活动现金流 (OCF)", year), "capex_mm": value("资本支出(购建固定资产等)", year),
            "depreciation_amortization_mm": value("折旧与摊销 (D&A)", year), "total_equity_mm": value("归母所有者权益", year),
            "gross_margin_pct": maybe("毛利率 (%)", year),
        })
    price = value("当前价格", "内容")
    market_cap_mm = value("总市值 (万元)", "内容") / 100
    notes = ["无风险利率接口缺失，本次计算使用 1.75% 的明示假设。"]
    return {
        "company_name": next(f["value"] for f in verified if f["name"].endswith(" | 公司名称 | 内容")),
        "industry": next(f["value"] for f in verified if f["name"].endswith(" | 行业 | 内容")), "currency": "CNY",
        "market_cap_mm": market_cap_mm, "current_price": price, "total_shares_mm": market_cap_mm / price,
        "risk_free_rate_pct": 1.75, "cash_mm": value("货币资金", "2025"),
        "short_investments_mm": maybe("交易性金融资产", "2025", 0), "interest_bearing_debt_mm": value("有息负债（百万元）", "2025"),
        "historical_low_price": maybe("10年最低", "值"), "maintenance_capex_coefficient": 1.0,
        "annuals": annuals, "supporting_fact_ids": [fact["id"] for fact in verified], "data_quality_notes": notes,
    }
