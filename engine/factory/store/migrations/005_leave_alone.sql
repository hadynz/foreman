-- What makes the factory safe to leave alone, the phone workflow, and more agents.

-- Tickets: what kind of work it is, how many times it has been reopened, where it lives on its
-- source, the owner's choice of agent and model, whether it jumps the queue, and which
-- safety-floor rules its change touched.
ALTER TABLE tickets ADD COLUMN kind TEXT NOT NULL DEFAULT 'ship';
ALTER TABLE tickets ADD COLUMN round INTEGER NOT NULL DEFAULT 1;
ALTER TABLE tickets ADD COLUMN url TEXT NOT NULL DEFAULT '';
ALTER TABLE tickets ADD COLUMN agent TEXT;
ALTER TABLE tickets ADD COLUMN model TEXT;
ALTER TABLE tickets ADD COLUMN priority INTEGER NOT NULL DEFAULT 0;
ALTER TABLE tickets ADD COLUMN floor TEXT NOT NULL DEFAULT '[]';

CREATE INDEX tickets_source ON tickets (app_id, source, key);

-- A comment's id on the ticket's source, once it is there: set when a comment arrives from the
-- source, and when the factory has posted one of its own to it. NULL means not on the source yet.
ALTER TABLE ticket_comments ADD COLUMN source_ref TEXT;

-- Sessions: how many times a restart of the Engine interrupted it, and a time before which it
-- must not be given a slot (its account is waiting out a usage limit).
ALTER TABLE sessions ADD COLUMN restarts INTEGER NOT NULL DEFAULT 0;
ALTER TABLE sessions ADD COLUMN not_before TEXT;

-- Accounts: held until a usage limit resets.
ALTER TABLE accounts ADD COLUMN held_until TEXT;
ALTER TABLE accounts ADD COLUMN held_reason TEXT NOT NULL DEFAULT '';

-- Apps: extra safety-floor patterns (one per line), and whether tickets are taken from the
-- repository's issues, with how far those have been read.
ALTER TABLE apps ADD COLUMN floor TEXT NOT NULL DEFAULT '';
ALTER TABLE apps ADD COLUMN issues INTEGER NOT NULL DEFAULT 0;
ALTER TABLE apps ADD COLUMN issues_cursor TEXT;

-- Something an agent left the owner to decide at the end of its work. It does not block the work.
CREATE TABLE choices (
  id         INTEGER PRIMARY KEY,
  ticket_id  INTEGER NOT NULL REFERENCES tickets (id),
  question   TEXT NOT NULL,
  options    TEXT NOT NULL DEFAULT '[]',
  answer     TEXT,
  state      TEXT NOT NULL DEFAULT 'open',  -- open | answered | dismissed
  created_at TEXT NOT NULL,
  settled_at TEXT
) STRICT;

CREATE INDEX choices_ticket ON choices (ticket_id, id);

-- What an agent attached to back its claim: an image, a recording, or output.
CREATE TABLE evidence (
  id         INTEGER PRIMARY KEY,
  ticket_id  INTEGER NOT NULL REFERENCES tickets (id),
  session_id INTEGER REFERENCES sessions (id),
  name       TEXT NOT NULL,
  caption    TEXT NOT NULL DEFAULT '',
  media_type TEXT NOT NULL,
  path       TEXT NOT NULL,
  size       INTEGER NOT NULL,
  created_at TEXT NOT NULL
) STRICT;

CREATE INDEX evidence_ticket ON evidence (ticket_id, id);

-- A message to the owner. Every one opens the page it is about.
CREATE TABLE notifications (
  id        INTEGER PRIMARY KEY,
  at        TEXT NOT NULL,
  kind      TEXT NOT NULL,
  ticket_id INTEGER REFERENCES tickets (id),
  title     TEXT NOT NULL,
  body      TEXT NOT NULL DEFAULT '',
  link      TEXT NOT NULL DEFAULT '',
  read_at   TEXT,
  pushed_at TEXT
) STRICT;

CREATE INDEX notifications_at ON notifications (at);

-- A browser or phone the owner asked to be told on.
CREATE TABLE push_devices (
  id         INTEGER PRIMARY KEY,
  owner_id   INTEGER NOT NULL REFERENCES owners (id),
  endpoint   TEXT NOT NULL UNIQUE,
  keys       TEXT NOT NULL,
  label      TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL
) STRICT;
