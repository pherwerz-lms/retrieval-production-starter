-- All tables of the service. ./shop reset runs this as shop_owner.
DROP TABLE IF EXISTS requests, answer_cache, links, mentions, things, chunks, steps, jobs, removed, documents, users, settings CASCADE;

CREATE TABLE settings (name text PRIMARY KEY, value text NOT NULL);
CREATE TABLE users (name text PRIMARY KEY, branch text NOT NULL, role text NOT NULL);

CREATE TABLE documents (
    id         text PRIMARY KEY,
    branch     text NOT NULL,
    kind       text NOT NULL,
    title      text NOT NULL,
    readers    text[] NOT NULL,         -- the roles that may read it
    changed    date NOT NULL,
    rev        int NOT NULL,            -- grows with every change in the file store
    series     text,                    -- the policy that this is a version of
    valid_from date,
    valid_to   date,                    -- the first day on which it is no longer in force
    hash       text NOT NULL,
    body       text NOT NULL
);

CREATE TABLE chunks (
    id        text PRIMARY KEY,
    doc       text NOT NULL REFERENCES documents ON DELETE CASCADE,
    branch    text NOT NULL,            -- copied from the document, because every search needs it
    position  int NOT NULL,
    heading   text NOT NULL,
    body      text NOT NULL,            -- what the model reads
    searched  text NOT NULL,            -- what is embedded and indexed
    words     tsvector GENERATED ALWAYS AS (to_tsvector('english', searched)) STORED,
    embedding vector(384) NOT NULL
);
CREATE INDEX chunks_doc ON chunks (doc);
CREATE INDEX chunks_words ON chunks USING gin (words);

-- One row for each document and stage: what was done last, and how it went.
CREATE TABLE steps (
    doc text NOT NULL, stage text NOT NULL, rev int NOT NULL, status text NOT NULL, detail text NOT NULL,
    at timestamptz NOT NULL DEFAULT now(), PRIMARY KEY (doc, stage)
);
CREATE TABLE removed (id text PRIMARY KEY, rev int NOT NULL, at timestamptz NOT NULL DEFAULT now());
CREATE TABLE jobs (
    id int GENERATED ALWAYS AS IDENTITY PRIMARY KEY, kind text NOT NULL, item jsonb NOT NULL, status text NOT NULL DEFAULT 'queued',
    attempts int NOT NULL DEFAULT 0, not_before timestamptz NOT NULL DEFAULT now(), error text
);

-- The graph: things, the chunks that mention them, and links between them. A link knows the chunk it was read from.
CREATE TABLE things (id int PRIMARY KEY, name text NOT NULL, kind text NOT NULL);
CREATE TABLE mentions (thing int NOT NULL REFERENCES things ON DELETE CASCADE, chunk text NOT NULL REFERENCES chunks ON DELETE CASCADE, PRIMARY KEY (thing, chunk));
CREATE TABLE links (
    source int NOT NULL REFERENCES things ON DELETE CASCADE, relation text NOT NULL, target int NOT NULL REFERENCES things ON DELETE CASCADE,
    chunk text NOT NULL REFERENCES chunks ON DELETE CASCADE, PRIMARY KEY (source, relation, target, chunk)
);

CREATE TABLE answer_cache (key text PRIMARY KEY, branch text NOT NULL, role text NOT NULL, docs text[] NOT NULL, reply jsonb NOT NULL, at timestamptz NOT NULL DEFAULT now());
CREATE TABLE requests (id int GENERATED ALWAYS AS IDENTITY PRIMARY KEY, at timestamptz NOT NULL DEFAULT now(), record jsonb NOT NULL);

GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO shop_worker;
GRANT SELECT ON settings, users, documents, chunks, things, mentions, links TO shop_app;
GRANT SELECT, INSERT, DELETE ON answer_cache TO shop_app;
GRANT INSERT ON requests, jobs TO shop_app;
GRANT SELECT (id, kind, status, attempts, error) ON jobs TO shop_app;
