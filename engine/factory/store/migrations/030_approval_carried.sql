-- The owner approved a change, the code host would not merge it because the main branch had moved
-- on, and the factory merged the main branch into it cleanly. The owner's approval is carried to
-- that one commit (`approved_commit`), made by the factory: once its checks pass it merges as
-- `approved_by` approved it, without asking again. Any other commit needs approval again.
ALTER TABLE changes ADD COLUMN approved_by TEXT;
ALTER TABLE changes ADD COLUMN approved_commit TEXT;
