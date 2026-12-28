-- From an open change to a merged one: checks, approval and merging.
--
-- Tickets gain the states `checks` (the change is open and its checks are running) and `approval`
-- (the checks passed and the change waits for the owner). Sessions gain `parked` (the turn ended
-- with the change open; the session holds no slot and is woken if the checks fail).
--
-- The first version of these two tables listed their allowed states in the table itself, which
-- cannot be changed in place, so both are rebuilt here without that list. The code checks states.

CREATE TABLE tickets_new (
  id         INTEGER PRIMARY KEY,
  app_id     INTEGER NOT NULL REFERENCES apps (id),
  source     TEXT NOT NULL DEFAULT 'console',
  key        TEXT NOT NULL,
  title      TEXT NOT NULL,
  wanted     TEXT NOT NULL,
  done_when  TEXT NOT NULL DEFAULT '',
  state      TEXT NOT NULL,
  approval   INTEGER NOT NULL DEFAULT 0,  -- the owner asked to approve this ticket's change themselves
  created_by TEXT NOT NULL,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
) STRICT;

INSERT INTO tickets_new (id, app_id, source, key, title, wanted, done_when, state, created_by, created_at, updated_at)
SELECT id, app_id, source, key, title, wanted, done_when, state, created_by, created_at, updated_at FROM tickets;

DROP TABLE tickets;
ALTER TABLE tickets_new RENAME TO tickets;
CREATE INDEX tickets_state ON tickets (state, id);

CREATE TABLE sessions_new (
  id               INTEGER PRIMARY KEY,
  ticket_id        INTEGER NOT NULL REFERENCES tickets (id),
  repo_id          INTEGER NOT NULL REFERENCES repos (id),
  account_id       INTEGER NOT NULL REFERENCES accounts (id),
  agent            TEXT NOT NULL,
  agent_session_id TEXT,
  state            TEXT NOT NULL,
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

INSERT INTO sessions_new SELECT id, ticket_id, repo_id, account_id, agent, agent_session_id, state, branch, workdir,
  key_hash, question, pending_message, reported_done, started_at, ended_at, end_reason FROM sessions;

DROP TABLE sessions;
ALTER TABLE sessions_new RENAME TO sessions;
CREATE INDEX sessions_state ON sessions (state, id);
CREATE INDEX sessions_ticket ON sessions (ticket_id, id);

-- A change's checks: since when they are being waited for, how many times they failed, the last
-- result read, and when the change merged.
ALTER TABLE changes ADD COLUMN checks_since TEXT;
ALTER TABLE changes ADD COLUMN check_rounds INTEGER NOT NULL DEFAULT 0;
ALTER TABLE changes ADD COLUMN checks TEXT NOT NULL DEFAULT '[]';
ALTER TABLE changes ADD COLUMN merged_at TEXT;

-- Whether an app's changes merge by themselves once their checks pass. Off until the owner turns it on.
ALTER TABLE apps ADD COLUMN auto_merge INTEGER NOT NULL DEFAULT 0;
