-- Only explicit choices live on tickets. Automatic difficulty is evaluated at dispatch.
ALTER TABLE tickets ADD COLUMN difficulty TEXT CHECK (difficulty IN ('simple', 'normal', 'hard', 'premium'));
ALTER TABLE tickets ADD COLUMN routing_agent TEXT CHECK (routing_agent IS NULL OR difficulty IS NOT NULL);

-- Keep the owner's request separate from the result. A temporary hold or a newly available
-- alternative must not redirect a live conversation. Old turns have no recorded decision.
ALTER TABLE sessions ADD COLUMN routing_request TEXT;
ALTER TABLE sessions ADD COLUMN routing TEXT;
ALTER TABLE turns ADD COLUMN routing TEXT;
