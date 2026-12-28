-- Why a ticket moved, where the factory knows more than who moved it: for a ticket closed because its
-- issue was closed on the code host, who closed the issue there and how. Empty for every other move,
-- and for the moves made before this was kept. The run report reads it.
ALTER TABLE ticket_phases ADD COLUMN why TEXT NOT NULL DEFAULT '';
