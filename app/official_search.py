"""Controlled discovery of first-party sources for unresolved research items.

The language model plans *what* to look for.  It never receives a network
tool: this module performs discovery, accepts only an already allowlisted
domain, stores the resulting page locally, and leaves evidence validation to
the normal pipeline.
"""

from __future__ import annotations

from dataclasses import dataclass
from html.parser import HTMLParser
from urllib.parse import parse_qs, unquote, urlparse

import requests

from app.evidence import is_whitelisted_url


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
    """Unwrap DuckDuckGo's redirect URL without following it."""
    parsed = urlparse(href)
    if "duckduckgo.com" in (parsed.hostname or "") and parsed.path.startswith("/l/"):
        return unquote(parse_qs(parsed.query).get("uddg", [""])[0])
    return href


def discover_official_urls(query: str, market: str, domain: str, *, limit: int = 2,
                           get=None) -> list[SearchHit]:
    """Discover a small set of official URLs; search pages are never evidence.

    DuckDuckGo is used only as a directory.  Every returned URL is separately
    checked against the product's source whitelist before it can be fetched or
    saved.  Passing ``get`` makes the security boundary easy to regression test.
    """
    if get is None:
        # The desktop proxy used by some model gateways rejects ordinary web
        # requests.  Discovery is public-source access and must not inherit a
        # gateway-only proxy setting.
        session = requests.Session()
        session.trust_env = False
        get = session.get
    lookup = f"site:{domain} {query}"[:500]
    sources = [
        ("https://html.duckduckgo.com/html/", {"q": lookup}),
        # DuckDuckGo is unavailable on some mainland networks.  Bing is a
        # discovery fallback only; its result page is never persisted as a
        # research source or treated as evidence.
        ("https://www.bing.com/search", {"q": lookup}),
    ]
    last_error: requests.RequestException | None = None
    response_received = False
    for source_url, params in sources:
        try:
            response = get(source_url, params=params, timeout=20,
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
            if not is_whitelisted_url(market, url).ok:
                continue
            # The plan may only ask for its selected official domain, not any
            # neighbouring allowlisted host returned by the search engine.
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
