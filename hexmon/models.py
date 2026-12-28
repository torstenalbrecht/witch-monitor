from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import date, datetime

NEWS_SOURCES = {"gdelt", "gnews"}
SOCIAL_SOURCES = {"x"}


def stable_id(value: str) -> str:
    # Only an identifier for recognizing known items. The IDs are stored in the
    # database, so a different algorithm would import every item again.
    # nosemgrep: insecure-hash-algorithm-sha1 -- identifier only, not used for security
    return hashlib.sha1(value.encode("utf-8"), usedforsecurity=False).hexdigest()


@dataclass
class RawItem:
    source: str            # gdelt | gnews | x
    external_id: str
    url: str
    title: str | None
    body: str | None
    lang: str | None
    domain: str | None
    published_at: datetime | None
    query_label: str


@dataclass
class Classification:
    is_incident: bool
    confidence: float
    category: str          # killing | attack | banishment | accusation | other
    country_code: str | None
    country_name: str | None
    location: str | None
    event_date: date | None
    killed: int | None
    injured: int | None
    minors_involved: bool | None
    summary_de: str

    @property
    def is_violent(self) -> bool:
        return self.category in {"killing", "attack", "banishment"}
