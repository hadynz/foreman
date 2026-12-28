-- The record (what each turn used, deployments, the main branch's checks), the run review, a ticket
-- that asks for a prototype first, and the owner's adjustments to a prototype. It only adds.

-- What a turn used, as its agent program reported it at the end of the turn. NULL where the
-- program reported nothing. `input_tokens` counts everything sent to the model, `cached_tokens`
-- the part of that read from a cache. `cost_usd` is set only when the program reported a cost.
ALTER TABLE turns ADD COLUMN input_tokens INTEGER;
ALTER TABLE turns ADD COLUMN output_tokens INTEGER;
ALTER TABLE turns ADD COLUMN cached_tokens INTEGER;
ALTER TABLE turns ADD COLUMN cost_usd REAL;
-- Seconds of the turn spent waiting for a connected machine, which is not working time.
ALTER TABLE turns ADD COLUMN waited_seconds INTEGER NOT NULL DEFAULT 0;

-- One run of an app's deploy pipeline on its main branch. The factory watches; it does not deploy.
CREATE TABLE deployments (
  id          INTEGER PRIMARY KEY,
  app_id      INTEGER NOT NULL REFERENCES apps (id),
  repo_id     INTEGER NOT NULL REFERENCES repos (id),
  run_ref     TEXT NOT NULL,              -- what the code host calls the run
  pipeline    TEXT NOT NULL,
  head_commit TEXT NOT NULL,
  state       TEXT NOT NULL,              -- running | done | failed | stuck
  reason      TEXT NOT NULL DEFAULT '',
  url         TEXT NOT NULL DEFAULT '',
  started_at  TEXT NOT NULL,
  ended_at    TEXT,
  seen_at     TEXT NOT NULL,              -- when the Engine last read it from the code host
  UNIQUE (repo_id, run_ref)
) STRICT;
CREATE INDEX deployments_app ON deployments (app_id, started_at);

-- The changes that went out with a deployment, or were to. A change is deployed once it is in a
-- deployment that is done.
CREATE TABLE deployment_changes (
  deployment_id INTEGER NOT NULL REFERENCES deployments (id),
  change_id     INTEGER NOT NULL REFERENCES changes (id),
  PRIMARY KEY (deployment_id, change_id)
) STRICT;

-- A commit on the main branch that holds this change, read from the push gate's copy after the
-- merge. NULL until it is known. Changes merged before deployments were watched get '', which
-- means "not known, and not to be worked out": they are never counted into a deployment.
ALTER TABLE changes ADD COLUMN merge_commit TEXT;
UPDATE changes SET merge_commit = '' WHERE merged_at IS NOT NULL;

-- The main branch's own checks at its newest commit, and when the deploy pipeline was last read.
ALTER TABLE repos ADD COLUMN main_commit TEXT;
ALTER TABLE repos ADD COLUMN main_checks TEXT NOT NULL DEFAULT '[]';
ALTER TABLE repos ADD COLUMN main_looked_at TEXT;
ALTER TABLE repos ADD COLUMN deploys_looked_at TEXT;
ALTER TABLE repos ADD COLUMN deploys_problem TEXT NOT NULL DEFAULT '';

-- When a connection last answered anything the Engine asked of it.
ALTER TABLE connections ADD COLUMN heard_at TEXT;

-- The ticket asks for a prototype, and the owner's answer, before any app code is written.
ALTER TABLE tickets ADD COLUMN prototype_first INTEGER NOT NULL DEFAULT 0;

-- Named settings the owner changed while trying a prototype, kept with the reply they sent: a
-- JSON object of plain names and values.
ALTER TABLE ticket_comments ADD COLUMN adjustments TEXT;
