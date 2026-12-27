"""X API v2 recent search (pay-per-use) with a hard monthly budget.

Billing is per post delivered. Therefore:
- only one page per query (no pagination)
- since_id per query, so that nothing is read twice
- a budget check against the table x_usage before every query
"""
from __future__ import annotations

import logging
from datetime import datetime

import httpx

from ..models import RawItem

log = logging.getLogger(__name__)
X_SEARCH_URL = "https://api.x.com/2/tweets/search/recent"
MAX_QUERY_LEN = 512


def build_triggered_query(base: str, places: list[str]) -> str | None:
    """Appends a place group to the baseline query without exceeding 512 characters."""
    terms: list[str] = []
    for p in places:
        p = p.replace('"', "").strip()
        if not p:
            continue
        term = f'"{p}"' if " " in p else p
        candidate = f"{base} ({' OR '.join(terms + [term])})"
        if len(candidate) > MAX_QUERY_LEN:
            break
        terms.append(term)
    if not terms:
        return None
    return f"{base} ({' OR '.join(terms)})"


def parse(data: dict, label: str) -> list[RawItem]:
    users = {u["id"]: u.get("username") for u in data.get("includes", {}).get("users", [])}
    items = []
    for t in data.get("data", []) or []:
        username = users.get(t.get("author_id"), "i")
        published = None
        if ts := t.get("created_at"):
            published = datetime.fromisoformat(ts.replace("Z", "+00:00"))
        items.append(RawItem(
            source="x",
            external_id=t["id"],
            url=f"https://x.com/{username}/status/{t['id']}",
            title=None,
            body=t.get("text"),
            lang=t.get("lang"),
            domain="x.com",
            published_at=published,
            query_label=label,
        ))
    return items


def fetch(
    client: httpx.Client,
    token: str,
    query: str,
    label: str,
    max_results: int,
    since_id: str | None,
) -> tuple[list[RawItem], str | None]:
    """Returns (items, newest_id)."""
    params = {
        "query": query,
        "max_results": max(10, min(100, max_results)),
        "tweet.fields": "created_at,lang,author_id",
        "expansions": "author_id",
        "user.fields": "username",
    }
    if since_id:
        params["since_id"] = since_id
    try:
        resp = client.get(
            X_SEARCH_URL,
            params=params,
            headers={"Authorization": f"Bearer {token}"},
            timeout=30,
        )
    except httpx.HTTPError as exc:
        log.warning("X %s: %s", label, exc)
        return [], None
    if resp.status_code == 429:
        log.warning("X %s: rate limit reached, skipping", label)
        return [], None
    if resp.status_code == 402:
        log.error("X: credits used up (402) – check the console")
        return [], None
    if resp.status_code >= 400:
        log.warning("X %s: HTTP %s %s", label, resp.status_code, resp.text[:300])
        return [], None
    data = resp.json()
    return parse(data, label), data.get("meta", {}).get("newest_id")
