"""Classification and extraction with Ollama (structured output)."""
from __future__ import annotations

import json
import logging
from datetime import date

import httpx

from .models import Classification

log = logging.getLogger(__name__)

CATEGORIES = ["killing", "attack", "banishment", "accusation", "other"]

# No nullable types in the schema – not every Ollama version can handle them.
# Unknown = "" or -1, turned into None in normalize().
SCHEMA = {
    "type": "object",
    "properties": {
        "is_incident": {"type": "boolean"},
        "confidence": {"type": "number"},
        "category": {"type": "string", "enum": CATEGORIES},
        "country_code": {"type": "string"},
        "country_name": {"type": "string"},
        "location": {"type": "string"},
        "event_date": {"type": "string"},
        "killed": {"type": "integer"},
        "injured": {"type": "integer"},
        "minors_involved": {"type": "string", "enum": ["yes", "no", "unknown"]},
        "summary_de": {"type": "string"},
    },
    "required": list(
        ["is_incident", "confidence", "category", "country_code", "country_name", "location",
         "event_date", "killed", "injured", "minors_involved", "summary_de"]
    ),
}

SYSTEM_PROMPT = """Du analysierst Nachrichten und Social-Media-Posts für ein humanitäres Monitoring.
Gesucht sind KONKRETE Vorfälle in Afrika, bei denen Menschen der Hexerei/Zauberei beschuldigt
und deshalb angegriffen, getötet, verbrannt, gelyncht oder vertrieben wurden.

is_incident = true nur, wenn der Text ein reales, konkretes Ereignis in einem afrikanischen Land
beschreibt. false bei: Filmen, Serien, Büchern, Religion/Predigten allgemein, Satire, Meinungen,
Statistiken ohne konkreten Fall, Hexerei-Vorwürfen ohne Bezug zu Afrika, Gerichtsverfahren über
reine Betrugsfälle mit "Zauberern".

category:
- killing: mindestens eine Person getötet (auch verbrannt/gelyncht)
- attack: Angriff/Misshandlung ohne bekannte Todesopfer
- banishment: Vertreibung, Hausverbrennung, Ausschluss aus der Gemeinschaft
- accusation: nur Anschuldigung/Bedrohung, noch keine Gewalt
- other: sonstiges

Regeln:
- country_code: ISO-3166-1 alpha-2 (z. B. NG, KE, GH). Unbekannt: "".
- country_name: englischer Ländername. Unbekannt: "".
- location: Ort/Bezirk/Region wie im Text, ohne Erfindungen. Unbekannt: "".
- event_date: YYYY-MM-DD, relativ zum Veröffentlichungsdatum auflösen. Unbekannt: "".
- killed/injured: Zahlen; unbekannt: -1.
- minors_involved: "yes", wenn Kinder/Minderjährige betroffen sind, sonst "no"/"unknown".
- summary_de: 1–2 sachliche Sätze auf Deutsch. KEINE Namen von Opfern, KEINE grausamen Details.
- confidence: 0.0–1.0, wie sicher du bist, dass es ein echter, konkreter Vorfall ist.
Antworte ausschließlich mit JSON nach Schema."""


def _none_if(value, *empty):
    return None if value in empty else value


def normalize(raw: dict) -> Classification:
    ev = None
    if d := (raw.get("event_date") or "").strip():
        try:
            ev = date.fromisoformat(d[:10])
        except ValueError:
            ev = None
    cc = (raw.get("country_code") or "").strip().upper()
    cat = raw.get("category") if raw.get("category") in CATEGORIES else "other"
    minors = {"yes": True, "no": False}.get(raw.get("minors_involved"))

    def _int(v):
        try:
            v = int(v)
        except (TypeError, ValueError):
            return None
        return v if v >= 0 else None

    return Classification(
        is_incident=bool(raw.get("is_incident")),
        confidence=max(0.0, min(1.0, float(raw.get("confidence") or 0))),
        category=cat,
        country_code=cc if len(cc) == 2 else None,
        country_name=_none_if((raw.get("country_name") or "").strip(), ""),
        location=_none_if((raw.get("location") or "").strip(), ""),
        event_date=ev,
        killed=_int(raw.get("killed")),
        injured=_int(raw.get("injured")),
        minors_involved=minors,
        summary_de=(raw.get("summary_de") or "").strip(),
    )


def build_user_prompt(item: dict) -> str:
    parts = [f"Quelle: {item['source']} ({item.get('domain') or '-'})"]
    if item.get("published_at"):
        parts.append(f"Veröffentlicht: {item['published_at']:%Y-%m-%d}")
    if item.get("title"):
        parts.append(f"Titel: {item['title']}")
    if item.get("body"):
        parts.append(f"Text: {item['body'][:2000]}")
    return "\n".join(parts)


def classify(client: httpx.Client, ollama_url: str, model: str, item: dict) -> Classification:
    resp = client.post(
        f"{ollama_url.rstrip('/')}/api/chat",
        json={
            "model": model,
            "stream": False,
            "format": SCHEMA,
            "options": {"temperature": 0},
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": build_user_prompt(item)},
            ],
        },
        timeout=180,
    )
    resp.raise_for_status()
    content = resp.json()["message"]["content"]
    return normalize(json.loads(content))
