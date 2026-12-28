-- Facts the run report gives that were not kept before.
-- Each run of a change's checks keeps every check the code host reported for it, as JSON: its
-- name, how it ended, when it started and ended, and what it ran on where the host says so.
ALTER TABLE builds ADD COLUMN ran TEXT NOT NULL DEFAULT '[]';
-- The size of a change as it merged: the files and lines it changed since it left the main
-- branch, read from the gate's copy. Empty when it could not be read.
ALTER TABLE changes ADD COLUMN files_changed INTEGER;
ALTER TABLE changes ADD COLUMN lines_added INTEGER;
ALTER TABLE changes ADD COLUMN lines_removed INTEGER;
