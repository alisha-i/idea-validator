-- Knowledge base schema (M6 / M6i / M7). Applied idempotently by kbcore.db.migrate(); version recorded in kb_meta.
CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS kb_meta (key text PRIMARY KEY, value text NOT NULL);

-- raw records as fetched by the scouts (through M5), before normalisation
CREATE TABLE IF NOT EXISTS raw_items (
  id           bigserial PRIMARY KEY,
  source       text NOT NULL,              -- hackernews | github | reddit | producthunt
  kind         text NOT NULL,              -- story | repo | issue | post | launch
  external_id  text NOT NULL,
  payload      jsonb NOT NULL,
  fetched_at   timestamptz NOT NULL DEFAULT now(),
  ingested_at  timestamptz,
  UNIQUE (source, kind, external_id)
);
CREATE INDEX IF NOT EXISTS raw_items_pending ON raw_items (ingested_at) WHERE ingested_at IS NULL;

CREATE TABLE IF NOT EXISTS cards (
  id            text PRIMARY KEY,           -- card_<hex>
  name          text NOT NULL,
  summary       text NOT NULL DEFAULT '',
  problem       text NOT NULL DEFAULT '',
  customer      text NOT NULL DEFAULT '',
  niche_tags    text[] NOT NULL DEFAULT '{}',
  stage         text NOT NULL DEFAULT 'unknown',
  funding_usd   double precision,
  source        text NOT NULL,              -- first platform the card was seen on
  url           text NOT NULL,
  canonical_url text NOT NULL,
  published_at  date,
  fetched_at    date NOT NULL DEFAULT current_date,
  text          text NOT NULL DEFAULT '',
  signals       jsonb NOT NULL DEFAULT '{}',  -- points, stars, comments, votes…
  content_hash  text NOT NULL,
  created_at    timestamptz NOT NULL DEFAULT now(),
  updated_at    timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX IF NOT EXISTS cards_canonical_url ON cards (canonical_url);
CREATE INDEX IF NOT EXISTS cards_niches ON cards USING gin (niche_tags);
CREATE INDEX IF NOT EXISTS cards_published ON cards (published_at);

-- every platform a card was seen on (evidence independence = distinct platforms / sources)
CREATE TABLE IF NOT EXISTS card_sources (
  card_id     text NOT NULL REFERENCES cards(id) ON DELETE CASCADE,
  platform    text NOT NULL,
  url         text NOT NULL,
  external_id text NOT NULL,
  fetched_at  timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (card_id, platform, external_id)
);

CREATE TABLE IF NOT EXISTS chunks (
  chunk_id   text PRIMARY KEY,               -- card_<hex>#c<idx>  (= evidence id)
  card_id    text NOT NULL REFERENCES cards(id) ON DELETE CASCADE,
  idx        int  NOT NULL,
  platform   text NOT NULL,                  -- where this piece of text came from (evidence source)
  text       text NOT NULL,
  embedding  vector(384) NOT NULL,
  embedder   text NOT NULL,
  date       date,
  tsv        tsvector GENERATED ALWAYS AS (to_tsvector('english', text)) STORED
);
CREATE INDEX IF NOT EXISTS chunks_card ON chunks (card_id);
CREATE INDEX IF NOT EXISTS chunks_tsv ON chunks USING gin (tsv);
CREATE INDEX IF NOT EXISTS chunks_vec ON chunks USING hnsw (embedding vector_cosine_ops);

CREATE TABLE IF NOT EXISTS ingestion_runs (
  run_id     text PRIMARY KEY,
  source     text NOT NULL,
  started_at timestamptz NOT NULL DEFAULT now(),
  finished_at timestamptz,
  seen       int NOT NULL DEFAULT 0,
  added      int NOT NULL DEFAULT 0,
  updated    int NOT NULL DEFAULT 0,
  merged     int NOT NULL DEFAULT 0,     -- same product seen on another platform → extra card_source
  dropped    int NOT NULL DEFAULT 0,     -- invalid / too thin
  notes      jsonb NOT NULL DEFAULT '{}'
);

-- filled by M7 (niche & trend analyst)
CREATE TABLE IF NOT EXISTS niches (
  id          text PRIMARY KEY,
  name        text NOT NULL,
  size        int  NOT NULL DEFAULT 0,
  trend_slope double precision NOT NULL DEFAULT 0,
  status      text NOT NULL DEFAULT 'flat',   -- rising | flat | saturated
  keywords    text[] NOT NULL DEFAULT '{}',
  updated_at  timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS niche_stats (
  niche_id text NOT NULL REFERENCES niches(id) ON DELETE CASCADE,
  month    date NOT NULL,
  launches int NOT NULL DEFAULT 0,
  mentions int NOT NULL DEFAULT 0,
  PRIMARY KEY (niche_id, month)
);
ALTER TABLE niches ADD COLUMN IF NOT EXISTS description text NOT NULL DEFAULT '';
ALTER TABLE niches ADD COLUMN IF NOT EXISTS centroid vector(384);
ALTER TABLE niches ADD COLUMN IF NOT EXISTS growth double precision NOT NULL DEFAULT 0;   -- recent vs earlier activity
ALTER TABLE niches ADD COLUMN IF NOT EXISTS competition double precision NOT NULL DEFAULT 0; -- share of mature products
ALTER TABLE niches ADD COLUMN IF NOT EXISTS named_by text NOT NULL DEFAULT 'terms';
ALTER TABLE cards ADD COLUMN IF NOT EXISTS niche_id text;
CREATE INDEX IF NOT EXISTS cards_niche_id ON cards (niche_id);

CREATE TABLE IF NOT EXISTS gaps (
  id          text PRIMARY KEY,
  niche_id    text REFERENCES niches(id) ON DELETE CASCADE,
  title       text NOT NULL,
  evidence_ids text[] NOT NULL DEFAULT '{}',
  strength    double precision NOT NULL DEFAULT 0,
  updated_at  timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE gaps ADD COLUMN IF NOT EXISTS mentions int NOT NULL DEFAULT 0;
ALTER TABLE gaps ADD COLUMN IF NOT EXISTS products text[] NOT NULL DEFAULT '{}';
