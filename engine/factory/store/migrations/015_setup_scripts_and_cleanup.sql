-- A setup script for each repository, the image built from it, and the daily cleanup.
--
-- Nothing an install holds is changed by this file: it only adds columns and one table.

-- 1. A repository may have one setup script: a path in the repository, chosen by the owner
--    (`factory.images`). `setup_script_by` says who chose it, or which merged ticket did.
--    `image_rebuilds` is the rebuild count: the owner raises it to have the same script built
--    again from nothing. `image`, `image_fingerprint` and `image_built_at` are the last image of
--    the repository that built, which its sessions fall back to while a newer one fails.
--    `image_told` is the fingerprint whose failed build the owner was told of: they are told once.
ALTER TABLE repos ADD COLUMN setup_script TEXT;
ALTER TABLE repos ADD COLUMN setup_script_by TEXT NOT NULL DEFAULT '';
ALTER TABLE repos ADD COLUMN image_rebuilds INTEGER NOT NULL DEFAULT 0;
ALTER TABLE repos ADD COLUMN image TEXT;
ALTER TABLE repos ADD COLUMN image_fingerprint TEXT;
ALTER TABLE repos ADD COLUMN image_built_at TEXT;
ALTER TABLE repos ADD COLUMN image_told TEXT;

-- 2. Every build of a repository's image, and every trial build of a change's script.
--    `kind` is `main` (the script as it is on the main branch) or `trial` (as a change leaves it;
--    its image is removed when the build ends and is never used by a session). `why` says what
--    asked for it: session, merge, start, chosen, rebuild or trial. `state` is waiting, building,
--    built, failed or not_tried. `output` is the last lines the build said.
CREATE TABLE image_builds (
  id          INTEGER PRIMARY KEY,
  repo_id     INTEGER NOT NULL REFERENCES repos (id),
  kind        TEXT NOT NULL CHECK (kind IN ('main', 'trial')),
  why         TEXT NOT NULL,
  ticket_id   INTEGER REFERENCES tickets (id),
  change_id   INTEGER REFERENCES changes (id),
  head_commit TEXT,
  path        TEXT NOT NULL,
  fingerprint TEXT NOT NULL DEFAULT '',
  image       TEXT NOT NULL DEFAULT '',
  state       TEXT NOT NULL CHECK (state IN ('waiting', 'building', 'built', 'failed', 'not_tried')),
  reason      TEXT NOT NULL DEFAULT '',
  output      TEXT NOT NULL DEFAULT '',
  no_cache    INTEGER NOT NULL DEFAULT 0,
  created_at  TEXT NOT NULL,
  started_at  TEXT,
  ended_at    TEXT
) STRICT;

CREATE INDEX image_builds_repo ON image_builds (repo_id, kind, id);
CREATE INDEX image_builds_change ON image_builds (change_id, id);

-- 3. A ticket the owner had made to prepare a repository: an agent writes its setup script. When
--    its change merges and the repository has no script chosen, the script it wrote becomes it.
ALTER TABLE tickets ADD COLUMN prepare INTEGER NOT NULL DEFAULT 0;

-- 4. What a session's container was started from, at its newest turn. `image_kind` is
--    `workbench` (the standard image), `repository` (the repository's image, as the main branch
--    has its script now) or `earlier` (the last image of the repository that built, because the
--    current one failed). `image_note` says why it is not the repository's current image, in a
--    sentence the ticket shows. `build_wait_since` is set while the session waits for its
--    repository's image to be built: it holds no slot then.
ALTER TABLE sessions ADD COLUMN image TEXT;
ALTER TABLE sessions ADD COLUMN image_kind TEXT;
ALTER TABLE sessions ADD COLUMN image_note TEXT NOT NULL DEFAULT '';
ALTER TABLE sessions ADD COLUMN build_wait_since TEXT;

-- 5. When the cleanup removed a session's working copy (`factory.cleanup`); NULL while it is there.
ALTER TABLE sessions ADD COLUMN copy_removed_at TEXT;
