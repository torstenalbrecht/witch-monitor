from __future__ import annotations

import json
from contextlib import contextmanager
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

from .models import NEWS_SOURCES, Classification, RawItem

def _schema_path() -> Path:
    # Quellbaum (Entwicklung) oder Arbeitsverzeichnis (Container, pip install .)
    for p in (Path(__file__).resolve().parent.parent / "sql" / "schema.sql",
              Path.cwd() / "sql" / "schema.sql"):
        if p.exists():
            return p
    raise FileNotFoundError("sql/schema.sql nicht gefunden")


@contextmanager
def connect(url: str):
    with psycopg.connect(url, row_factory=dict_row) as conn:
        yield conn


def init_db(conn) -> None:
    conn.execute(_schema_path().read_text(encoding="utf-8"))
    conn.commit()


# --- Key-Value ---------------------------------------------------------------

def kv_get(conn, key: str) -> str | None:
    row = conn.execute("SELECT value FROM kv_state WHERE key = %s", (key,)).fetchone()
    return row["value"] if row else None


def kv_set(conn, key: str, value: str) -> None:
    conn.execute(
        """INSERT INTO kv_state (key, value) VALUES (%s, %s)
           ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_at = now()""",
        (key, value),
    )


# --- Items -------------------------------------------------------------------

def insert_items(conn, items: list[RawItem]) -> int:
    new = 0
    for it in items:
        row = conn.execute(
            """INSERT INTO items (source, external_id, url, title, body, lang, domain, published_at, query_label)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
               ON CONFLICT (source, external_id) DO NOTHING
               RETURNING id""",
            (it.source, it.external_id, it.url, it.title, it.body, it.lang, it.domain,
             it.published_at, it.query_label),
        ).fetchone()
        if row:
            new += 1
    conn.commit()
    return new


def pending_items(conn, limit: int = 200) -> list[dict]:
    return conn.execute(
        "SELECT * FROM items WHERE status = 'new' ORDER BY fetched_at LIMIT %s", (limit,)
    ).fetchall()


def mark_item(conn, item_id: int, status: str, cls: Classification | None = None,
              incident_id: int | None = None) -> None:
    payload = json.dumps(asdict(cls), default=str) if cls else None
    conn.execute(
        "UPDATE items SET status = %s, classification = %s, incident_id = %s WHERE id = %s",
        (status, payload, incident_id, item_id),
    )


# --- Incidents ---------------------------------------------------------------

def candidate_incidents(conn, country_code: str | None, days: int = 30) -> list[dict]:
    if country_code:
        return conn.execute(
            """SELECT * FROM incidents
               WHERE country_code = %s AND last_seen > now() - make_interval(days => %s)""",
            (country_code, days),
        ).fetchall()
    return conn.execute(
        """SELECT * FROM incidents
           WHERE country_code IS NULL AND last_seen > now() - make_interval(days => %s)""",
        (days,),
    ).fetchall()


def create_incident(conn, c: Classification) -> int:
    row = conn.execute(
        """INSERT INTO incidents (country_code, country_name, location, event_date, category,
                                  killed, injured, minors_involved, summary_de)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
        (c.country_code, c.country_name, c.location, c.event_date, c.category,
         c.killed, c.injured, c.minors_involved, c.summary_de),
    ).fetchone()
    return row["id"]


def merge_into_incident(conn, incident_id: int, c: Classification) -> None:
    """Füllt Lücken; Opferzahlen werden auf den Höchstwert gesetzt."""
    conn.execute(
        """UPDATE incidents SET
             country_name    = COALESCE(country_name, %s),
             location        = COALESCE(location, %s),
             event_date      = COALESCE(event_date, %s),
             killed          = GREATEST(killed, %s),
             injured         = GREATEST(injured, %s),
             minors_involved = COALESCE(minors_involved, %s),
             last_seen       = now()
           WHERE id = %s""",
        (c.country_name, c.location, c.event_date, c.killed, c.injured,
         c.minors_involved, incident_id),
    )


def refresh_incident_counts(conn, incident_id: int) -> None:
    news = tuple(NEWS_SOURCES)
    conn.execute(
        """UPDATE incidents i SET
             news_items   = s.news_items,
             news_domains = s.news_domains,
             social_items = s.social_items,
             status = CASE WHEN s.news_domains >= 2 THEN 'mehrfach'
                           WHEN s.news_items  >= 1 THEN 'gemeldet'
                           ELSE 'unbestaetigt' END
           FROM (
             SELECT count(*) FILTER (WHERE source = ANY(%s))                  AS news_items,
                    count(DISTINCT domain) FILTER (WHERE source = ANY(%s))    AS news_domains,
                    count(*) FILTER (WHERE NOT source = ANY(%s))              AS social_items
             FROM items WHERE incident_id = %s
           ) s
           WHERE i.id = %s""",
        (list(news), list(news), list(news), incident_id, incident_id),
    )


def recent_news_places(conn, hours: int = 48) -> list[str]:
    """Orte/Länder aus News-bestätigten Vorfällen – Grundlage für X im Modus 'triggered'."""
    rows = conn.execute(
        """SELECT location, country_name FROM incidents
           WHERE news_items > 0 AND last_seen > now() - make_interval(hours => %s)
           ORDER BY last_seen DESC""",
        (hours,),
    ).fetchall()
    places: list[str] = []
    for r in rows:
        for p in (r["location"], r["country_name"]):
            if p and p not in places:
                places.append(p)
    return places


def incidents_since(conn, since: datetime) -> list[dict]:
    return conn.execute(
        """SELECT * FROM incidents WHERE last_seen > %s
           ORDER BY CASE status WHEN 'mehrfach' THEN 0 WHEN 'gemeldet' THEN 1 ELSE 2 END,
                    last_seen DESC""",
        (since,),
    ).fetchall()


def incident_sources(conn, incident_id: int, limit: int = 5) -> list[dict]:
    return conn.execute(
        """SELECT source, url, domain, title FROM items WHERE incident_id = %s
           ORDER BY CASE WHEN source = 'x' THEN 1 ELSE 0 END, published_at DESC NULLS LAST
           LIMIT %s""",
        (incident_id, limit),
    ).fetchall()


# --- X-Budget ----------------------------------------------------------------

def _month() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m")


def x_reads_this_month(conn) -> int:
    row = conn.execute("SELECT post_reads FROM x_usage WHERE month = %s", (_month(),)).fetchone()
    return row["post_reads"] if row else 0


def add_x_reads(conn, n: int) -> None:
    conn.execute(
        """INSERT INTO x_usage (month, post_reads) VALUES (%s, %s)
           ON CONFLICT (month) DO UPDATE SET post_reads = x_usage.post_reads + EXCLUDED.post_reads""",
        (_month(), n),
    )
    conn.commit()


# --- Datenschutz -------------------------------------------------------------

def purge(conn, retention_days: int) -> tuple[int, int]:
    bodies = conn.execute(
        """UPDATE items SET body = NULL
           WHERE body IS NOT NULL AND fetched_at < now() - make_interval(days => %s)""",
        (retention_days,),
    ).rowcount
    # Irrelevante Treffer komplett löschen (GDELT/News schauen nur wenige Tage zurück,
    # werden also nicht erneut geholt; X arbeitet mit since_id)
    deleted = conn.execute(
        """DELETE FROM items
           WHERE status = 'irrelevant' AND fetched_at < now() - make_interval(days => %s)""",
        (retention_days,),
    ).rowcount
    conn.commit()
    return bodies, deleted
