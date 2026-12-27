-- Sharing a revision never hands out its permanent internal address.
ALTER TABLE previews ADD COLUMN share_hash TEXT;
CREATE UNIQUE INDEX previews_share ON previews(share_hash) WHERE share_hash IS NOT NULL;
ALTER TABLE previews ADD COLUMN selected INTEGER NOT NULL DEFAULT 0 CHECK (selected IN (0, 1));
CREATE UNIQUE INDEX previews_selected ON previews(ticket_id) WHERE selected = 1;
ALTER TABLE previews ADD COLUMN snapshot_comment INTEGER REFERENCES ticket_comments(id);
