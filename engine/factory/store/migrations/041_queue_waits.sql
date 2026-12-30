-- Why a ticket in Up next has not started: one row for each period with one reason (`factory.queue_waits`).
-- `ended_at` is empty while the period goes on. `seen_at` is the last time the Engine saw the reason
-- still holding, so that after a restart the period ends where it was last seen, not where the
-- Engine came back. Time in Up next that no period covers is counted as unknown, never guessed.
CREATE TABLE queue_waits (
    id         INTEGER PRIMARY KEY,
    ticket_id  INTEGER NOT NULL REFERENCES tickets (id),
    reason     TEXT NOT NULL CHECK (reason IN ('prerequisite', 'slots', 'repository', 'other', 'ready')),
    detail     TEXT NOT NULL DEFAULT '',
    started_at TEXT NOT NULL,
    ended_at   TEXT,
    seen_at    TEXT NOT NULL
) STRICT;
CREATE INDEX queue_waits_by_ticket ON queue_waits (ticket_id, started_at);
CREATE INDEX queue_waits_open ON queue_waits (ended_at) WHERE ended_at IS NULL;
