-- A missing figure is distinct from zero. Estimates never enter the billing totals.
ALTER TABLE turns ADD COLUMN cache_write_tokens INTEGER;
ALTER TABLE turns ADD COLUMN estimated_usd REAL;
ALTER TABLE changes ADD COLUMN closed_by TEXT;

-- Keep the names with the object that survives the move. The project being left may
-- be deleted in the same transaction, and a later project may reuse its id.
ALTER TABLE projects ADD COLUMN earlier_names TEXT NOT NULL DEFAULT '[]';
-- A GitHub repository keeps its numeric id across an owner or name change.
-- Observing its new name must never redirect a push or change a ticket's target.
ALTER TABLE repos ADD COLUMN host_id TEXT;
ALTER TABLE repos ADD COLUMN observed_ref TEXT;
ALTER TABLE repos ADD COLUMN earlier_names TEXT NOT NULL DEFAULT '[]';

CREATE TRIGGER project_name_history AFTER UPDATE OF name ON projects
WHEN OLD.name COLLATE BINARY != NEW.name
BEGIN
  UPDATE projects SET earlier_names = json_insert(OLD.earlier_names, '$[#]',
    json_object('name', OLD.name, 'at', strftime('%Y-%m-%dT%H:%M:%SZ','now')))
  WHERE id = NEW.id;
END;

CREATE TRIGGER repo_name_history AFTER UPDATE OF host_ref, project_id, observed_ref ON repos
WHEN OLD.host_ref != NEW.host_ref OR OLD.project_id != NEW.project_id
  OR coalesce(OLD.observed_ref, OLD.host_ref) != coalesce(NEW.observed_ref, NEW.host_ref)
BEGIN
  -- Pass the object directly to json_insert. A subquery can turn it into quoted text.
  UPDATE repos SET earlier_names = (
    SELECT json_insert(OLD.earlier_names, '$[#]',
      json_object('repo', coalesce(OLD.observed_ref, OLD.host_ref), 'project', name, 'names', json(earlier_names),
                  'at', strftime('%Y-%m-%dT%H:%M:%SZ','now')))
    FROM projects WHERE id = OLD.project_id)
  WHERE id = NEW.id;
END;
