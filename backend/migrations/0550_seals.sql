-- Threat model R1, R2. ``seal``: the row signed with the key kept outside the database (core/ledger.py), so a document or a
-- published syllabus changed together with its hash no longer verifies. The rows issued before this file are signed once by
-- store.init(). users.totp_secret (0120) is encrypted with the same key from now on; init() encrypts the old ones.
ALTER TABLE documents ADD COLUMN seal TEXT;
ALTER TABLE syllabus_versions ADD COLUMN seal TEXT;
