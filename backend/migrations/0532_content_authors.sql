-- Task 53 (C-42, SA-C43): who a teaching document's title page names, one row a person, kept by triggers from
-- content_docs.authors (a JSON list of ids): a person's export finds the documents naming them by an index, never a scan.
CREATE TABLE IF NOT EXISTS content_authors(user_id INTEGER NOT NULL, doc_id INTEGER NOT NULL, PRIMARY KEY(user_id, doc_id)) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS idx_content_authors_doc ON content_authors(doc_id);
INSERT OR IGNORE INTO content_authors(user_id, doc_id) SELECT a.value, d.id FROM content_docs d, json_each(d.authors) a;
CREATE TRIGGER IF NOT EXISTS content_authors_new AFTER INSERT ON content_docs
BEGIN INSERT OR IGNORE INTO content_authors(user_id, doc_id) SELECT a.value, NEW.id FROM json_each(NEW.authors) a; END;
CREATE TRIGGER IF NOT EXISTS content_authors_set AFTER UPDATE OF authors ON content_docs WHEN NEW.authors IS NOT OLD.authors
BEGIN
  DELETE FROM content_authors WHERE doc_id = NEW.id;
  INSERT OR IGNORE INTO content_authors(user_id, doc_id) SELECT a.value, NEW.id FROM json_each(NEW.authors) a;
END;
CREATE TRIGGER IF NOT EXISTS content_authors_gone AFTER DELETE ON content_docs
BEGIN DELETE FROM content_authors WHERE doc_id = OLD.id; END;
