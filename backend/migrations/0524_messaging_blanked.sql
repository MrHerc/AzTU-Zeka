-- Task 52 (messaging review, SEC-MSG-2, SEC-MSG-3): when a deleted message's text and files were removed (the purge after
-- the report window, or an erasure). An empty text no longer means «removed»: a message of files only has one too, and
-- its files must go after the window and it may be reported within it. Rows blanked before this file: deleted, empty,
-- no earlier text and no file left.
ALTER TABLE conversation_messages ADD COLUMN blanked_at TEXT;
UPDATE conversation_messages SET blanked_at = deleted_at
  WHERE deleted_at IS NOT NULL AND text = '' AND first_text IS NULL
    AND NOT EXISTS (SELECT 1 FROM message_files f WHERE f.message_id = conversation_messages.id);
DROP INDEX IF EXISTS idx_conversation_messages_gone;
CREATE INDEX IF NOT EXISTS idx_conversation_messages_gone ON conversation_messages(deleted_at)
  WHERE deleted_at IS NOT NULL AND blanked_at IS NULL;
