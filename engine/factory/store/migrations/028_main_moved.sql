-- When the main branch moved on while a change waited, and the code host would not merge it:
-- how many times the factory brought the change up to date by itself, and how many times it
-- conflicted and went back to its session to settle. The run report reads both.
ALTER TABLE changes ADD COLUMN main_updates INTEGER NOT NULL DEFAULT 0;
ALTER TABLE changes ADD COLUMN main_conflicts INTEGER NOT NULL DEFAULT 0;
