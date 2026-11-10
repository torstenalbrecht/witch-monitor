"""CLI: python -m witch_monitor.run {init-db|collect|classify|digest|purge|once|loop}"""
from __future__ import annotations

import argparse
import logging
import time
from datetime import datetime, timezone

import httpx

from . import db, dedupe, digest
from .classify import classify
from .config import Settings, load_keywords
from .models import RawItem
from .sources import gdelt, gnews, xapi

log = logging.getLogger("witch_monitor")
USER_AGENT = "witch-monitor/0.1 (humanitarian monitoring)"


# --- Sammeln -----------------------------------------------------------------

def collect_news(client: httpx.Client, settings: Settings, keywords: dict) -> list[RawItem]:
    items: list[RawItem] = []
    for lang, cfg in keywords["languages"].items():
        if q := cfg.get("gdelt"):
            items += gdelt.fetch(client, q, f"gdelt:{lang}", settings.lookback_hours)
        g = cfg.get("gnews") or {}
        for qi, q in enumerate(g.get("queries", [])):
            for ed in g.get("editions", []):
                items += gnews.fetch(client, q, ed, f"gnews:{lang}:{qi}", lang)
    return items


def collect_x(conn, client: httpx.Client, settings: Settings, keywords: dict) -> list[RawItem]:
    if settings.x_mode == "off":
        return []
    places = db.recent_news_places(conn) if settings.x_mode == "triggered" else []
    if settings.x_mode == "triggered" and not places:
        log.info("X: keine aktuellen News-Vorfälle – keine Abfrage")
        return []

    items: list[RawItem] = []
    for lang, cfg in keywords["languages"].items():
        base = cfg.get("x")
        if not base:
            continue
        remaining = settings.x_post_budget - db.x_reads_this_month(conn)
        if remaining < 10:
            log.warning("X: Monatsbudget erschöpft (%s $)", settings.x_monthly_budget_usd)
            break
        query = xapi.build_triggered_query(base, places) if places else base
        if not query:
            continue
        label = f"x:{lang}:{settings.x_mode}"
        # since_id nur im Modus 'always' – im Triggermodus ändert sich die Query laufend
        since_key = f"x_since:{label}"
        since_id = db.kv_get(conn, since_key) if settings.x_mode == "always" else None
        got, newest = xapi.fetch(client, settings.x_bearer_token, query, label,
                                 min(settings.x_max_results, remaining), since_id)
        db.add_x_reads(conn, len(got))
        if newest and settings.x_mode == "always":
            db.kv_set(conn, since_key, newest)
            conn.commit()
        items += got
    return items


def cmd_collect(conn, client, settings) -> None:
    keywords = load_keywords(settings.keywords_file)
    news = collect_news(client, settings, keywords)
    n_news = db.insert_items(conn, news)
    x_items = collect_x(conn, client, settings, keywords)
    n_x = db.insert_items(conn, x_items)
    log.info("Gesammelt: %d News (%d neu), %d X (%d neu)", len(news), n_news, len(x_items), n_x)


# --- Klassifizieren ------------------------------------------------------------

def cmd_classify(conn, client, settings, limit: int = 200) -> None:
    pending = db.pending_items(conn, limit)
    relevant = 0
    for item in pending:
        try:
            c = classify(client, settings.ollama_url, settings.ollama_model, item)
        except Exception as exc:  # Ollama-Fehler, kaputtes JSON …
            log.warning("Klassifikation item %s fehlgeschlagen: %s", item["id"], exc)
            db.mark_item(conn, item["id"], "error")
            conn.commit()
            continue

        if not (c.is_incident and c.confidence >= settings.min_confidence):
            db.mark_item(conn, item["id"], "irrelevant", c)
            conn.commit()
            continue

        candidates = db.candidate_incidents(conn, c.country_code)
        incident_id = dedupe.best_match(c, candidates)
        if incident_id:
            db.merge_into_incident(conn, incident_id, c)
        else:
            incident_id = db.create_incident(conn, c)
        db.mark_item(conn, item["id"], "relevant", c, incident_id)
        db.refresh_incident_counts(conn, incident_id)
        conn.commit()
        relevant += 1
    log.info("Klassifiziert: %d, davon relevant: %d", len(pending), relevant)


# --- Schleife ------------------------------------------------------------------

def digest_due(conn, settings) -> bool:
    now = datetime.now()  # lokale Zeit des Containers (TZ setzen!)
    return now.hour >= settings.digest_hour and db.kv_get(conn, "last_digest_date") != now.strftime("%Y-%m-%d")


def run_once(settings) -> None:
    with db.connect(settings.database_url) as conn, httpx.Client(headers={"User-Agent": USER_AGENT}) as client:
        cmd_collect(conn, client, settings)
        cmd_classify(conn, client, settings)
        if digest_due(conn, settings):
            digest.run(conn, settings, client)
            db.purge(conn, settings.body_retention_days)


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(prog="witch-monitor")
    p.add_argument("command", choices=["init-db", "collect", "classify", "digest", "purge", "once", "loop"])
    p.add_argument("-v", "--verbose", action="store_true")
    args = p.parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    settings = Settings.from_env()

    if args.command == "loop":
        with db.connect(settings.database_url) as conn:
            db.init_db(conn)
        while True:
            try:
                run_once(settings)
            except Exception:
                log.exception("Durchlauf fehlgeschlagen")
            time.sleep(settings.collect_interval_min * 60)

    if args.command == "once":
        run_once(settings)
        return

    with db.connect(settings.database_url) as conn, httpx.Client(headers={"User-Agent": USER_AGENT}) as client:
        if args.command == "init-db":
            db.init_db(conn)
            log.info("Schema angelegt")
        elif args.command == "collect":
            cmd_collect(conn, client, settings)
        elif args.command == "classify":
            cmd_classify(conn, client, settings)
        elif args.command == "digest":
            print(digest.run(conn, settings, client))
        elif args.command == "purge":
            bodies, deleted = db.purge(conn, settings.body_retention_days)
            log.info("Purge: %d Texte entfernt, %d irrelevante Items gelöscht", bodies, deleted)


if __name__ == "__main__":
    main()
