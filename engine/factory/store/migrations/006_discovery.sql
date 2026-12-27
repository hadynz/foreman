-- Discovery: ideas explored in rounds, plans with draft tickets, and prototypes.
--
-- A ticket's kind says what its session does: `ship` takes it to a change; `idea` explores it in
-- rounds with the owner and commits to nothing; `plan` interviews the owner and writes a spec and
-- draft tickets.

-- A plan's idea, or a draft ticket's plan.
ALTER TABLE tickets ADD COLUMN parent_id INTEGER REFERENCES tickets (id);

CREATE INDEX tickets_parent ON tickets (parent_id);

-- One turn of exploring an idea: a finding, or one decision for the owner.
-- `data` is the round as the agent published it, checked by the Engine. `answer` is the owner's.
CREATE TABLE rounds (
  id          INTEGER PRIMARY KEY,
  ticket_id   INTEGER NOT NULL REFERENCES tickets (id),
  session_id  INTEGER REFERENCES sessions (id),
  n           INTEGER NOT NULL,
  kind        TEXT NOT NULL,  -- finding | decision
  data        TEXT NOT NULL,
  answer      TEXT,
  created_at  TEXT NOT NULL,
  answered_at TEXT
) STRICT;

CREATE INDEX rounds_ticket ON rounds (ticket_id, n);

-- A ticket whose work another ticket builds on. The second is not started until the first is done.
CREATE TABLE ticket_deps (
  ticket_id  INTEGER NOT NULL REFERENCES tickets (id),
  depends_on INTEGER NOT NULL REFERENCES tickets (id),
  PRIMARY KEY (ticket_id, depends_on)
) STRICT;

-- A prototype an agent published: static files, served apart from the Console.
CREATE TABLE previews (
  id         INTEGER PRIMARY KEY,
  ticket_id  INTEGER NOT NULL REFERENCES tickets (id),
  rev        INTEGER NOT NULL,
  title      TEXT NOT NULL DEFAULT '',
  path       TEXT NOT NULL,
  created_at TEXT NOT NULL
) STRICT;

CREATE INDEX previews_ticket ON previews (ticket_id, rev);
