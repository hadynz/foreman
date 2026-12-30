-- Scope belongs to the report's work and exact target, including no target before opening.
-- Keep it separate from the comment text sent to the issue.
CREATE TABLE evidence_scopes (
    comment_id INTEGER PRIMARY KEY REFERENCES ticket_comments(id),
    ticket_id INTEGER NOT NULL,
    ticket_round INTEGER NOT NULL,
    target_commit TEXT,
    scope TEXT NOT NULL CHECK (scope IN ('existing-visual', 'new-visual', 'non-visual', 'not-applicable', 'unknown')),
    explanation TEXT NOT NULL,
    CHECK (scope != 'not-applicable' OR length(trim(explanation)) > 0),
    FOREIGN KEY (ticket_id, ticket_round) REFERENCES evidence_work(ticket_id, ticket_round)
) STRICT;
CREATE INDEX scopes_by_work ON evidence_scopes(ticket_id, ticket_round, target_commit, comment_id);
