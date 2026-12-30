-- Each new review draft has a private record, even if the reviewer supplied
-- no measures ([]). Older tickets have no row. The draft owns the repository.
CREATE TABLE review_measures (
    ticket_id INTEGER PRIMARY KEY REFERENCES tickets(id) ON DELETE CASCADE,
    measures TEXT NOT NULL CHECK (json_type(measures) = 'array')
) STRICT;
