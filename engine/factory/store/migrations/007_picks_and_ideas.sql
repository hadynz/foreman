-- Picks, the ideas repository, auto-merge decided per ticket, and prototypes kept in a repository.

-- Apps are rebuilt, for two reasons.
--
-- 1. Whether a change merges by itself is decided per ticket now, never per app, so `auto_merge`
--    goes.
-- 2. Ideas belong to an ideas repository, not to an app. That repository is kept as a row here
--    with a `repos` row of its own, so that sessions, the push gate and the scheduler treat an
--    idea like any other ticket. `ideas` says what a row is:
--      0  an app
--      1  the ideas repository
--      2  a repository that used to be the ideas repository, kept because ideas were explored in it
--    Only apps are listed as apps, and only apps need a name nobody else has.
--    The ideas repository takes its ideas from its issues as an app takes its tickets (`issues`).
--
-- `issues` is copied as it stands: an app that already exists keeps its choice. Only an app added
-- from now on has it on unless its owner says otherwise, which the code decides, not this file.
CREATE TABLE apps_new (
  id            INTEGER PRIMARY KEY,
  name          TEXT NOT NULL COLLATE NOCASE,
  floor         TEXT NOT NULL DEFAULT '',
  issues        INTEGER NOT NULL DEFAULT 0,
  issues_cursor TEXT,
  ideas         INTEGER NOT NULL DEFAULT 0,
  created_at    TEXT NOT NULL
) STRICT;

INSERT INTO apps_new (id, name, floor, issues, issues_cursor, created_at)
SELECT id, name, floor, issues, issues_cursor, created_at FROM apps;

DROP TABLE apps;
ALTER TABLE apps_new RENAME TO apps;
CREATE UNIQUE INDEX apps_name ON apps (name) WHERE ideas = 0;

-- Ideas that already belong to an app stay where they are: their sessions and working copies are
-- of that app's repository. They are shown without an app, like every idea.

-- A pick is an agent, a model and a reasoning level, chosen together. A ticket's own pick is its
-- `agent`, `model` and `level`; no agent means no pick, and the default is used when it starts.
ALTER TABLE tickets ADD COLUMN level TEXT;

-- A session keeps the pick it started with, and passes it to the agent program on every turn.
-- `model_seen` is the model the program itself reported, when it reports one.
ALTER TABLE sessions ADD COLUMN model TEXT;
ALTER TABLE sessions ADD COLUMN level TEXT;
ALTER TABLE sessions ADD COLUMN model_seen TEXT;

UPDATE sessions SET model = (SELECT t.model FROM tickets t WHERE t.id = sessions.ticket_id);

-- The default agent becomes the default pick: that agent, with its own default model and level.
UPDATE meta
SET value = json_remove(
  json_set(
    value,
    '$.default_pick',
    json(
      CASE
        WHEN json_extract(value, '$.default_agent') IS NULL THEN 'null'
        ELSE json_object('agent', json_extract(value, '$.default_agent'), 'model', NULL, 'level', NULL)
      END
    )
  ),
  '$.default_agent'
)
WHERE key = 'settings';

-- A prototype is kept in the Engine's own repository of prototypes, as a folder of its own on the
-- branch `prototypes`, and served from there. `folder` is that folder, such as "T-12/r1"; `path`
-- stays the unguessable name in the prototype's address. A prototype from before has no folder
-- until the Engine moves it into the repository, which it does when it next starts.
ALTER TABLE previews ADD COLUMN folder TEXT;

CREATE UNIQUE INDEX previews_path ON previews (path);
