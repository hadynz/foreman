-- Pictures the owner pasted into a text box of the Console. A picture is kept first with no ticket
-- (ticket_id NULL) and is tied to the ticket, or to one comment of it, when the owner sends the text.
-- `host_url` is where the ticket's source shows it, once uploaded there.
CREATE TABLE owner_pictures (
  id         INTEGER PRIMARY KEY AUTOINCREMENT,  -- never reused: a stale page must not reach another picture
  ticket_id  INTEGER REFERENCES tickets (id),
  comment_id INTEGER REFERENCES ticket_comments (id),
  name       TEXT NOT NULL,
  media_type TEXT NOT NULL,
  path       TEXT NOT NULL,
  size       INTEGER NOT NULL,
  host_url   TEXT,
  created_at TEXT NOT NULL
) STRICT;

CREATE INDEX owner_pictures_ticket ON owner_pictures (ticket_id, id);
