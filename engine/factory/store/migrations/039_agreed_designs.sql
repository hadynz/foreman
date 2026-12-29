-- A null revision records an explicit clearing. A handover points at the exact
-- decision copied, never at whatever the parent happens to prefer today.
CREATE TABLE design_decisions (
    id INTEGER PRIMARY KEY,
    ticket_id INTEGER NOT NULL REFERENCES tickets(id),
    project_id INTEGER NOT NULL REFERENCES projects(id),
    preview_id INTEGER REFERENCES previews(id),
    adjustments TEXT NOT NULL,
    inherited_from INTEGER REFERENCES design_decisions(id),
    created_at TEXT NOT NULL,
    UNIQUE (ticket_id, id)
) STRICT;

-- A comparison is a private reference, never another attachment.
CREATE TABLE evidence_designs (
    ticket_id INTEGER NOT NULL,
    ticket_round INTEGER NOT NULL,
    evidence_id INTEGER PRIMARY KEY,
    preview_id INTEGER NOT NULL REFERENCES previews(id),
    decision_id INTEGER,
    FOREIGN KEY (ticket_id, ticket_round, evidence_id)
        REFERENCES evidence_details(ticket_id, ticket_round, evidence_id),
    FOREIGN KEY (ticket_id, decision_id) REFERENCES design_decisions(ticket_id, id)
) STRICT;
