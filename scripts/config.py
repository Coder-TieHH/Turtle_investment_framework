"""龟龟投资框架的配置与工具函数。"""

from __future__ import annotations

import os
import re
import glob
import threading
import time
from typing import Optional
from urllib.parse import urlparse


# 本 Python 进程内所有采集/选股客户端共享此限制。服务商当前允许每分钟 120 次请求；
# 即便同一 Agent 进程使用多个客户端，0.55 秒间隔仍留有小幅安全余量（约每分钟 109 次）。
_TUSHARE_RATE_LOCK = threading.Lock()
_tushare_last_request_at = 0.0
_TUSHARE_MIN_REQUEST_INTERVAL_SECONDS = 0.55


def throttle_tushare_request() -> None:
    """在单次 API 调用前等待进程级 Tushare 请求额度。"""
    global _tushare_last_request_at
    with _TUSHARE_RATE_LOCK:
        remaining = _TUSHARE_MIN_REQUEST_INTERVAL_SECONDS - (
            time.monotonic() - _tushare_last_request_at
        )
        if remaining > 0:
            time.sleep(remaining)
        _tushare_last_request_at = time.monotonic()


def _load_env_file() -> None:
    """若项目根目录存在 .env，则加载它。"""
    env_path = os.path.join(os.path.dirname(__file__), "..", ".env")
    env_path = os.path.normpath(env_path)
    if not os.path.isfile(env_path):
        return
    with open(env_path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if "=" in line:
                key, _, value = line.partition("=")
                key = key.strip()
                value = value.strip().strip("'\"")
                if key and key not in os.environ:
                    os.environ[key] = value


def get_token() -> str:
    """从环境变量或 .env 获取 Tushare Pro API 令牌。

    为兼容旧调用，返回当前 API 模式匹配的令牌；用户在 .env 切换到 http_proxy 后，
    既有的 `TushareClient(get_token())` 调用仍可工作。
    """
    _load_env_file()
    return get_token_for_mode(get_api_mode())


def get_api_url() -> Optional[str]:
    """若设置 TUSHARE_API_URL，返回自定义 Tushare API 地址。

    配置券商 API 地址后，TushareClient 会经由该地址调用，并自动升级 VIP 端点以获得更高频率。
    """
    _load_env_file()
    return os.environ.get("TUSHARE_API_URL") or None


# --- HTTP 代理 / 统一 pro_api 工厂 ---

API_MODE_OFFICIAL = "official"
API_MODE_HTTP_PROXY = "http_proxy"
API_MODE_BROKER = "broker"


def get_http_proxy_url() -> Optional[str]:
    """Return TUSHARE_HTTP_URL if configured (the self-hosted proxy endpoint)."""
    _load_env_file()
    url = os.environ.get("TUSHARE_HTTP_URL") or None
    if url and not url.endswith("/"):
        url = url + "/"
    return url


def bypass_system_proxy_for_tushare(url: str) -> None:
    """Keep the assigned Tushare gateway out of a local HTTP(S) proxy.

    Some desktop proxy clients advertise themselves through system settings.
    The provider gateway is already the final Tushare transport, so sending it
    through that proxy can cause a TLS EOF before the request reaches the
    gateway.  Preserve existing exclusions and add only this gateway host.
    """
    host = urlparse(url).hostname
    if not host:
        return
    existing = os.environ.get("NO_PROXY") or os.environ.get("no_proxy") or ""
    excluded = {entry.strip().lower() for entry in existing.split(",") if entry.strip()}
    if host.lower() not in excluded:
        existing = ",".join(part for part in (existing.rstrip(","), host) if part)
    os.environ["NO_PROXY"] = existing
    os.environ["no_proxy"] = existing


def get_api_mode() -> str:
    """Resolve the active API mode.

    Explicit `TUSHARE_API_MODE` wins; otherwise auto-detect:
        TUSHARE_HTTP_URL set → http_proxy
        TUSHARE_API_URL  set → broker
        else                 → official
    """
    _load_env_file()
    explicit = (os.environ.get("TUSHARE_API_MODE") or "").strip().lower()
    if explicit in (API_MODE_OFFICIAL, API_MODE_HTTP_PROXY, API_MODE_BROKER):
        return explicit
    if get_http_proxy_url():
        return API_MODE_HTTP_PROXY
    if get_api_url():
        return API_MODE_BROKER
    return API_MODE_OFFICIAL


def get_token_for_mode(mode: str) -> str:
    """Pick the right token for the given mode, with fallback to TUSHARE_TOKEN."""
    _load_env_file()
    if mode == API_MODE_HTTP_PROXY:
        token = (
            os.environ.get("TUSHARE_TOKEN_HTTP")
            or os.environ.get("TUSHARE_TOKEN")
            or ""
        )
        if not token:
            raise RuntimeError(
                "http_proxy 模式需要 TUSHARE_TOKEN_HTTP（或 TUSHARE_TOKEN 作为回退）。"
            )
        return token
    token = os.environ.get("TUSHARE_TOKEN", "")
    if not token:
        raise RuntimeError(
            "TUSHARE_TOKEN is not set.\n"
            "Option 1: Copy .env.sample to .env and fill in your token\n"
            "Option 2: export TUSHARE_TOKEN='your_token_here'\n"
            "Get a token at: https://tushare.pro/register"
        )
    return token


def build_pro_api(token: Optional[str] = None, *, timeout: int = 30):
    """Initialize a Tushare pro_api client honoring the active API mode.

    Returns:
        (pro, info) where info = {
            "mode": str,
            "url": str | None,        # custom URL applied (None for official)
            "vip_mode": bool,         # True only for broker mode (auto-upgrade endpoints)
            "token": str,             # token actually used
        }

    Mode behavior:
        official   — plain ts.pro_api(token), no URL override.
        http_proxy — set _DataApi__http_url to TUSHARE_HTTP_URL (mandatory; otherwise
                     the proxy reports "您的token不对"). No VIP upgrade.
        broker     — set _DataApi__http_url to TUSHARE_API_URL and enable VIP map.
    """
    import tushare as ts
    from tushare.pro import client as ts_client

    mode = get_api_mode()
    effective_token = token or get_token_for_mode(mode)

    ts.set_token(effective_token)
    pro = ts.pro_api(timeout=timeout)

    url: Optional[str] = None
    vip_mode = False

    if mode == API_MODE_HTTP_PROXY:
        url = get_http_proxy_url()
        if not url:
            raise RuntimeError(
                "http_proxy 模式需要在 .env 中设置 TUSHARE_HTTP_URL，"
                "例如 http://121.40.135.59:8010/"
            )
        bypass_system_proxy_for_tushare(url)
        # 指定代理要求修改 SDK 内部 DataApi 地址。类属性符合服务商文档示例，实例属性则覆盖
        # 已创建的 ``pro`` 客户端，因此两者均需设置。
        ts_client.DataApi._DataApi__http_url = url
        pro._DataApi__token = effective_token
        pro._DataApi__http_url = url
    elif mode == API_MODE_BROKER:
        url = get_api_url()
        if url:
            pro._DataApi__token = effective_token
            pro._DataApi__http_url = url
            vip_mode = True

    return pro, {
        "mode": mode,
        "url": url,
        "vip_mode": vip_mode,
        "token": effective_token,
    }


def validate_stock_code(code: str) -> str:
    """Validate and normalize a stock code to Tushare format.

    Supports:
        - A-share: 600887.SH, 000858.SZ, 300750.SZ
        - HK: 00700.HK, 09988.HK (1-5 digits, zero-padded to 5)
        - Plain codes: 600887 -> 600887.SH, 000858 -> 000858.SZ
        - Plain 1-5 digit codes -> HK (e.g., 696 -> 00696.HK)

    Args:
        code: Stock code string.

    Returns:
        str: Normalized Tushare-format code (e.g., '600887.SH').

    Raises:
        ValueError: If the code format is not recognized.
    """
    code = code.strip().upper()

    # 已是 Tushare 格式。
    if re.match(r"^\d{6}\.(SH|SZ)$", code):
        return code
    m = re.match(r"^(\d{1,5})\.HK$", code)
    if m:
        return f"{m.group(1).zfill(5)}.HK"

    # 纯 6 位 A 股代码。
    if re.match(r"^\d{6}$", code):
        if code.startswith("6"):
            return f"{code}.SH"
        elif code.startswith(("0", "3")):
            return f"{code}.SZ"
        else:
            raise ValueError(
                f"Unrecognized A-share code prefix: {code}. "
                "Expected 6xxxxx (SH), 0xxxxx or 3xxxxx (SZ)."
            )

    # 纯 1–5 位港股代码。
    if re.match(r"^\d{1,5}$", code):
        return f"{code.zfill(5)}.HK"

    # 已是美股格式，例如 AAPL.US。
    if re.match(r"^[A-Z]{1,5}\.US$", code):
        return code

    # 纯字母 ticker 视作美股。
    if re.match(r"^[A-Z]{1,5}$", code):
        return f"{code}.US"

    raise ValueError(
        f"Unrecognized stock code format: '{code}'. "
        "Expected: 600887.SH, 000858.SZ, 00700.HK, AAPL.US, or plain digits."
    )


def check_local_pdf(stock_code: str, year: int, search_dir: str = ".",
                    report_type: str = "年报") -> Optional[str]:
    """Check if a report PDF exists locally.

    Args:
        stock_code: Stock code (e.g., '600887' or '600887.SH').
        year: Fiscal year to look for.
        search_dir: Directory to search in.
        report_type: Type of report to search for ('年报' or '中报').

    Returns:
        Path to the PDF if found, None otherwise.
    """
    # 提取代码的数字部分。
    numeric_code = stock_code.split(".")[0]

    if report_type == "中报":
        patterns = [
            f"*{numeric_code}*{year}*中报*.pdf",
            f"*{numeric_code}*{year}*半年*.pdf",
            f"*{numeric_code}*{year}*interim*.pdf",
            f"*{numeric_code}*{year}*H1*.pdf",
            f"{numeric_code}_{year}_中报.pdf",
        ]
    else:
        patterns = [
            f"*{numeric_code}*{year}*.pdf",
            f"*{numeric_code}*{year}*年报*.pdf",
            f"{numeric_code}_{year}_*.pdf",
        ]

    for pattern in patterns:
        matches = glob.glob(os.path.join(search_dir, pattern))
        if matches:
            return matches[0]

    return None


def validate_pdf(filepath: str) -> "tuple[bool, str]":
    """Validate that a file is a real PDF.

    Args:
        filepath: Path to the file.

    Returns:
        Tuple of (is_valid, reason).
    """
    if not os.path.exists(filepath):
        return False, f"File not found: {filepath}"

    size = os.path.getsize(filepath)
    if size < 100 * 1024:  # 100KB minimum
        return False, f"File too small ({size} bytes), likely not a real annual report"

    with open(filepath, "rb") as f:
        magic = f.read(20)
        if b"%PDF-" not in magic:
            return False, "File does not start with %PDF- magic bytes"

    return True, "Valid PDF"
