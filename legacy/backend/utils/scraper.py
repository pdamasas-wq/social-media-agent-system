"""Fetch a blog post and extract its readable text."""
import re

import requests
from bs4 import BeautifulSoup

from .config import MAX_CONTENT_CHARS

HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; SocialMediaStrategist/1.0)"}
_NOISE_TAGS = ["script", "style", "noscript", "nav", "header", "footer", "aside", "form", "svg"]


class ScrapeError(Exception):
    """Raised when a URL cannot be fetched or contains no usable text."""


def extract_text(html: str) -> str:
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(_NOISE_TAGS):
        tag.decompose()

    node = (
        soup.find("article")
        or soup.find("main")
        or soup.find("div", class_=re.compile(r"(post|entry|article)[-_]?(content|body)?", re.I))
        or soup.body
        or soup
    )
    title = soup.title.get_text(strip=True) if soup.title else ""
    text = node.get_text(separator="\n", strip=True)
    text = re.sub(r"\n{2,}", "\n", text)
    return f"{title}\n\n{text}".strip() if title and title not in text[:200] else text


def scrape_blog_content(url: str, timeout: int = 15) -> str:
    try:
        response = requests.get(url, headers=HEADERS, timeout=timeout)
        response.raise_for_status()
    except requests.RequestException as exc:
        raise ScrapeError(f"Could not fetch {url}: {exc}") from exc

    text = extract_text(response.text)
    if len(text) < 50:
        raise ScrapeError("The page did not contain enough readable text to analyze.")
    return text[:MAX_CONTENT_CHARS]
