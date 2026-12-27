-- Connected machines, the jobs run on them, runs of an app's checks, and each app's config file.

-- Another computer the server can run single steps on. The owner registers it.
-- `kind` is how the server reaches it: `ssh`, or in development mode `local`, a stand-in that is
-- a folder on this server. `offers` is a JSON list of short words; its operating system counts as
-- one of them. `folder` is where each ticket's own folder is made on it.
-- The machine's host key is pinned the first time it is checked: `host_key` holds the lines of a
-- known-hosts file, `host_key_prints` their fingerprints, for the owner to read.
-- `last_check_ok` is NULL until the machine has been checked once.
CREATE TABLE machines (
  id                 INTEGER PRIMARY KEY,
  name               TEXT NOT NULL COLLATE NOCASE UNIQUE,
  kind               TEXT NOT NULL,
  host               TEXT NOT NULL DEFAULT '',
  port               INTEGER NOT NULL DEFAULT 22,
  user               TEXT NOT NULL DEFAULT '',
  folder             TEXT NOT NULL DEFAULT 'factory-work',
  os                 TEXT NOT NULL,
  offers             TEXT NOT NULL DEFAULT '[]',
  one_at_a_time      INTEGER NOT NULL DEFAULT 1,
  host_key           TEXT NOT NULL DEFAULT '',
  host_key_prints    TEXT NOT NULL DEFAULT '[]',
  last_check_at      TEXT,
  last_check_ok      INTEGER,
  last_check_message TEXT NOT NULL DEFAULT '',
  created_at         TEXT NOT NULL
) STRICT;

-- Builds: every job on a connected machine and every run of an app's checks, in one list.
--
-- A job (`kind` = 'job') is one command run on a machine for a ticket. It is `waiting` for its
-- turn, then `running`, then `done` (the command exited 0), `failed` or `cancelled`. Its output
-- is kept as a file beside the store; `log_cut` is how many bytes were left out of it.
-- A removed machine leaves its jobs here, with its name.
--
-- A checks run (`kind` = 'checks') is the Engine watching one commit of a change: `running`, then
-- `done` (passed, or the app has none), `failed`, or `cancelled` when a newer commit replaced it.
-- `failed` is a JSON list of what failed: name, conclusion and link.
CREATE TABLE builds (
  id           INTEGER PRIMARY KEY,
  kind         TEXT NOT NULL,
  ticket_id    INTEGER NOT NULL REFERENCES tickets (id),
  session_id   INTEGER REFERENCES sessions (id),
  state        TEXT NOT NULL,
  reason       TEXT NOT NULL DEFAULT '',
  queued_at    TEXT NOT NULL,
  started_at   TEXT,
  ended_at     TEXT,
  machine_id   INTEGER REFERENCES machines (id) ON DELETE SET NULL,
  machine_name TEXT NOT NULL DEFAULT '',
  command      TEXT NOT NULL DEFAULT '',
  gets         TEXT NOT NULL DEFAULT '[]',
  exit_code    INTEGER,
  log_cut      INTEGER NOT NULL DEFAULT 0,
  change_id    INTEGER REFERENCES changes (id),
  head_commit  TEXT NOT NULL DEFAULT '',
  url          TEXT NOT NULL DEFAULT '',
  failed       TEXT NOT NULL DEFAULT '[]'
) STRICT;

CREATE INDEX builds_ticket ON builds (ticket_id, id);
CREATE INDEX builds_queue ON builds (kind, state, id);

-- Since when a working session has been waiting for a machine's lock. While it is set the session
-- holds no slot, and the wait is not counted toward its turn's time limit.
ALTER TABLE sessions ADD COLUMN job_wait_since TEXT;

-- What the app's config file (`factory.toml` on the main branch) said when it was last read from
-- the push gate's own copy: its values, every fault found in it, and when it was read.
ALTER TABLE repos ADD COLUMN config TEXT NOT NULL DEFAULT '{}';
ALTER TABLE repos ADD COLUMN config_problems TEXT NOT NULL DEFAULT '[]';
ALTER TABLE repos ADD COLUMN config_read_at TEXT;
