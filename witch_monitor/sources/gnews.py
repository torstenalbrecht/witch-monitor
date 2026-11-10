"""Google-News-RSS-Suche – kostenlos, ohne Schlüssel."""
from __future__ import annotations

import html
import logging
import re
from calendar import timegm
from datetime import datetime, timezone
from urllib.parse import urlparse

import feedparser
import httpx

from ..models import RawItem, stable_id

log = logging.getLogger(__name__)
GNEWS_URL = "https://news.google.com/rss/search"
_TAG_RE = re.compile(r"<[^>]+>")


def _strip_html(text: str | None) -> str | None:
    if not text:
        return None
    return html.unescape(_TAG_RE.sub(" ", text)).strip() or None


def parse(feed_text: str, label: str, lang: str) -> list[RawItem]:
    feed = feedparser.parse(feed_text)
    items = []
    for e in feed.entries:
        link = e.get("link")
        if not link:
            continue
        published = None
        if e.get("published_parsed"):
            published = datetime.fromtimestamp(timegm(e.published_parsed), tz=timezone.utc)
        src = e.get("source") or {}
        src_href = src.get("href") if hasattr(src, "get") else None
        domain = urlparse(src_href).netloc if src_href else None
        items.append(RawItem(
            source="gnews",
            # Google-Links sind Redirects; die ID ist über Editionen hinweg gleich
            external_id=stable_id(e.get("id") or link),
            url=link,
            title=e.get("title"),
            body=_strip_html(e.get("summary")),
            lang=lang,
            domain=domain,
            published_at=published,
            query_label=label,
        ))
    return items


def fetch(client: httpx.Client, query: str, edition: dict, label: str, lang: str) -> list[RawItem]:
    params = {"q": query, **edition}
    try:
        resp = client.get(GNEWS_URL, params=params, timeout=30, follow_redirects=True)
        resp.raise_for_status()
    except httpx.HTTPError as exc:
        log.warning("Google News %s (%s): %s", label, edition.get("ceid"), exc)
        return []
    return parse(resp.text, label, lang)
