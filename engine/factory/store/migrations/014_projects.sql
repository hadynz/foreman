-- Projects, a ticket's own repository, no `factory.toml`, and what ran after a merge.
--
-- Nothing an install holds is lost by this file but what it says it drops. Tables and columns are
-- renamed in place, so every row keeps its id.

-- 1. A project is what the factory works on: one or more repositories. The table that held one
--    row for each (`apps`) is renamed, with every column that pointed at it. The rows that are no
--    project stay in it, told apart by `ideas` as before: the ideas repository, one that used to
--    be it, and the home of run reviews.
ALTER TABLE apps RENAME TO projects;
DROP INDEX apps_name;
CREATE UNIQUE INDEX projects_name ON projects (name) WHERE ideas = 0;

ALTER TABLE repos RENAME COLUMN app_id TO project_id;
ALTER TABLE tickets RENAME COLUMN app_id TO project_id;

-- The projects whose sessions may use a machine.
ALTER TABLE machine_apps RENAME TO machine_projects;
ALTER TABLE machine_projects RENAME COLUMN app_id TO project_id;

-- 2. Whether tickets are taken from issues, and how far those have been read, belong to the
--    repository whose issues they are. Until now one repository of each row was read, its first:
--    that one keeps the choice and the place. Any other starts with its issues not taken.
ALTER TABLE repos ADD COLUMN issues INTEGER NOT NULL DEFAULT 0;
ALTER TABLE repos ADD COLUMN issues_cursor TEXT;

UPDATE repos
SET issues = (SELECT p.issues FROM projects p WHERE p.id = repos.project_id),
    issues_cursor = (SELECT p.issues_cursor FROM projects p WHERE p.id = repos.project_id)
WHERE id = (SELECT min(r.id) FROM repos r WHERE r.project_id = repos.project_id);

ALTER TABLE projects DROP COLUMN issues;
ALTER TABLE projects DROP COLUMN issues_cursor;

-- 3. A ticket names the one repository it works in. Every ticket there is worked, or was to work,
--    in the first repository of its row: that is the one it now names. The code gives every new
--    ticket one; the column allows none only because a column added to a table must.
ALTER TABLE tickets ADD COLUMN repo_id INTEGER REFERENCES repos (id);

UPDATE tickets SET repo_id = (SELECT min(r.id) FROM repos r WHERE r.project_id = tickets.project_id);

-- An issue's number is its repository's, so a ticket is found by repository and number.
DROP INDEX tickets_issue;
CREATE INDEX tickets_issue ON tickets (repo_id, issue);

-- 4. `factory.toml` is no longer read, so what was last read of it is dropped. A repository that
--    still has the file keeps it; the factory ignores it.
--
--    One thing it said is kept, so that nothing becomes less guarded by this update: the
--    safety-floor patterns it held when it was last read are added to its project's own, under a
--    comment that says where they came from. The owner can take them out in the Console.
UPDATE projects
SET floor = trim(
  floor || char(10) || '# From factory.toml, as it was last read:' || char(10) || (
    SELECT group_concat(pattern.value, char(10))
    FROM repos r, json_each(r.config, '$.floor') pattern
    WHERE r.project_id = projects.id
  ),
  char(10)
)
WHERE EXISTS (
  SELECT 1 FROM repos r, json_each(r.config, '$.floor') pattern WHERE r.project_id = projects.id
);

ALTER TABLE repos DROP COLUMN config;
ALTER TABLE repos DROP COLUMN config_problems;
ALTER TABLE repos DROP COLUMN config_read_at;

-- 5. What ran on the main branch after a merge, one row for each merged change. The factory reads
--    what the code host reports for the commit the merge made: every run, with nothing to set up.
--    It no longer knows which run is a deploy.
--
--    `state` is `watching`, then one of `passed` (everything that ran passed), `failed` (something
--    did not), `nothing` (nothing ran) or `gave_up` (something was still running when the factory
--    stopped watching). `runs` is a JSON list of what ran: name, status, conclusion and link.
--    `watch_since` is when the watch began, or began again; `quiet_since` is since when every run
--    seen has been over. `notified` says the owner was told of a failure: they are told once.
CREATE TABLE after_merges (
  id          INTEGER PRIMARY KEY,
  change_id   INTEGER NOT NULL UNIQUE REFERENCES changes (id),
  repo_id     INTEGER NOT NULL REFERENCES repos (id),
  head_commit TEXT NOT NULL DEFAULT '',
  state       TEXT NOT NULL,
  reason      TEXT NOT NULL DEFAULT '',
  runs        TEXT NOT NULL DEFAULT '[]',
  merged_at   TEXT NOT NULL,
  watch_since TEXT NOT NULL,
  quiet_since TEXT,
  seen_at     TEXT,
  ended_at    TEXT,
  notified    INTEGER NOT NULL DEFAULT 0
) STRICT;

CREATE INDEX after_merges_repo ON after_merges (repo_id, id);
CREATE INDEX after_merges_state ON after_merges (state, id);

-- Past deployments are kept in the new shape, as far as they say something of a change: a change
-- that went out with a deployment, or was to go out with one that failed, gets the outcome of the
-- newest such deployment that ended, with that one pipeline as the only thing that ran. A
-- deployment that held no change, or had not ended, is dropped.
INSERT INTO after_merges
  (change_id, repo_id, head_commit, state, runs, merged_at, watch_since, seen_at, ended_at, notified)
SELECT
  c.id,
  c.repo_id,
  d.head_commit,
  CASE d.state WHEN 'done' THEN 'passed' ELSE 'failed' END,
  json_array(
    json_object(
      'name', d.pipeline,
      'status', 'completed',
      'conclusion', CASE WHEN d.state = 'done' THEN 'success' WHEN d.reason != '' THEN d.reason ELSE 'failure' END,
      'url', d.url
    )
  ),
  coalesce(c.merged_at, d.started_at),
  coalesce(c.merged_at, d.started_at),
  d.seen_at,
  coalesce(d.ended_at, d.seen_at),
  1
FROM changes c
JOIN deployments d ON d.id = (
  SELECT max(l.deployment_id)
  FROM deployment_changes l JOIN deployments x ON x.id = l.deployment_id
  WHERE l.change_id = c.id AND x.state IN ('done', 'failed')
);

-- A change that merged in the last hour and has no outcome yet is watched from here on.
INSERT INTO after_merges (change_id, repo_id, head_commit, state, merged_at, watch_since)
SELECT c.id, c.repo_id, c.merge_commit, 'watching', c.merged_at, c.merged_at
FROM changes c
WHERE c.merged_at >= strftime('%Y-%m-%dT%H:%M:%SZ', 'now', '-1 hour')
  AND c.merge_commit IS NOT NULL AND c.merge_commit != ''
  AND NOT EXISTS (SELECT 1 FROM after_merges m WHERE m.change_id = c.id);

DROP TABLE deployment_changes;
DROP TABLE deployments;

-- A ticket's timeline no longer has a `deployed` phase: the row above says what ran instead.
DELETE FROM ticket_phases WHERE state = 'deployed';

-- The commit a merge made is kept with what ran for it, and nowhere else.
ALTER TABLE changes DROP COLUMN merge_commit;

-- The main branch's own checks at its newest commit are no longer read apart from a merge.
ALTER TABLE repos DROP COLUMN main_commit;
ALTER TABLE repos DROP COLUMN main_checks;
ALTER TABLE repos DROP COLUMN main_looked_at;
ALTER TABLE repos RENAME COLUMN deploys_looked_at TO after_merge_looked_at;
ALTER TABLE repos RENAME COLUMN deploys_problem TO after_merge_problem;

-- 6. Names that changed with it, where they are kept as text.
--
-- The settings: `deploy_minutes` (how long a deployment ran before it was called stuck) goes;
-- `after_merge_minutes` takes its default. The kind of notification `deploy` is `after_merge`.
UPDATE meta
SET value = json_remove(replace(value, '"deploy"', '"after_merge"'), '$.deploy_minutes')
WHERE key = 'settings';

UPDATE notifications
SET kind = 'after_merge',
    link = replace(replace(link, '/deployments', '/after-merge'), 'app_id=', 'project_id=')
WHERE kind = 'deploy';

-- A write that is still waiting to make the factory's labels names a repository now.
UPDATE outbox
SET payload = json_object(
  'repo_id',
  (SELECT min(r.id) FROM repos r WHERE r.project_id = json_extract(outbox.payload, '$.app_id'))
)
WHERE kind = 'issue_labels' AND json_extract(payload, '$.app_id') IS NOT NULL;

-- The safety-floor rules a ticket's change touched are kept by name.
UPDATE tickets
SET floor = replace(
  replace(floor, 'This app''s own floor', 'This project''s own floor'),
  'The app''s factory.toml on the main branch cannot be read, so every change waits',
  'A factory.toml that could not be read, which held every change at the time'
)
WHERE floor != '[]';
