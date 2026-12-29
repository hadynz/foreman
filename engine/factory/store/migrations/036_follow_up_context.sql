-- A separate follow-up keeps the source ticket's text as it was when the owner filed it.
-- parent_id links the two tickets. Other children (such as agent suggestions) have no snapshot.
ALTER TABLE tickets ADD COLUMN follow_up_context TEXT;
