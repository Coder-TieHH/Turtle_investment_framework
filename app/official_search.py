"""为未解决研究事项受控发现来源。

语言模型只规划“查什么”，从不获得网络工具权限；本模块负责发现、保存本地快照，
并将证据校验交给常规流程。
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from html.parser import HTMLParser
from urllib.parse import parse_qs, unquote, urlparse

import requests

from app.evidence import is_safe_remote_url


@dataclass(frozen=True)
class SearchHit:
    url: str
    title: str


class _ResultParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.links: list[tuple[str, str]] = []
        self._href: str | None = None
        self._text: list[str] = []

    def handle_starttag(self, tag: str, attrs) -> None:
        if tag == "a":
            href = dict(attrs).get("href")
            if href:
                self._href, self._text = href, []

    def handle_data(self, data: str) -> None:
        if self._href is not None:
            self._text.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag == "a" and self._href is not None:
            self.links.append((self._href, " ".join(self._text).strip()))
            self._href, self._text = None, []


def _destination(href: str) -> str:
    """解析 DuckDuckGo 的跳转链接，但不实际跟随跳转。"""
    parsed = urlparse(href)
    if "duckduckgo.com" in (parsed.hostname or "") and parsed.path.startswith("/l/"):
        return unquote(parse_qs(parsed.query).get("uddg", [""])[0])
    return href


def discover_official_urls(query: str, market: str, domain: str, *, limit: int = 2,
                           get=None) -> list[SearchHit]:
    """发现少量目标来源 URL；搜索结果页永远不是证据。

    DuckDuckGo 仅充当链接目录。返回 URL 会在抓取和保存前单独做安全校验；传入
    ``get`` 可使安全边界易于回归测试。
    """
    clients = [get] if get is not None else []
    if get is None:
        # VPN 可能是系统代理、TUN 接口或仅网关代理。默认先走系统代理，再尝试直连；
        # 环境变量可固定该选择，便于排查本机网络问题。
        mode = os.getenv("TURTLE_WEB_PROXY_MODE", "auto").lower()
        if mode not in {"auto", "system", "direct"}:
            raise ValueError("TURTLE_WEB_PROXY_MODE must be auto, system or direct")
        if mode in {"auto", "system"}:
            system = requests.Session()
            system.trust_env = True
            clients.append(system.get)
        if mode in {"auto", "direct"}:
            direct = requests.Session()
            direct.trust_env = False
            clients.append(direct.get)
    lookup = f"site:{domain} {query}"[:500]
    sources = [
        ("https://html.duckduckgo.com/html/", {"q": lookup}),
        # 部分大陆网络无法访问 DuckDuckGo；Bing 仅用于发现链接，
        # 搜索结果页绝不保存为研究来源或证据。
        ("https://www.bing.com/search", {"q": lookup}),
    ]
    last_error: requests.RequestException | None = None
    response_received = False
    for client in clients:
        for source_url, params in sources:
            try:
                response = client(source_url, params=params, timeout=20,
                                  headers={"User-Agent": "Mozilla/5.0 Turtle-Investment-Agent/0.2"})
                response.raise_for_status()
            except requests.RequestException as exc:
                last_error = exc
                continue
            response_received = True
            parser = _ResultParser()
            parser.feed(response.text)
            found: list[SearchHit] = []
            seen: set[str] = set()
            for href, title in parser.links:
                url = _destination(href)
                if url in seen or not url.startswith(("https://", "http://")):
                    continue
                if not is_safe_remote_url(url).ok:
                    continue
                # 计划只能使用指定域名，不能借用搜索结果中的相邻站点。
                host = (urlparse(url).hostname or "").lower()
                if host != domain.lower() and not host.endswith("." + domain.lower()):
                    continue
                seen.add(url)
                found.append(SearchHit(url=url, title=title or "模型检索到的官方资料"))
                if len(found) >= limit:
                    break
            if found:
                return found
    if response_received:
        return []
    if last_error:
        raise last_error
    return []
