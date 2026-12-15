[English](README.md) · **Deutsch**

# witch-monitor – Monitor für Hexerei-Anschuldigungen in Afrika

Sammelt Meldungen über Menschen, die in Afrika der Hexerei beschuldigt und deshalb
angegriffen, getötet, verbrannt oder vertrieben werden. Fasst Duplikate zu Vorfällen
zusammen und schickt ein tägliches Digest.

```
GDELT ─┐
GNews ─┼─► items ─► Ollama (Klassifikation + Extraktion) ─► incidents ─► Digest (.md / Signal)
X-API ─┘   (optional, Budget-Limit, bevorzugt "triggered")
```

## Quellen

| Quelle | Kosten | Rolle |
|---|---|---|
| GDELT DOC 2.0 | kostenlos | Basis, weltweite Online-Medien, Titel |
| Google-News-RSS | kostenlos | Basis, afrikanische Editionen EN/FR/PT/SW |
| X-API v2 Recent Search | 0,005 $/Post, Pay-per-use | optional, frühe Hinweise und Augenzeugen |

**X-Modi** (`X_MODE`):
- `off`: kein X
- `triggered` (empfohlen): X wird nur abgefragt, wenn News/GDELT in den letzten 48 h einen
  Vorfall gemeldet haben. Die Suchanfrage wird um diese Orte/Länder ergänzt. Das ist günstig und zielgenau.
- `always`: Basisabfragen jede Runde, mit `since_id`

Das Monatsbudget (`X_MONTHLY_BUDGET_USD`) wird in der Tabelle `x_usage` mitgezählt.
Ist es erreicht, stoppt X bis Monatsende. Zusätzlich solltest du in der X Developer Console ein
Ausgabenlimit setzen.

## Status eines Vorfalls

| Status | Bedeutung |
|---|---|
| `mehrfach` | ≥ 2 verschiedene Medien-Domains |
| `gemeldet` | 1 Medium |
| `unbestaetigt` | nur Social Media, vor Verwendung prüfen |

## Start

```bash
cp .env.example .env              # Passwörter, OLLAMA_URL, ggf. X-Token, Signal eintragen
ollama pull qwen2.5:7b-instruct   # auf dem Ollama-Host
podman compose up -d --build      # oder docker compose
podman compose logs -f monitor
```

Mit Signal-Container:
```bash
podman compose --profile signal up -d
# einmalig koppeln: http://localhost:8080/v1/qrcodelink?device_name=witch-monitor
```

Lokal ohne Container:
```bash
pip install -e '.[dev]'
export $(grep -v '^#' .env | xargs)
python -m witch_monitor.run init-db
python -m witch_monitor.run collect -v
python -m witch_monitor.run classify -v
python -m witch_monitor.run digest
pytest
```

## Befehle

| Befehl | Was |
|---|---|
| `init-db` | Schema anlegen (idempotent) |
| `collect` | alle Quellen abfragen, neue Items speichern |
| `classify` | offene Items per Ollama prüfen und Vorfällen zuordnen |
| `digest` | Digest seit letztem Lauf nach `output/` schreiben und per Signal senden |
| `purge` | alte Volltexte löschen, irrelevante Items entfernen |
| `once` | collect, classify und digest (falls fällig) |
| `loop` | `once` alle `COLLECT_INTERVAL_MIN` Minuten (Standard im Container) |

## Suchbegriffe anpassen

`config/keywords.yaml`: je Sprache eine GDELT-Query, Google-News-Queries mit Editionen
und eine X-Query. Die Begriffe sind bewusst breit gehalten. Das LLM filtert Filme, Religion,
Satire usw. heraus. Abgelehnte Treffer stehen mit Begründung in `items.classification`.
Damit lässt sich prüfen, ob Begriffe zu viel Rauschen erzeugen.

Nützliche Abfragen:
```sql
-- Was das LLM verworfen hat
SELECT title, body, classification->>'summary_de' FROM items WHERE status='irrelevant' ORDER BY fetched_at DESC LIMIT 50;
-- Trefferquote je Query
SELECT query_label, count(*) FILTER (WHERE status='relevant') AS rel, count(*) FROM items GROUP BY 1 ORDER BY 2 DESC;
-- X-Verbrauch
SELECT month, post_reads, post_reads * 0.005 AS usd FROM x_usage;
```

## Datenschutz und Opferschutz

- Es werden **keine Medien** (Bilder/Videos) geladen oder gespeichert, nur Links und Text.
- Das LLM ist angewiesen, in Zusammenfassungen **keine Opfernamen** und keine grausamen Details
  zu nennen.
- Volltexte werden nach `BODY_RETENTION_DAYS` gelöscht. Danach bleiben nur Link und Metadaten.
- Vor einer Veröffentlichung von Einträgen: Namen, Bilder und Ortsangaben auf Dörfer-Ebene
  prüfen, besonders wenn Minderjährige betroffen sind.

## Offene Punkte / Ideen

- Volltext der News-Artikel holen (trafilatura), um die Extraktion zu verbessern. Das bringt mehr
  Genauigkeit, braucht aber auch mehr Speicher und Pflege.
- Swahili-Abdeckung prüfen: GDELT und Google News liefern dort evtl. wenig.
- Weitere Sprachen: Hausa, Amharisch, Lingala, Chichewa.
- Export als CSV/JSON für Crisis in Data.
- Kleine Review-Oberfläche (FastAPI + HTMX), um Vorfälle manuell zu bestätigen oder zusammenzuführen.
