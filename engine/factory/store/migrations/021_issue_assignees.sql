-- Revisit older open issues once to read native assignments and recover labelled drafts.
-- The issue_seen cache stores the latest assignees alongside labels and text.
-- Preserve the incremental cursor so closures during the upgrade are also processed.
ALTER TABLE repos ADD COLUMN refresh_issues INTEGER NOT NULL DEFAULT 0;
UPDATE repos SET refresh_issues = 1 WHERE issues_cursor IS NOT NULL;
