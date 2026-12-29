-- One observation per uncertain read, verified absence, approval or conflict.
-- Keep only Foreman's decisions and explanations, never a host response or log.
CREATE TABLE verifications (
    id INTEGER PRIMARY KEY,
    change_id INTEGER NOT NULL REFERENCES changes(id) ON DELETE CASCADE,
    phase_id INTEGER NOT NULL REFERENCES ticket_phases(id) ON DELETE CASCADE,
    head_commit TEXT NOT NULL,
    main_commit TEXT NOT NULL,
    at TEXT NOT NULL,
    reason TEXT NOT NULL,
    decision TEXT NOT NULL,
    attempt INTEGER NOT NULL DEFAULT 0
) STRICT;
CREATE INDEX verifications_change ON verifications(change_id, head_commit, id);
CREATE INDEX verifications_phase ON verifications(phase_id, id);

-- Even a clean update by the factory supersedes the approved revision.
UPDATE changes SET approved_by = NULL, approved_commit = NULL;
CREATE TRIGGER new_change_revision AFTER UPDATE OF head_commit ON changes
WHEN OLD.head_commit != NEW.head_commit
BEGIN
    UPDATE changes SET checks = '[]', approved_by = NULL, approved_commit = NULL WHERE id = NEW.id;
END;
