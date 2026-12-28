-- A run of a change's checks that never started is not a failure of the change (`factory.check_starts`).
-- The run keeps what the code host gave as the reason, empty when it gave none; NULL for every other run.
ALTER TABLE builds ADD COLUMN not_started TEXT;
-- The commit whose failed checks were last sent back to the agent: the same failed run is never sent twice.
ALTER TABLE changes ADD COLUMN sent_back_commit TEXT;
-- While a repository's checks cannot run: the code host's reason, since when, and the ticket it was seen on.
-- Its tickets that are up next wait meanwhile. All three are cleared once a check of it is given a runner.
ALTER TABLE repos ADD COLUMN checks_stuck TEXT;
ALTER TABLE repos ADD COLUMN checks_stuck_at TEXT;
ALTER TABLE repos ADD COLUMN checks_stuck_ticket INTEGER;
