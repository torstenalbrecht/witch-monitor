"""Tägliches Digest als Markdown-Datei und optional per Signal."""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx

from . import db

log = logging.getLogger(__name__)

CATEGORY_DE = {
    "killing": "Tötung",
    "attack": "Angriff",
    "banishment": "Vertreibung",
    "accusation": "Anschuldigung",
    "other": "Sonstiges",
}
STATUS_DE = {
    "mehrfach": "Mehrere Medien",
    "gemeldet": "Ein Medium",
    "unbestaetigt": "Nur Social Media – unbestätigt",
}


def render(incidents: list[dict], sources: dict[int, list[dict]], day: datetime) -> str:
    lines = [f"# Hexerei-Monitor – {day:%d.%m.%Y}", ""]
    if not incidents:
        lines.append("Keine neuen oder aktualisierten Vorfälle.")
        return "\n".join(lines) + "\n"

    current_status = None
    for inc in incidents:
        if inc["status"] != current_status:
            current_status = inc["status"]
            lines += [f"## {STATUS_DE.get(current_status, current_status)}", ""]
        where = ", ".join(p for p in (inc.get("location"), inc.get("country_name")) if p) or "Ort unbekannt"
        when = f"{inc['event_date']:%d.%m.%Y}" if inc.get("event_date") else "Datum unbekannt"
        facts = [CATEGORY_DE.get(inc.get("category"), "?")]
        if inc.get("killed") is not None:
            facts.append(f"{inc['killed']} Tote")
        if inc.get("injured") is not None:
            facts.append(f"{inc['injured']} Verletzte")
        if inc.get("minors_involved"):
            facts.append("Minderjährige betroffen")
        lines.append(f"### {where} – {when}")
        lines.append(f"*{' · '.join(facts)}*")
        if inc.get("summary_de"):
            lines.append("")
            lines.append(inc["summary_de"])
        lines.append("")
        for s in sources.get(inc["id"], []):
            label = s.get("domain") or s["source"]
            lines.append(f"- [{label}]({s['url']})")
        lines.append("")
    lines.append("_Automatisch erstellt. Einträge „unbestätigt“ vor Verwendung prüfen._")
    return "\n".join(lines) + "\n"


def render_plain(md: str) -> str:
    """Signal kann kein Markdown – einfache Umwandlung in Klartext."""
    out = []
    for line in md.splitlines():
        line = line.lstrip("#").strip() if line.startswith("#") else line
        line = line.replace("*", "").replace("_", "")
        if line.startswith("- [") and "](" in line:
            label, url = line[3:].split("](", 1)
            line = f"- {label}: {url.rstrip(')')}"
        out.append(line)
    return "\n".join(out)


def send_signal(client: httpx.Client, url: str, number: str, recipients: list[str], text: str) -> None:
    resp = client.post(
        f"{url.rstrip('/')}/v2/send",
        json={"message": text, "number": number, "recipients": recipients},
        timeout=30,
    )
    resp.raise_for_status()


def run(conn, settings, client: httpx.Client) -> Path:
    now = datetime.now(timezone.utc)
    last = db.kv_get(conn, "last_digest_at")
    since = datetime.fromisoformat(last) if last else now - timedelta(days=1)
    incidents = db.incidents_since(conn, since)
    sources = {inc["id"]: db.incident_sources(conn, inc["id"]) for inc in incidents}
    md = render(incidents, sources, now)

    out_dir = Path(settings.output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"digest-{now:%Y-%m-%d}.md"
    path.write_text(md, encoding="utf-8")
    log.info("Digest: %d Vorfälle -> %s", len(incidents), path)

    if settings.signal_url and settings.signal_number and settings.signal_recipients and incidents:
        try:
            send_signal(client, settings.signal_url, settings.signal_number,
                        settings.signal_recipients, render_plain(md))
        except httpx.HTTPError as exc:
            log.error("Signal-Versand fehlgeschlagen: %s", exc)

    db.kv_set(conn, "last_digest_at", now.isoformat())
    db.kv_set(conn, "last_digest_date", now.strftime("%Y-%m-%d"))
    conn.commit()
    return path
