-- A machine job may run a second script to collect evidence after its command exits.
-- exit_code always belongs to the primary command, even if diagnostics are interrupted.
ALTER TABLE builds ADD COLUMN diagnostics TEXT;
ALTER TABLE builds ADD COLUMN diagnostics_exit_code INTEGER;
ALTER TABLE builds ADD COLUMN diagnostics_error TEXT;
