-- Older revisions stay in their original folders, with no gallery details.
ALTER TABLE previews ADD COLUMN description TEXT NOT NULL DEFAULT '';
ALTER TABLE previews ADD COLUMN has_thumbnail INTEGER NOT NULL DEFAULT 0;
