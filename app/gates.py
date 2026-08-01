"""Hard publication gates. A model cannot override these deterministic rules."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable


@dataclass(frozen=True)
class GateEvaluation:
    status: str
    reasons: list[str]


def evaluate_gate(*, sources: Iterable[dict], evidence: Iterable[dict], facts: Iterable[dict], claims: Iterable[dict], reviews: Iterable[dict]) -> GateEvaluation:
    sources, evidence, facts, claims, reviews = list(sources), list(evidence), list(facts), list(claims), list(reviews)
    reasons: list[str] = []
    if not any(s["kind"] in {"filing", "regulator", "company_ir", "user_upload"} for s in sources):
        reasons.append("缺少一手披露或经确认的用户上传来源")
    if not evidence:
        reasons.append("尚未从来源提取可定位证据")
    if any(f.get("validation_status", "verified" if f["verified"] else "rejected") == "pending" for f in facts):
        reasons.append("存在等待验证的事实")
    if not claims:
        reasons.append("尚无带证据的研究声明，不能生成策略信号或正式报告")
    review_map = {(r["target_type"], r["target_id"]): r["decision"] for r in reviews}
    for claim in claims:
        decision = review_map.get(("claim", claim["id"]))
        if claim["verification_status"] != "verified" and decision != "waive":
            reasons.append(f"声明 {claim['id']} 未通过证据复核")
        if decision == "reject":
            reasons.append(f"声明 {claim['id']} 已被人工拒绝")
    if reasons:
        return GateEvaluation("blocked", reasons)
    if claims and not all(review_map.get(("claim", c["id"])) in {"approve", "waive"} for c in claims):
        return GateEvaluation("review_required", ["所有声明均须人工确认后才可发布"])
    return GateEvaluation("ready", [])
