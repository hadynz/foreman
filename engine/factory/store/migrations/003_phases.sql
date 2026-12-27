-- Every move of a ticket between states, written in the same transaction as the move.
-- The ticket's timeline reads these; it is never worked out afterwards.
CREATE TABLE ticket_phases (
  id        INTEGER PRIMARY KEY,
  ticket_id INTEGER NOT NULL REFERENCES tickets (id),
  at        TEXT NOT NULL,
  state     TEXT NOT NULL,
  by        TEXT NOT NULL
) STRICT;

CREATE INDEX ticket_phases_ticket ON ticket_phases (ticket_id, id);

-- Tickets that exist already get the state they are in now as their first known phase.
INSERT INTO ticket_phases (ticket_id, at, state, by)
SELECT id, updated_at, state, 'Factory' FROM tickets;
