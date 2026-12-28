-- Connected machines: which apps may use each, notes for agents, how many jobs run at once,
-- desktop jobs, and what the last check found line by line.

-- The apps whose sessions may use a machine. The owner chooses them, per machine, in the Console.
-- A session of any other app is not told the machine exists. It is kept here and not in an app's
-- config file, because an agent can change a file in a repository.
CREATE TABLE machine_apps (
  machine_id INTEGER NOT NULL REFERENCES machines (id) ON DELETE CASCADE,
  app_id     INTEGER NOT NULL REFERENCES apps (id) ON DELETE CASCADE,
  PRIMARY KEY (machine_id, app_id)
) STRICT, WITHOUT ROWID;

-- Until now every app could use every machine. So that nothing changes for an install that has
-- machines already, each of them is opened to every app there is today. A machine added from now
-- on is open to no app until the owner chooses.
INSERT INTO machine_apps (machine_id, app_id)
SELECT m.id, a.id FROM machines m CROSS JOIN apps a WHERE a.ideas = 0;

-- How many jobs a machine runs at once, in place of the switch "only one at a time". A machine
-- with the switch on runs one. With it off there was no limit at all; such a machine now runs
-- four at once, which is more than most installs have slots for, and the owner can change it.
-- Desktop jobs run one at a time on a machine whatever this number says.
ALTER TABLE machines ADD COLUMN jobs_at_once INTEGER NOT NULL DEFAULT 1;
UPDATE machines SET jobs_at_once = 4 WHERE one_at_a_time = 0;
ALTER TABLE machines DROP COLUMN one_at_a_time;

-- The owner's own words about a machine, for the agents of the apps it is open to: where a
-- program is installed, the helper scripts kept on it, what not to touch.
ALTER TABLE machines ADD COLUMN notes TEXT NOT NULL DEFAULT '';

-- The lines of the machine's last check, in order, as a JSON list: each has a key, what it is
-- called, whether it passed (null: not run) and what was found. Empty until it has been checked.
-- `screenshot_at` is when the picture of its desktop, kept as a file beside the store, was taken.
ALTER TABLE machines ADD COLUMN checks TEXT NOT NULL DEFAULT '[]';
ALTER TABLE machines ADD COLUMN screenshot_at TEXT;

-- A desktop job runs inside the desktop session of the machine's signed-in user.
ALTER TABLE builds ADD COLUMN desktop INTEGER NOT NULL DEFAULT 0;
