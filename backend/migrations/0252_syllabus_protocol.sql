-- The syllabus program, batch 2 (S14, C9, SA-1): the department meeting's protocol that approved a version, optional, its
-- number and date; printed in the approval block and sealed in the publication's digest. Written only by the approval
-- itself (the version is still ``submitted`` in that statement), never afterwards.
ALTER TABLE syllabus_versions ADD COLUMN protocol_no TEXT;
ALTER TABLE syllabus_versions ADD COLUMN protocol_date TEXT;
CREATE TRIGGER IF NOT EXISTS syllabus_versions_protocol BEFORE UPDATE OF protocol_no, protocol_date ON syllabus_versions
WHEN OLD.status <> 'submitted'
BEGIN SELECT RAISE(ABORT, 'a syllabus version keeps the protocol of its approval'); END;
