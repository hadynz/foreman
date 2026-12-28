-- Incoming notifications: when a ticket source or code host last told the factory something changed.
-- `heard_at` stays what it was: when the connection last answered or told the factory anything.

ALTER TABLE connections ADD COLUMN notified_at TEXT;
