-- The current round's decision is independent of owner choices and issue labels.
-- Each dispatched turn already keeps its own immutable routing snapshot.
ALTER TABLE tickets ADD COLUMN classification TEXT;
ALTER TABLE tickets ADD COLUMN follow_up_comment INTEGER REFERENCES ticket_comments(id);

-- Changing the work invalidates even a completed decision. A claim in flight also
-- loses its right to publish if the ticket leaves the queue or gets an override.
CREATE TRIGGER invalidate_classification
AFTER UPDATE OF round, title, wanted, done_when, state, agent, difficulty, routing_agent ON tickets
WHEN NEW.classification IS NOT NULL AND (
    NEW.round != OLD.round OR NEW.title != OLD.title OR NEW.wanted != OLD.wanted OR NEW.done_when != OLD.done_when
    OR (json_extract(NEW.classification, '$.status') = 'assessing' AND
        (NEW.state != 'ready' OR NEW.agent IS NOT NULL OR NEW.difficulty IS NOT NULL OR NEW.routing_agent IS NOT NULL))
)
BEGIN
    UPDATE tickets SET classification = NULL WHERE id = NEW.id;
END;
