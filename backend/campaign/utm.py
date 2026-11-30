"""Tracked links so organic traffic from each network shows up separately in analytics."""
import re
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit


def slugify(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-")
    return slug[:60] or "campaign"


def utm_link(website: str, platform: str, campaign: str) -> str:
    parts = urlsplit(website if "://" in website else f"https://{website}")
    query = dict(parse_qsl(parts.query))
    query.update({"utm_source": platform, "utm_medium": "organic_social", "utm_campaign": slugify(campaign)})
    return urlunsplit((parts.scheme, parts.netloc, parts.path or "/", urlencode(query), parts.fragment))


def utm_links(website: str, platforms, campaign: str) -> dict:
    if not website:
        return {}
    return {p: utm_link(website, p, campaign) for p in platforms}
