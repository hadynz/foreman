-- Never reuse an address id. Pending deliveries must not go to a replacement receiver.
CREATE TABLE event_addresses (
  id           INTEGER PRIMARY KEY AUTOINCREMENT,
  url          TEXT NOT NULL UNIQUE,
  kinds        TEXT NOT NULL,
  secret       TEXT NOT NULL,
  last_at      TEXT,
  last_outcome TEXT
) STRICT;

-- A bearer token is shown once. Unlike an address signing key it is never needed again.
CREATE TABLE api_tokens (
  id           INTEGER PRIMARY KEY AUTOINCREMENT,
  owner_id     INTEGER NOT NULL REFERENCES owners (id) ON DELETE CASCADE,
  name         TEXT NOT NULL,
  scope        TEXT NOT NULL CHECK (scope IN ('read', 'write')),
  digest       TEXT NOT NULL UNIQUE,
  created_at   TEXT NOT NULL,
  last_used_at TEXT
) STRICT;
