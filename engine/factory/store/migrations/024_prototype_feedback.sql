-- Never infer a revision for old comments. Only a publication in the current turn
-- supplies a default for the next question. An answer follows that question.
ALTER TABLE sessions ADD COLUMN pending_preview_id INTEGER REFERENCES previews (id);
ALTER TABLE sessions ADD COLUMN question_preview_id INTEGER REFERENCES previews (id);
ALTER TABLE rounds ADD COLUMN preview_id INTEGER REFERENCES previews (id);
ALTER TABLE ticket_comments ADD COLUMN preview_id INTEGER REFERENCES previews (id);
CREATE INDEX ticket_comments_preview ON ticket_comments (preview_id, id) WHERE preview_id IS NOT NULL;
