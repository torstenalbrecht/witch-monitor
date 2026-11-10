"""Zuordnung neuer Treffer zu bestehenden Vorfällen."""
from __future__ import annotations

import re
import unicodedata
from datetime import datetime, timedelta, timezone

from rapidfuzz import fuzz

from .models import Classification

DATE_WINDOW = timedelta(days=3)
UNDATED_WINDOW = timedelta(days=5)
LOCATION_THRESHOLD = 80
SUMMARY_THRESHOLD = 65


def norm(text: str | None) -> str:
    if not text:
        return ""
    text = unicodedata.normalize("NFKD", text)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = re.sub(r"\b(state|county|district|region|province|village|town)\b", " ", text.lower())
    return re.sub(r"[^a-z0-9 ]+", " ", text).strip()


def _dates_compatible(c: Classification, inc: dict, now: datetime) -> bool:
    if c.event_date and inc.get("event_date"):
        return abs(c.event_date - inc["event_date"]) <= DATE_WINDOW
    first_seen = inc.get("first_seen") or now
    return now - first_seen <= UNDATED_WINDOW


def score(c: Classification, inc: dict, now: datetime | None = None) -> float:
    """0 = passt nicht, sonst Ähnlichkeitswert (höher = besser)."""
    now = now or datetime.now(timezone.utc)
    if (c.country_code or None) != (inc.get("country_code") or None):
        return 0.0
    if not _dates_compatible(c, inc, now):
        return 0.0
    loc_a, loc_b = norm(c.location), norm(inc.get("location"))
    summ = fuzz.token_set_ratio(norm(c.summary_de), norm(inc.get("summary_de")))
    if loc_a and loc_b:
        loc = fuzz.token_set_ratio(loc_a, loc_b)
        if loc >= LOCATION_THRESHOLD:
            return loc + summ / 10
        return 0.0
    # Ohne Ortsangabe muss die Zusammenfassung sehr ähnlich sein
    return summ if summ >= SUMMARY_THRESHOLD else 0.0


def best_match(c: Classification, incidents: list[dict], now: datetime | None = None) -> int | None:
    best_id, best = None, 0.0
    for inc in incidents:
        s = score(c, inc, now)
        if s > best:
            best_id, best = inc["id"], s
    return best_id
