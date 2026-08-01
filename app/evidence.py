"""Evidence source policy and deterministic validation functions."""

from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import urlparse


OFFICIAL_DOMAINS = {
    "CN": ("cninfo.com.cn", "sse.com.cn", "szse.cn", "csrc.gov.cn", "stats.gov.cn", "chinabond.com.cn", "pbc.gov.cn"),
    "HK": ("hkexnews.hk", "hkex.com.hk", "hkma.gov.hk", "censtatd.gov.hk"),
    "US": ("sec.gov", "investor.gov", "bea.gov", "bls.gov", "treasury.gov"),
}


@dataclass(frozen=True)
class ValidationResult:
    ok: bool
    reason: str = ""


def is_whitelisted_url(market: str, url: str | None) -> ValidationResult:
    if not url:
        return ValidationResult(True)
    host = (urlparse(url).hostname or "").lower()
    if any(host == allowed or host.endswith(f".{allowed}") for allowed in OFFICIAL_DOMAINS[market]):
        return ValidationResult(True)
    return ValidationResult(False, f"{host or 'unknown domain'} 不在 {market} 市场的一手来源白名单中")


def normalize(text: str) -> str:
    return "".join(text.split()).replace("，", ",").replace("。", ".")


def verify_citation(evidence_text: str, quote: str, value: str) -> ValidationResult:
    """A claimed quote and its value must be recoverable from immutable evidence text."""
    evidence_normalized, quote_normalized = normalize(evidence_text), normalize(quote)
    if quote_normalized not in evidence_normalized:
        return ValidationResult(False, "引用文本不在指定证据块中")
    if normalize(value) not in quote_normalized and normalize(value) not in evidence_normalized:
        return ValidationResult(False, "事实值不在引用或指定证据块中")
    return ValidationResult(True)
