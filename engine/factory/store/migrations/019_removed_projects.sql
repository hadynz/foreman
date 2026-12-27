-- Removing a project stops new work without deleting the records that explain past tickets.
ALTER TABLE projects ADD COLUMN removed_at TEXT;
DROP INDEX projects_name;
CREATE UNIQUE INDEX projects_name ON projects (name) WHERE ideas = 0 AND removed_at IS NULL;

-- Historical queries still join projects. Setup and new work see only active projects.
CREATE VIEW active_projects AS SELECT * FROM projects WHERE ideas = 0 AND removed_at IS NULL;
