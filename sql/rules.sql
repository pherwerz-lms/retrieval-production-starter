-- Who may read what, enforced by the database. Module 5. It can be run again.
SET client_min_messages = warning;
ALTER TABLE documents ENABLE ROW LEVEL SECURITY;
ALTER TABLE documents FORCE ROW LEVEL SECURITY;
ALTER TABLE chunks ENABLE ROW LEVEL SECURITY;
ALTER TABLE chunks FORCE ROW LEVEL SECURITY;
ALTER TABLE answer_cache ENABLE ROW LEVEL SECURITY;
ALTER TABLE answer_cache FORCE ROW LEVEL SECURITY;
ALTER TABLE links ENABLE ROW LEVEL SECURITY;
ALTER TABLE links FORCE ROW LEVEL SECURITY;
ALTER TABLE mentions ENABLE ROW LEVEL SECURITY;
ALTER TABLE mentions FORCE ROW LEVEL SECURITY;
ALTER TABLE things ENABLE ROW LEVEL SECURITY;
ALTER TABLE things FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS readers ON documents;
CREATE POLICY readers ON documents FOR SELECT TO shop_app
    USING (branch = current_setting('app.branch', true) AND current_setting('app.role', true) = ANY (readers));

-- A chunk is open when its document is. The rule of documents is applied inside this query too.
DROP POLICY IF EXISTS readers ON chunks;
CREATE POLICY readers ON chunks FOR SELECT TO shop_app
    USING (branch = current_setting('app.branch', true) AND EXISTS (SELECT FROM documents WHERE documents.id = chunks.doc));

DROP POLICY IF EXISTS own_answers ON answer_cache;
CREATE POLICY own_answers ON answer_cache TO shop_app
    USING (branch = current_setting('app.branch', true) AND role = current_setting('app.role', true));

-- The graph: a link and a mention are open when the chunk they were read from is, and a thing when one of its mentions is.
DROP POLICY IF EXISTS readers ON things;
CREATE POLICY readers ON things FOR SELECT TO shop_app USING (EXISTS (SELECT FROM mentions WHERE mentions.thing = things.id));
DROP POLICY IF EXISTS readers ON links;
CREATE POLICY readers ON links FOR SELECT TO shop_app USING (EXISTS (SELECT FROM chunks WHERE chunks.id = links.chunk));
DROP POLICY IF EXISTS readers ON mentions;
CREATE POLICY readers ON mentions FOR SELECT TO shop_app USING (EXISTS (SELECT FROM chunks WHERE chunks.id = mentions.chunk));

-- The worker writes documents of every branch.
DROP POLICY IF EXISTS worker ON documents;
CREATE POLICY worker ON documents TO shop_worker USING (true);
DROP POLICY IF EXISTS worker ON chunks;
CREATE POLICY worker ON chunks TO shop_worker USING (true);
DROP POLICY IF EXISTS worker ON answer_cache;
CREATE POLICY worker ON answer_cache TO shop_worker USING (true);
DROP POLICY IF EXISTS worker ON links;
CREATE POLICY worker ON links TO shop_worker USING (true);
DROP POLICY IF EXISTS worker ON mentions;
CREATE POLICY worker ON mentions TO shop_worker USING (true);
DROP POLICY IF EXISTS worker ON things;
CREATE POLICY worker ON things TO shop_worker USING (true);
