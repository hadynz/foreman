-- One work identity survives replacement sessions and the opening of a change.
-- An older attachment has no details row. There is no safe way to infer its round or capture.
CREATE UNIQUE INDEX changes_by_ticket ON changes(ticket_id, id);
CREATE TABLE evidence_work (
    ticket_id INTEGER NOT NULL REFERENCES tickets(id),
    ticket_round INTEGER NOT NULL CHECK (ticket_round > 0),
    change_id INTEGER UNIQUE,
    PRIMARY KEY (ticket_id, ticket_round),
    FOREIGN KEY (ticket_id, change_id) REFERENCES changes(ticket_id, id)
) STRICT;

-- A change already open when upgrading belongs to the current round.
INSERT INTO evidence_work (ticket_id, ticket_round, change_id)
SELECT t.id, t.round, max(c.id) FROM tickets t JOIN changes c ON c.ticket_id = t.id
WHERE c.merged_at IS NULL GROUP BY t.id;

CREATE UNIQUE INDEX evidence_by_ticket ON evidence(ticket_id, id);
CREATE TABLE evidence_details (
    evidence_id INTEGER PRIMARY KEY,
    ticket_id INTEGER NOT NULL,
    ticket_round INTEGER NOT NULL,
    role TEXT CHECK (role IN ('prototype', 'before', 'after', 'verification', 'unspecified')),
    scenario TEXT,
    source TEXT CHECK (source IN ('browser', 'machine', 'external', 'unknown')),
    machine TEXT,
    external TEXT,
    state TEXT CHECK (state IN ('clean', 'changed', 'unknown')),
    commit_id TEXT,
    base_commit TEXT,
    captured_at TEXT,
    preview_id INTEGER REFERENCES previews(id),
    before_id INTEGER,
    CHECK (before_id IS NULL OR role IS 'after'),
    CHECK ((source IS 'machine') = (machine IS NOT NULL)),
    CHECK ((source IS 'external') = (external IS NOT NULL)),
    CHECK ((state IS 'clean') = (commit_id IS NOT NULL)),
    CHECK (base_commit IS NULL OR state IS 'changed'),
    UNIQUE (ticket_id, ticket_round, evidence_id),
    FOREIGN KEY (ticket_id, evidence_id) REFERENCES evidence(ticket_id, id),
    FOREIGN KEY (ticket_id, ticket_round) REFERENCES evidence_work(ticket_id, ticket_round),
    FOREIGN KEY (ticket_id, ticket_round, before_id)
        REFERENCES evidence_details(ticket_id, ticket_round, evidence_id)
) STRICT;

-- E2 and E5 share the work and file keys above. No reuse or assessment is implied by an attachment.
-- A session can switch agents. Keep the reporting agent as it was at that time.
CREATE UNIQUE INDEX sessions_by_ticket ON sessions(ticket_id, id);
CREATE TABLE evidence_reuse (
    id INTEGER PRIMARY KEY,
    ticket_id INTEGER NOT NULL,
    ticket_round INTEGER NOT NULL,
    evidence_id INTEGER NOT NULL,
    target_commit TEXT NOT NULL,
    session_id INTEGER NOT NULL,
    agent TEXT NOT NULL,
    reason TEXT NOT NULL CHECK (length(trim(reason)) > 0),
    created_at TEXT NOT NULL,
    UNIQUE (evidence_id, target_commit),
    FOREIGN KEY (ticket_id, session_id) REFERENCES sessions(ticket_id, id),
    FOREIGN KEY (ticket_id, ticket_round, evidence_id)
        REFERENCES evidence_details(ticket_id, ticket_round, evidence_id)
) STRICT;

CREATE TABLE criteria (
    id INTEGER PRIMARY KEY,
    ticket_id INTEGER NOT NULL REFERENCES tickets(id),
    position INTEGER NOT NULL CHECK (position >= 0),
    retired_at TEXT,
    UNIQUE (ticket_id, id)
) STRICT;

CREATE TABLE criterion_versions (
    ticket_id INTEGER NOT NULL,
    criterion_id INTEGER NOT NULL,
    version INTEGER NOT NULL CHECK (version > 0),
    wording TEXT NOT NULL,
    source_ref TEXT NOT NULL,
    source_words TEXT NOT NULL,
    authority TEXT NOT NULL CHECK (authority IN ('owner', 'confirmed', 'proposed')),
    author TEXT NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY (ticket_id, criterion_id, version),
    FOREIGN KEY (ticket_id, criterion_id) REFERENCES criteria(ticket_id, id)
) STRICT;

CREATE TABLE criterion_reports (
    id INTEGER PRIMARY KEY,
    ticket_id INTEGER NOT NULL,
    ticket_round INTEGER NOT NULL,
    criterion_id INTEGER NOT NULL,
    version INTEGER NOT NULL,
    target_commit TEXT,
    session_id INTEGER NOT NULL,
    agent TEXT NOT NULL,
    result TEXT NOT NULL CHECK (result IN ('demonstrated', 'partly_demonstrated', 'unverified')),
    explanation TEXT NOT NULL,
    gaps TEXT NOT NULL DEFAULT '',
    not_applicable_reason TEXT,
    created_at TEXT NOT NULL,
    idem_key TEXT NOT NULL,
    UNIQUE (ticket_id, ticket_round, idem_key),
    FOREIGN KEY (ticket_id, session_id) REFERENCES sessions(ticket_id, id),
    UNIQUE (ticket_id, ticket_round, id),
    FOREIGN KEY (ticket_id, ticket_round) REFERENCES evidence_work(ticket_id, ticket_round),
    FOREIGN KEY (ticket_id, criterion_id, version) REFERENCES criterion_versions(ticket_id, criterion_id, version)
) STRICT;

CREATE TABLE criterion_files (
    ticket_id INTEGER NOT NULL,
    ticket_round INTEGER NOT NULL,
    report_id INTEGER NOT NULL,
    evidence_id INTEGER NOT NULL,
    PRIMARY KEY (report_id, evidence_id),
    FOREIGN KEY (ticket_id, ticket_round, report_id) REFERENCES criterion_reports(ticket_id, ticket_round, id),
    FOREIGN KEY (ticket_id, ticket_round, evidence_id)
        REFERENCES evidence_details(ticket_id, ticket_round, evidence_id)
) STRICT;
