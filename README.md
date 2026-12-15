**English** · [Deutsch](README.de.md)

# witch-monitor – monitor for witchcraft accusations in Africa

Collects reports about people in Africa who are accused of witchcraft and are therefore
attacked, killed, burned or driven out. Merges duplicates into incidents
and sends a daily digest.

```
GDELT ─┐
GNews ─┼─► items ─► Ollama (classification + extraction) ─► incidents ─► digest (.md / Signal)
X API ─┘   (optional, budget limit, "triggered" preferred)
```

## Sources

| Source | Cost | Role |
|---|---|---|
| GDELT DOC 2.0 | free | baseline, worldwide online media, headlines |
| Google News RSS | free | baseline, African editions EN/FR/PT/SW |
| X API v2 Recent Search | $0.005/post, pay-per-use | optional, early hints and eyewitnesses |

**X modes** (`X_MODE`):
- `off`: no X
- `triggered` (recommended): X is only queried if news/GDELT reported an incident in the last 48 h.
  The search query is extended with those places/countries. That's cheap and targeted.
- `always`: baseline queries every round, with `since_id`

The monthly budget (`X_MONTHLY_BUDGET_USD`) is tracked in the `x_usage` table.
Once it's reached, X stops until the end of the month. You should also set a
spending limit in the X Developer Console.

## Incident status

The status values are German identifiers:

| Status | Meaning |
|---|---|
| `mehrfach` | ≥ 2 different media domains |
| `gemeldet` | 1 outlet |
| `unbestaetigt` | social media only, verify before use |

## Running

```bash
cp .env.example .env              # enter passwords, OLLAMA_URL, X token and Signal if needed
ollama pull qwen2.5:7b-instruct   # on the Ollama host
podman compose up -d --build      # or docker compose
podman compose logs -f monitor
```

With the Signal container:
```bash
podman compose --profile signal up -d
# pair once: http://localhost:8080/v1/qrcodelink?device_name=witch-monitor
```

Locally without containers:
```bash
pip install -e '.[dev]'
export $(grep -v '^#' .env | xargs)
python -m witch_monitor.run init-db
python -m witch_monitor.run collect -v
python -m witch_monitor.run classify -v
python -m witch_monitor.run digest
pytest
```

## Commands

| Command | What |
|---|---|
| `init-db` | create the schema (idempotent) |
| `collect` | query all sources, store new items |
| `classify` | check open items via Ollama and assign them to incidents |
| `digest` | write the digest since the last run to `output/` and send it via Signal |
| `purge` | delete old full texts, remove irrelevant items |
| `once` | collect, classify and digest (if due) |
| `loop` | `once` every `COLLECT_INTERVAL_MIN` minutes (default in the container) |

## Adjusting search terms

`config/keywords.yaml`: per language a GDELT query, Google News queries with editions
and an X query. The terms are deliberately broad. The LLM filters out films, religion,
satire etc. Rejected hits are stored with a reason in `items.classification`.
That lets you check whether terms produce too much noise.

Useful queries:
```sql
-- What the LLM discarded
SELECT title, body, classification->>'summary_de' FROM items WHERE status='irrelevant' ORDER BY fetched_at DESC LIMIT 50;
-- Hit rate per query
SELECT query_label, count(*) FILTER (WHERE status='relevant') AS rel, count(*) FROM items GROUP BY 1 ORDER BY 2 DESC;
-- X usage
SELECT month, post_reads, post_reads * 0.005 AS usd FROM x_usage;
```

## Privacy and protection of victims

- **No media** (images/videos) are downloaded or stored, only links and text.
- The LLM is instructed not to name **victims** in summaries and not to include gruesome details.
- Full texts are deleted after `BODY_RETENTION_DAYS`. After that only the link and metadata remain.
- Before publishing entries: check names, images and village-level location details,
  especially when minors are involved.

## Open points / ideas

- Fetch the full text of news articles (trafilatura) to improve extraction. That brings more
  accuracy but also needs more storage and maintenance.
- Check Swahili coverage: GDELT and Google News may deliver little there.
- More languages: Hausa, Amharic, Lingala, Chichewa.
- Export as CSV/JSON for Crisis in Data.
- A small review UI (FastAPI + HTMX) to confirm or merge incidents manually.
