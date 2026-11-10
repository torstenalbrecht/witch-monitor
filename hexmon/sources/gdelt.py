"""GDELT DOC 2.0 API – kostenlos, ca. 1 Anfrage / 5 s erlaubt."""
from __future__ import annotations

import json
import logging
import time
from datetime import datetime, timezone

import httpx

from ..models import RawItem, stable_id

log = logging.getLogger(__name__)
GDELT_URL = "https://api.gdeltproject.org/api/v2/doc/doc"
MIN_INTERVAL_S = 6.0
_last_call = 0.0


def parse(data: dict, label: str) -> list[RawItem]:
    items = []
    for art in data.get("articles", []) or []:
        url = art.get("url")
        if not url:
            continue
        published = None
        if seen := art.get("seendate"):
            try:
                published = datetime.strptime(seen, "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
            except ValueError:
                pass
        items.append(RawItem(
            source="gdelt",
            external_id=stable_id(url),
            url=url,
            title=art.get("title"),
            body=None,  # GDELT liefert keinen Text – Titel reicht für die Vorklassifikation
            lang=art.get("language"),
            domain=art.get("domain"),
            published_at=published,
            query_label=label,
        ))
    return items


def fetch(client: httpx.Client, query: str, label: str, lookback_hours: int) -> list[RawItem]:
    global _last_call
    wait = MIN_INTERVAL_S - (time.monotonic() - _last_call)
    if wait > 0:
        time.sleep(wait)
    params = {
        "query": query,
        "mode": "ArtList",
        "format": "json",
        "maxrecords": 250,
        "timespan": f"{lookback_hours}h",
        "sort": "DateDesc",
    }
    try:
        resp = client.get(GDELT_URL, params=params, timeout=30)
        _last_call = time.monotonic()
        resp.raise_for_status()
    except httpx.HTTPError as exc:
        log.warning("GDELT %s: %s", label, exc)
        return []
    # Bei Syntaxfehlern antwortet GDELT mit Klartext statt JSON
    try:
        data = resp.json()
    except json.JSONDecodeError:
        log.warning("GDELT %s: keine JSON-Antwort: %s", label, resp.text[:200])
        return []
    return parse(data, label)
