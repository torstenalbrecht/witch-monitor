-- Vorfälle (dedupliziert, eine Zeile pro Ereignis)
CREATE TABLE IF NOT EXISTS incidents (
    id              BIGSERIAL PRIMARY KEY,
    country_code    TEXT,                 -- ISO 3166-1 alpha-2
    country_name    TEXT,
    location        TEXT,
    event_date      DATE,
    category        TEXT,                 -- killing | attack | banishment | accusation | other
    killed          INT,
    injured         INT,
    minors_involved BOOLEAN,
    summary_de      TEXT,
    news_items      INT NOT NULL DEFAULT 0,
    news_domains    INT NOT NULL DEFAULT 0,
    social_items    INT NOT NULL DEFAULT 0,
    -- unbestaetigt = nur Social Media | gemeldet = 1 Medium | mehrfach = >=2 Medien
    status          TEXT NOT NULL DEFAULT 'unbestaetigt',
    first_seen      TIMESTAMPTZ NOT NULL DEFAULT now(),
    last_seen       TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS incidents_country_idx ON incidents (country_code, last_seen DESC);

-- Rohtreffer aus allen Quellen
CREATE TABLE IF NOT EXISTS items (
    id             BIGSERIAL PRIMARY KEY,
    source         TEXT NOT NULL,          -- gdelt | gnews | x
    external_id    TEXT NOT NULL,
    url            TEXT NOT NULL,
    title          TEXT,
    body           TEXT,                   -- wird nach BODY_RETENTION_DAYS gelöscht
    lang           TEXT,
    domain         TEXT,
    published_at   TIMESTAMPTZ,
    fetched_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    query_label    TEXT,
    status         TEXT NOT NULL DEFAULT 'new',   -- new | relevant | irrelevant | error
    classification JSONB,
    incident_id    BIGINT REFERENCES incidents(id) ON DELETE SET NULL,
    UNIQUE (source, external_id)
);
CREATE INDEX IF NOT EXISTS items_status_idx   ON items (status);
CREATE INDEX IF NOT EXISTS items_incident_idx ON items (incident_id);

-- Einfacher Key-Value-Speicher (since_id je X-Query, letzter Digest …)
CREATE TABLE IF NOT EXISTS kv_state (
    key        TEXT PRIMARY KEY,
    value      TEXT NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Verbrauch der X-API je Monat (YYYY-MM)
CREATE TABLE IF NOT EXISTS x_usage (
    month      TEXT PRIMARY KEY,
    post_reads INT NOT NULL DEFAULT 0
);
