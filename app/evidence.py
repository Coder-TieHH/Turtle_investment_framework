"""Evidence source policy and deterministic validation functions."""

from __future__ import annotations

from dataclasses import dataclass
from ipaddress import ip_address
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


@dataclass(frozen=True)
class SourceAssessment:
    """How a captured source may be used by the research workflow."""

    tier: str
    calculation_eligible: bool
    caution: str


def classify_source(market: str, url: str | None, kind: str) -> SourceAssessment:
    """Classify sources without treating open-web material as primary evidence."""
    if not url:
        return SourceAssessment("user_supplied", False, "用户上传来源；需人工确认发布主体和数据时点。")
    official = is_whitelisted_url(market, url).ok
    if official:
        return SourceAssessment("primary", True, "一手披露/官方统计；仍应核对披露期、合并口径与单位。")
    if kind == "company_ir":
        return SourceAssessment("first_party_unverified", False, "自称公司 IR 但域名未在官方清单；需人工核验发布主体，不能单独驱动计算。")
    return SourceAssessment("secondary", False, "非一手或小众网站；仅作线索/定性佐证，核对发布日期、转载链、口径、样本和利益冲突，不可单独驱动龟龟计算。")


def is_safe_remote_url(url: str | None) -> ValidationResult:
    """Allow open-web research while rejecting obvious local-network targets."""
    parsed = urlparse(url or "")
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        return ValidationResult(False, "URL 必须是带公开主机名的 http 或 https 地址")
    host = parsed.hostname.lower()
    if host in {"localhost", "localhost.localdomain"} or host.endswith(".local"):
        return ValidationResult(False, "不允许抓取本机或局域网地址")
    try:
        if ip_address(host).is_private or ip_address(host).is_loopback or ip_address(host).is_link_local:
            return ValidationResult(False, "不允许抓取本机或局域网地址")
    except ValueError:
        pass
    return ValidationResult(True)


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
