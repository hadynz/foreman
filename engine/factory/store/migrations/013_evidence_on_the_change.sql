-- Evidence on the change: where the code host keeps its own copy of a picture or a recording.

-- The address the code host gave for a file the Engine uploaded to it, to show in the text of
-- the ticket's change. None: not uploaded, so the change lists the file with its caption and says
-- it is on the ticket in the Console. A file is uploaded once: an upload cannot be undone.
ALTER TABLE evidence ADD COLUMN host_url TEXT;
