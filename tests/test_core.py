from datetime import date, datetime, timedelta, timezone

from witch_monitor import dedupe
from witch_monitor.classify import normalize
from witch_monitor.digest import render, render_plain
from witch_monitor.models import Classification
from witch_monitor.sources import gdelt, gnews, xapi

NOW = datetime(2026, 11, 10, 12, tzinfo=timezone.utc)


def cls(**kw):
    base = dict(is_incident=True, confidence=0.9, category="killing", country_code="NG",
                country_name="Nigeria", location="Kano State", event_date=date(2026, 11, 8),
                killed=1, injured=None, minors_involved=False,
                summary_de="Eine Frau wurde in Kano nach Hexerei-Vorwürfen von einer Menge getötet.")
    base.update(kw)
    return Classification(**base)


def inc(**kw):
    base = dict(id=1, country_code="NG", location="Kano", event_date=date(2026, 11, 7),
                first_seen=NOW - timedelta(days=1),
                summary_de="Frau in Kano wegen angeblicher Hexerei von Mob getötet.")
    base.update(kw)
    return base


# --- dedupe ---

def test_same_incident_matches():
    assert dedupe.best_match(cls(), [inc()], NOW) == 1


def test_other_country_never_matches():
    assert dedupe.best_match(cls(country_code="GH"), [inc()], NOW) is None


def test_date_too_far_apart():
    assert dedupe.best_match(cls(event_date=date(2026, 10, 1)), [inc()], NOW) is None


def test_different_location_same_country():
    assert dedupe.best_match(cls(location="Lagos"), [inc()], NOW) is None


def test_no_location_needs_similar_summary():
    assert dedupe.best_match(cls(location=None), [inc(location=None)], NOW) == 1
    other = cls(location=None, summary_de="Zwei Männer in einem Dorf vertrieben, Häuser angezündet.")
    assert dedupe.best_match(other, [inc(location=None)], NOW) is None


# --- normalize ---

def test_normalize_sentinels():
    c = normalize({
        "is_incident": True, "confidence": 1.4, "category": "bogus", "country_code": "ke",
        "country_name": "", "location": " ", "event_date": "2026-11-31", "killed": -1,
        "injured": "3", "minors_involved": "yes", "summary_de": " x ",
    })
    assert c.confidence == 1.0
    assert c.category == "other"
    assert c.country_code == "KE"
    assert c.country_name is None and c.location is None
    assert c.event_date is None
    assert c.killed is None and c.injured == 3
    assert c.minors_involved is True
    assert c.summary_de == "x"


# --- Parser ---

def test_parse_gdelt():
    data = {"articles": [
        {"url": "https://example.ng/a", "title": "Mob lynches woman", "seendate": "20261110T081500Z",
         "domain": "example.ng", "language": "English"},
        {"title": "ohne url"},
    ]}
    items = gdelt.parse(data, "gdelt:en")
    assert len(items) == 1
    assert items[0].published_at == datetime(2026, 11, 10, 8, 15, tzinfo=timezone.utc)
    assert items[0].external_id == gdelt.parse(data, "x")[0].external_id


RSS = """<?xml version="1.0"?><rss version="2.0"><channel><title>t</title>
<item><title>Mob burns suspected witch - Daily Nation</title>
<link>https://news.google.com/rss/articles/abc</link><guid>abc</guid>
<pubDate>Mon, 09 Nov 2026 10:00:00 GMT</pubDate>
<description>&lt;a href="x"&gt;Mob burns&lt;/a&gt; suspected witch</description>
<source url="https://nation.africa">Daily Nation</source></item>
</channel></rss>"""


def test_parse_gnews():
    items = gnews.parse(RSS, "gnews:en:0", "en")
    assert len(items) == 1
    it = items[0]
    assert it.domain == "nation.africa"
    assert it.body == "Mob burns  suspected witch"
    assert it.published_at.day == 9


def test_parse_x():
    data = {"data": [{"id": "123", "text": "hello", "lang": "en", "author_id": "u1",
                      "created_at": "2026-11-10T07:00:00.000Z"}],
            "includes": {"users": [{"id": "u1", "username": "reporter"}]},
            "meta": {"newest_id": "123"}}
    items = xapi.parse(data, "x:en")
    assert items[0].url == "https://x.com/reporter/status/123"


def test_triggered_query_respects_length():
    base = "a" * 480
    q = xapi.build_triggered_query(base, ["Kano", "Nigeria", "Some Very Long Place Name"])
    assert len(q) <= xapi.MAX_QUERY_LEN
    assert "Kano" in q
    assert xapi.build_triggered_query("a" * 510, ["Kano"]) is None


# --- Digest ---

def test_render_digest():
    incidents = [
        {"id": 1, "status": "gemeldet", "location": "Kano", "country_name": "Nigeria",
         "event_date": date(2026, 11, 8), "category": "killing", "killed": 1, "injured": None,
         "minors_involved": False, "summary_de": "Test."},
        {"id": 2, "status": "unbestaetigt", "location": None, "country_name": "Kenya",
         "event_date": None, "category": "attack", "killed": None, "injured": 2,
         "minors_involved": True, "summary_de": "Test 2."},
    ]
    sources = {1: [{"source": "gnews", "url": "https://a", "domain": "a.ng"}], 2: []}
    md = render(incidents, sources, NOW)
    assert "## Ein Medium" in md and "## Nur Social Media" in md
    assert "Kano, Nigeria – 08.11.2026" in md
    assert "Minderjährige betroffen" in md
    plain = render_plain(md)
    assert "- a.ng: https://a" in plain
    assert "#" not in plain
