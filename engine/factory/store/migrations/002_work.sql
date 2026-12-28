-- Milestone 2: apps, tickets written in the Console, agent sessions, and outgoing writes.

-- Named secret values. Not encrypted yet: the store's folder is readable only by the Engine's user.
CREATE TABLE secrets (
  name       TEXT PRIMARY KEY,
  value      TEXT NOT NULL,
  updated_at TEXT NOT NULL
) STRICT;

-- One sign-in or API key with a provider. A provider can have many.
CREATE TABLE accounts (
  id                 INTEGER PRIMARY KEY,
  agent              TEXT NOT NULL,
  label              TEXT NOT NULL,
  kind               TEXT NOT NULL CHECK (kind IN ('api_key', 'subscription', 'none')),
  folder             TEXT,
  secret_name        TEXT REFERENCES secrets (name),
  last_check_at      TEXT,
  last_check_ok      INTEGER NOT NULL DEFAULT 0,
  last_check_message TEXT NOT NULL DEFAULT '',
  created_at         TEXT NOT NULL
) STRICT;

-- One ticket source or code host the factory has been connected to.
CREATE TABLE connections (
  id         INTEGER PRIMARY KEY,
  kind       TEXT NOT NULL,
  role       TEXT NOT NULL CHECK (role IN ('code_host', 'ticket_source')),
  label      TEXT NOT NULL,
  settings   TEXT NOT NULL DEFAULT '{}',
  created_at TEXT NOT NULL
) STRICT;

CREATE TABLE apps (
  id         INTEGER PRIMARY KEY,
  name       TEXT NOT NULL UNIQUE COLLATE NOCASE,
  created_at TEXT NOT NULL
) STRICT;

-- A repository of an app on a code host. Its push gate is the bare repository gate/<id>.git.
CREATE TABLE repos (
  id            INTEGER PRIMARY KEY,
  app_id        INTEGER NOT NULL REFERENCES apps (id),
  connection_id INTEGER NOT NULL REFERENCES connections (id),
  host_ref      TEXT NOT NULL,
  main_branch   TEXT NOT NULL,
  created_at    TEXT NOT NULL,
  UNIQUE (connection_id, host_ref)
) STRICT;

-- Tickets whose source is the Console live here: for them the store is the ticketing system.
-- `key` is whatever the source calls the ticket; shared code never parses it.
CREATE TABLE tickets (
  id         INTEGER PRIMARY KEY,
  app_id     INTEGER NOT NULL REFERENCES apps (id),
  source     TEXT NOT NULL DEFAULT 'console',
  key        TEXT NOT NULL,
  title      TEXT NOT NULL,
  wanted     TEXT NOT NULL,
  done_when  TEXT NOT NULL DEFAULT '',
  state      TEXT NOT NULL CHECK (state IN ('draft', 'ready', 'working', 'needs_owner', 'done')),
  created_by TEXT NOT NULL,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
) STRICT;

CREATE INDEX tickets_state ON tickets (state, id);

CREATE TABLE ticket_comments (
  id         INTEGER PRIMARY KEY,
  ticket_id  INTEGER NOT NULL REFERENCES tickets (id),
  who        TEXT NOT NULL CHECK (who IN ('owner', 'agent', 'factory')),
  author     TEXT NOT NULL,
  body       TEXT NOT NULL,
  created_at TEXT NOT NULL
) STRICT;

CREATE INDEX ticket_comments_ticket ON ticket_comments (ticket_id, id);

-- One agent working on one ticket, across as many turns as it takes.
-- queued: waiting for a slot (a new session, or one the owner has just answered).
-- `key_hash` is of the key for the turn that is running; it is replaced every turn.
CREATE TABLE sessions (
  id               INTEGER PRIMARY KEY,
  ticket_id        INTEGER NOT NULL REFERENCES tickets (id),
  repo_id          INTEGER NOT NULL REFERENCES repos (id),
  account_id       INTEGER NOT NULL REFERENCES accounts (id),
  agent            TEXT NOT NULL,
  agent_session_id TEXT,
  state            TEXT NOT NULL CHECK (state IN ('queued', 'working', 'needs_owner', 'done', 'failed')),
  branch           TEXT NOT NULL,
  workdir          TEXT,
  key_hash         TEXT,
  question         TEXT,
  pending_message  TEXT,
  reported_done    INTEGER NOT NULL DEFAULT 0,
  started_at       TEXT NOT NULL,
  ended_at         TEXT,
  end_reason       TEXT NOT NULL DEFAULT ''
) STRICT;

CREATE INDEX sessions_state ON sessions (state, id);
CREATE INDEX sessions_ticket ON sessions (ticket_id, id);

CREATE TABLE turns (
  id         INTEGER PRIMARY KEY,
  session_id INTEGER NOT NULL REFERENCES sessions (id),
  n          INTEGER NOT NULL,
  message    TEXT NOT NULL,
  started_at TEXT NOT NULL,
  ended_at   TEXT,
  end_reason TEXT NOT NULL DEFAULT ''
) STRICT;

-- What an agent did, as its adapter reported it. The Engine learns about a turn from these alone.
CREATE TABLE session_events (
  id         INTEGER PRIMARY KEY,
  session_id INTEGER NOT NULL REFERENCES sessions (id),
  turn_id    INTEGER REFERENCES turns (id),
  at         TEXT NOT NULL,
  type       TEXT NOT NULL,
  data       TEXT NOT NULL DEFAULT '{}'
) STRICT;

CREATE INDEX session_events_session ON session_events (session_id, id);

-- A pull request on a code host, whatever that host calls it. One per branch.
CREATE TABLE changes (
  id          INTEGER PRIMARY KEY,
  ticket_id   INTEGER NOT NULL REFERENCES tickets (id),
  repo_id     INTEGER NOT NULL REFERENCES repos (id),
  branch      TEXT NOT NULL,
  host_number TEXT NOT NULL DEFAULT '',
  url         TEXT NOT NULL DEFAULT '',
  title       TEXT NOT NULL,
  body        TEXT NOT NULL,
  head_commit TEXT NOT NULL,
  created_at  TEXT NOT NULL,
  UNIQUE (repo_id, branch)
) STRICT;

-- Every write to an outside system: saved first, then sent, retried, and never sent twice.
CREATE TABLE outbox (
  id          INTEGER PRIMARY KEY,
  kind        TEXT NOT NULL,
  payload     TEXT NOT NULL,
  idem_key    TEXT NOT NULL UNIQUE,
  state       TEXT NOT NULL CHECK (state IN ('pending', 'sent', 'failed', 'dropped')),
  attempts    INTEGER NOT NULL DEFAULT 0,
  next_try_at TEXT NOT NULL,
  last_error  TEXT NOT NULL DEFAULT '',
  created_at  TEXT NOT NULL,
  sent_at     TEXT
) STRICT;

CREATE INDEX outbox_due ON outbox (state, next_try_at);
