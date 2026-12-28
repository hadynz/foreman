-- Older turns recorded only the requested effort. Leave their observed effort unknown.
ALTER TABLE turns ADD COLUMN level_seen TEXT;
