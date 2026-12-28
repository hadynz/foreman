-- A ticket's issue, whichever side the ticket was written on.
--
-- `issue` is the number of the ticket's issue on its app's repository; NULL while it has none. A
-- ticket read from an issue has had it from the start. A ticket written in the Console gets it
-- when the factory has made its issue, and keeps its own key.
--
-- `issue_seen` is what the factory last saw on that issue, or last wrote there, of what the owner
-- sets: a digest of its title and text, and its owner's labels. It is how a change made on the
-- issue is told from one made in the Console that is still on its way there. It is a cache: lost
-- with the store, it is filled again from the issue.

ALTER TABLE tickets ADD COLUMN issue INTEGER;
ALTER TABLE tickets ADD COLUMN issue_seen TEXT;

UPDATE tickets SET issue = CAST(substr(key, 2) AS INTEGER)
WHERE source = 'github' AND key GLOB '#[0-9]*' AND substr(key, 2) NOT GLOB '*[^0-9]*';

CREATE INDEX tickets_issue ON tickets (app_id, issue);
