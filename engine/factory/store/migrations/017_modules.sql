-- A missing row means on, including for every install made before there were switches.
CREATE TABLE module_switches (
  name    TEXT PRIMARY KEY,
  enabled INTEGER NOT NULL CHECK (enabled IN (0, 1))
) STRICT;
