-- Existing connections retain their intake policy. New projects know the host's visibility.
ALTER TABLE repos ADD COLUMN owner_issues INTEGER NOT NULL DEFAULT 0 CHECK (owner_issues IN (0, 1));
