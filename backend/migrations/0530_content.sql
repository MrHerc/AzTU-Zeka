-- Task 53, the content program: a course's teaching documents (a lab work, lecture notes, a methodological guide) drafted
-- from its published syllabus and its own materials, edited by its teachers, approved by the department (modules/content,
-- docs/plans/content/). A document is one working copy (`work`, written by autosave under `rev`) and immutable versions; a
-- version's status follows the approval chain. Blocks carry their origin and citation, written by the server only.
--
-- A material published from a document (batch C) names it; every other material keeps NULL (F6: the syllabus assistant,
-- the FAQ builder and the document's own source set leave such a material out).
ALTER TABLE materials ADD COLUMN doc_id INTEGER;
CREATE INDEX IF NOT EXISTS idx_materials_doc ON materials(doc_id) WHERE doc_id IS NOT NULL;

-- `kind`: lab_work | lecture_notes | guide; `weeks`: the syllabus weeks it covers (JSON list); `lab_no`: a lab work's
-- number. Title page: `title`, `authors` (JSON list of the course's teachers' ids), `reviewers` (JSON list of {name,
-- degree, place}: a title-page field, never a user), `city`, `year`. `llm` and `assisted` stick once a model or the
-- engine wrote a block (SA-C13: the disclosure stays though the blocks go). `assist_until`: the document's one open model
-- call (SA-C30). `material_id`: its published material (F5, batch C); `copied_from`: the author's earlier document (D-7).
CREATE TABLE IF NOT EXISTS content_docs(id INTEGER PRIMARY KEY AUTOINCREMENT, course_id INTEGER NOT NULL, kind TEXT NOT NULL,
  title TEXT NOT NULL, weeks TEXT NOT NULL DEFAULT '[]', lab_no INTEGER, created_by INTEGER NOT NULL, authors TEXT NOT NULL DEFAULT '[]',
  reviewers TEXT NOT NULL DEFAULT '[]', city TEXT, year INTEGER, syllabus_version_id INTEGER, work TEXT NOT NULL, rev INTEGER NOT NULL DEFAULT 1,
  work_by INTEGER, work_at TEXT, llm INTEGER NOT NULL DEFAULT 0, assisted INTEGER NOT NULL DEFAULT 0, assist_until TEXT,
  material_id INTEGER, copied_from INTEGER, created_at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS idx_content_docs_course ON content_docs(course_id);
CREATE INDEX IF NOT EXISTS idx_content_docs_creator ON content_docs(created_by);

-- `status`: saved | submitted | approved | returned | published | retracted | withdrawn; `reason`: manual | auto |
-- submit | generate | restore. `data`: the sections as the version holds them; `meta`: its title page (at a submission
-- with the authors' names, SA-C10); `digest`: SHA-256 of both (SA-C12). `note`: the reason of a return or a retraction.
CREATE TABLE IF NOT EXISTS content_versions(id INTEGER PRIMARY KEY AUTOINCREMENT, doc_id INTEGER NOT NULL, version INTEGER NOT NULL,
  status TEXT NOT NULL DEFAULT 'saved', reason TEXT NOT NULL, data TEXT NOT NULL, meta TEXT NOT NULL, llm INTEGER NOT NULL DEFAULT 0,
  assisted INTEGER NOT NULL DEFAULT 0, digest TEXT NOT NULL, author_id INTEGER, created_at TEXT NOT NULL, decided_by INTEGER, decided_at TEXT,
  note TEXT, protocol_no TEXT, protocol_date TEXT, UNIQUE(doc_id, version));
CREATE INDEX IF NOT EXISTS idx_content_versions_status ON content_versions(status, created_at);
CREATE INDEX IF NOT EXISTS idx_content_versions_author ON content_versions(author_id);      -- the person's export (Task 40)

-- Each step of the chain (submit, withdraw, approve, return, publish, retract), append-only like syllabus_steps.
CREATE TABLE IF NOT EXISTS content_steps(id INTEGER PRIMARY KEY AUTOINCREMENT, version_id INTEGER NOT NULL, action TEXT NOT NULL,
  user_id INTEGER NOT NULL, at TEXT NOT NULL, note TEXT);
CREATE INDEX IF NOT EXISTS idx_content_steps_version ON content_steps(version_id);

-- A department head's note on a section of a submitted version; the head teacher resolves it (batch C).
CREATE TABLE IF NOT EXISTS content_notes(id INTEGER PRIMARY KEY AUTOINCREMENT, doc_id INTEGER NOT NULL, version_id INTEGER NOT NULL,
  section TEXT NOT NULL, text TEXT NOT NULL, author_id INTEGER NOT NULL, created_at TEXT NOT NULL, resolved_by INTEGER, resolved_at TEXT);
CREATE INDEX IF NOT EXISTS idx_content_notes_doc ON content_notes(doc_id, resolved_at);
CREATE INDEX IF NOT EXISTS idx_content_notes_author ON content_notes(author_id);

-- A figure file a document holds (SA-C15: the key is the pair, a copy binds the same file to its new document). The
-- figure's name, alt text, rights, credit, source and licence are in the block itself (SA-C10: frozen with the version);
-- `confirmed_by`: who confirmed the permission of a third party's figure, once.
CREATE TABLE IF NOT EXISTS content_figures(doc_id INTEGER NOT NULL, file_id INTEGER NOT NULL, added_by INTEGER NOT NULL, added_at TEXT NOT NULL,
  confirmed_by INTEGER, confirmed_at TEXT, PRIMARY KEY(doc_id, file_id));
CREATE INDEX IF NOT EXISTS idx_content_figures_file ON content_figures(file_id);

-- A published version's links (batch C): kind assignment (a classwork assignment) or questions (the Test studio's bank).
CREATE TABLE IF NOT EXISTS content_links(id INTEGER PRIMARY KEY AUTOINCREMENT, doc_id INTEGER NOT NULL, version_id INTEGER NOT NULL,
  kind TEXT NOT NULL, ref_id INTEGER NOT NULL, created_by INTEGER NOT NULL, at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS idx_content_links_ref ON content_links(kind, ref_id);
CREATE INDEX IF NOT EXISTS idx_content_links_doc ON content_links(doc_id);

-- SA-C11: a version never changes once written (its text, title page, number, author, flags, digest, time, reason); its
-- protocol, decision and note are written once; its status moves only along the chain (a published one only to retracted);
-- only a version never submitted (saved) is ever deleted; a step is never changed or deleted. Like syllabus_versions
-- (0251) this stops the application and an ordinary SQL session, not the database file's holder (R4).
CREATE TRIGGER IF NOT EXISTS content_versions_fixed BEFORE UPDATE OF id, doc_id, version, reason, data, meta, llm, assisted, digest,
  author_id, created_at ON content_versions
BEGIN SELECT RAISE(ABORT, 'a content version is never changed'); END;
CREATE TRIGGER IF NOT EXISTS content_versions_once BEFORE UPDATE OF protocol_no, protocol_date, decided_by, decided_at, note ON content_versions
WHEN (OLD.protocol_no IS NOT NULL AND NEW.protocol_no IS NOT OLD.protocol_no) OR (OLD.protocol_date IS NOT NULL AND NEW.protocol_date IS NOT OLD.protocol_date)
  OR (OLD.decided_by IS NOT NULL AND NEW.decided_by IS NOT OLD.decided_by) OR (OLD.decided_at IS NOT NULL AND NEW.decided_at IS NOT OLD.decided_at)
  OR (OLD.note IS NOT NULL AND NEW.note IS NOT OLD.note)
BEGIN SELECT RAISE(ABORT, 'a content version keeps its decision'); END;
CREATE TRIGGER IF NOT EXISTS content_versions_chain BEFORE UPDATE OF status ON content_versions
WHEN NEW.status IS NOT OLD.status AND NOT ((OLD.status = 'saved' AND NEW.status = 'submitted')
  OR (OLD.status = 'submitted' AND NEW.status IN ('approved', 'returned', 'withdrawn'))
  OR (OLD.status = 'approved' AND NEW.status IN ('published', 'returned', 'withdrawn'))
  OR (OLD.status = 'published' AND NEW.status = 'retracted'))
BEGIN SELECT RAISE(ABORT, 'a content version moves only along the chain'); END;
CREATE TRIGGER IF NOT EXISTS content_versions_no_delete BEFORE DELETE ON content_versions WHEN OLD.status <> 'saved'
BEGIN SELECT RAISE(ABORT, 'only a content version never submitted is deleted'); END;
CREATE TRIGGER IF NOT EXISTS content_steps_no_update BEFORE UPDATE ON content_steps
BEGIN SELECT RAISE(ABORT, 'content_steps is append-only'); END;
CREATE TRIGGER IF NOT EXISTS content_steps_no_delete BEFORE DELETE ON content_steps
BEGIN SELECT RAISE(ABORT, 'content_steps is append-only'); END;
