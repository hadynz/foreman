-- A session can continue with another agent. Preserve what ran before changing its current pick.
ALTER TABLE turns ADD COLUMN agent TEXT;
ALTER TABLE turns ADD COLUMN model TEXT;
ALTER TABLE turns ADD COLUMN model_seen TEXT;
ALTER TABLE turns ADD COLUMN level TEXT;
ALTER TABLE turns ADD COLUMN reply TEXT;
ALTER TABLE sessions ADD COLUMN pending_reply TEXT;
CREATE INDEX session_events_turn ON session_events(turn_id, type);
UPDATE turns AS u SET (agent, model, level) =
    (SELECT agent, model, level FROM sessions WHERE id = u.session_id),
    model_seen = (SELECT json_extract(data, '$.model') FROM session_events
                  WHERE turn_id = u.id AND type = 'started' AND json_valid(data) ORDER BY id DESC LIMIT 1);

-- Older Codex starts echoed the requested model, even when the CLI did not identify it.
UPDATE turns SET model_seen = NULL WHERE agent = 'codex';
