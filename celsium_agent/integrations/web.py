"""Public website snapshots (CELSIUM site audit + competitor websites).

Polite by design: robots.txt is honoured, one request per page, identified User-Agent, low frequency
(scheduled daily). Only publicly served HTML is read; nothing behind logins.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser

import httpx
from bs4 import BeautifulSoup

from celsium_agent.integrations.base import CheckResult, Integration, IntegrationError

HEADING_LIMIT = 40
LINK_KEYWORDS = re.compile(r"(new|launch|product|collection|news|blog|press|award|project|sauna|spa)", re.I)


@dataclass
class PageSnapshot:
    url: str
    status: int
    title: str = ""
    meta_description: str = ""
    headings: list[str] = field(default_factory=list)
    notable_links: list[dict[str, str]] = field(default_factory=list)
    text_hash: str = ""
    text_excerpt: str = ""

    def as_dict(self) -> dict:
        return self.__dict__.copy()


class PublicWeb(Integration):
    name = "public_web"
    required = ()
    probe_url = "https://celsiumwellness.com/"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._robots: dict[str, RobotFileParser] = {}

    def _check_authenticated(self) -> CheckResult:
        snap = self.snapshot("https://celsiumwellness.com/")
        return CheckResult(self.name, "ok", f"celsiumwellness.com reachable: '{snap.title}'")

    def allowed(self, url: str) -> bool:
        parsed = urlparse(url)
        root = f"{parsed.scheme}://{parsed.netloc}"
        if root not in self._robots:
            rp = RobotFileParser()
            try:
                r = self.http.get(f"{root}/robots.txt")
                rp.parse(r.text.splitlines() if r.status_code == 200 else [])
            except httpx.HTTPError:
                rp.parse([])
            self._robots[root] = rp
        return self._robots[root].can_fetch(self.settings.user_agent, url)

    def snapshot(self, url: str) -> PageSnapshot:
        if not self.allowed(url):
            raise IntegrationError(f"robots.txt disallows {url}", 403)
        r = self.http.get(url)
        if r.status_code >= 400:
            raise IntegrationError(f"GET {url} -> HTTP {r.status_code}", r.status_code)
        return parse_page(str(r.url), r.status_code, r.text)


def parse_page(url: str, status: int, html: str) -> PageSnapshot:
    soup = BeautifulSoup(html, "lxml")
    for tag in soup(["script", "style", "noscript", "svg"]):
        tag.decompose()
    title = soup.title.get_text(strip=True) if soup.title else ""
    md = soup.find("meta", attrs={"name": "description"})
    headings = []
    for h in soup.find_all(["h1", "h2", "h3"]):
        t = " ".join(h.get_text(" ", strip=True).split())
        if t and t not in headings:
            headings.append(t)
    links = []
    seen = set()
    for a in soup.find_all("a", href=True):
        text = " ".join(a.get_text(" ", strip=True).split())
        href = urljoin(url, a["href"])
        if text and LINK_KEYWORDS.search(text + href) and href not in seen and urlparse(href).netloc == urlparse(url).netloc:
            seen.add(href)
            links.append({"text": text[:120], "href": href})
    for tag in soup(["header", "footer", "nav", "form"]):
        tag.decompose()
    text = " ".join(soup.get_text(" ", strip=True).split())
    return PageSnapshot(url=url, status=status, title=title,
                        meta_description=md["content"].strip() if md and md.get("content") else "",
                        headings=headings[:HEADING_LIMIT], notable_links=links[:60],
                        text_hash=hashlib.sha256(text.encode()).hexdigest(), text_excerpt=text[:1500])
