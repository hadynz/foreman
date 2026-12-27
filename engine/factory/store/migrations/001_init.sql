-- Milestone 1: who owns this install, who is signed in, and the Engine's own log.
-- Times are UTC text, "2026-12-20T09:15:00Z".

-- The one-time code a fresh install prints. Only its hash is kept. There is at most one row.
CREATE TABLE setup_code (
  id           INTEGER PRIMARY KEY CHECK (id = 1),
  code_hash    TEXT    NOT NULL,
  created_at   TEXT    NOT NULL,
  failed_tries INTEGER NOT NULL DEFAULT 0,
  used_at      TEXT
) STRICT;

CREATE TABLE owners (
  id            INTEGER PRIMARY KEY,
  name          TEXT NOT NULL UNIQUE COLLATE NOCASE,
  password_hash TEXT NOT NULL,
  created_at    TEXT NOT NULL
) STRICT;

-- A signed-in browser. Only the token's hash is kept.
CREATE TABLE sign_ins (
  token_hash TEXT PRIMARY KEY,
  owner_id   INTEGER NOT NULL REFERENCES owners (id) ON DELETE CASCADE,
  created_at TEXT NOT NULL,
  expires_at TEXT NOT NULL
) STRICT;

-- The Engine's own log, shown in the Console.
CREATE TABLE events (
  id      INTEGER PRIMARY KEY,
  at      TEXT NOT NULL,
  kind    TEXT NOT NULL,
  subject TEXT NOT NULL DEFAULT '',
  details TEXT NOT NULL DEFAULT '{}'
) STRICT;

CREATE INDEX events_at ON events (at);

INSERT INTO meta (key, value) VALUES ('install_id', lower(hex(randomblob(16))));
