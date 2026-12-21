-- Task 52 (messaging, MSG-01): direct conversations and class conversations.
-- A conversation is 'direct' (two people: their pair once, a_user_id < b_user_id) or a 'channel' (a class of a course:
-- its targets, course x group (0: the whole course) x subgroup; one class is in one channel). A direct conversation's
-- people are conversation_members rows (what each has read, the unread count the badge sums, the notified mark, mute); a
-- channel's members are computed at every request from the enrolments and the teaching units, so channel_reads holds only
-- what a person did in it (read mark, mute, a teacher's silence). The messages are conversation_messages: the name
-- 'messages' is the AI chats' table (0001). A message's text is kept raw (no HTML); a deleted one keeps its text on the
-- server for the report window only and no route returns it; first_text is the text before the first edit (MSA-10).
-- message_terms is the search index of the visible messages (MSG-07). A message's files are rows of `files` with
-- purpose 'message' (the classwork file checks), each attached to one message only (MSA-15).
CREATE TABLE IF NOT EXISTS conversations(id INTEGER PRIMARY KEY, kind TEXT NOT NULL CHECK (kind IN ('direct', 'channel')),
  a_user_id INTEGER, b_user_id INTEGER, course_id INTEGER, opened_by INTEGER NOT NULL,
  state TEXT NOT NULL DEFAULT 'open' CHECK (state IN ('open', 'paused', 'archived')),
  last_id INTEGER NOT NULL DEFAULT 0, last_at TEXT, rev INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL,
  CHECK (kind = 'channel' OR (a_user_id < b_user_id)));
CREATE UNIQUE INDEX IF NOT EXISTS idx_conversations_pair ON conversations(a_user_id, b_user_id) WHERE kind = 'direct';
CREATE INDEX IF NOT EXISTS idx_conversations_course ON conversations(course_id) WHERE kind = 'channel';

CREATE TABLE IF NOT EXISTS conversation_targets(conversation_id INTEGER NOT NULL, course_id INTEGER NOT NULL,
  group_id INTEGER NOT NULL, subgroup INTEGER);
CREATE UNIQUE INDEX IF NOT EXISTS idx_conversation_targets_class ON conversation_targets(course_id, group_id, IFNULL(subgroup, 0));
CREATE INDEX IF NOT EXISTS idx_conversation_targets_conversation ON conversation_targets(conversation_id);

CREATE TABLE IF NOT EXISTS conversation_members(conversation_id INTEGER NOT NULL, user_id INTEGER NOT NULL,
  last_read_id INTEGER NOT NULL DEFAULT 0, unread INTEGER NOT NULL DEFAULT 0, notified_id INTEGER NOT NULL DEFAULT 0,
  muted INTEGER NOT NULL DEFAULT 0, last_at TEXT, PRIMARY KEY (conversation_id, user_id));
CREATE INDEX IF NOT EXISTS idx_conversation_members_user ON conversation_members(user_id, last_at DESC);
CREATE INDEX IF NOT EXISTS idx_conversation_members_unread ON conversation_members(user_id) WHERE unread > 0 AND muted = 0;

CREATE TABLE IF NOT EXISTS channel_reads(conversation_id INTEGER NOT NULL, user_id INTEGER NOT NULL,
  last_read_id INTEGER NOT NULL DEFAULT 0, notified_id INTEGER NOT NULL DEFAULT 0, muted INTEGER NOT NULL DEFAULT 0,
  silenced_until TEXT, silenced_by INTEGER, PRIMARY KEY (conversation_id, user_id));
CREATE INDEX IF NOT EXISTS idx_channel_reads_user ON channel_reads(user_id);

CREATE TABLE IF NOT EXISTS conversation_messages(id INTEGER PRIMARY KEY, conversation_id INTEGER NOT NULL,
  author_id INTEGER NOT NULL, text TEXT NOT NULL, mentions TEXT, client_key TEXT, created_at TEXT NOT NULL,
  edited_at TEXT, first_text TEXT, deleted_at TEXT, hidden_at TEXT, hidden_by INTEGER);
CREATE INDEX IF NOT EXISTS idx_conversation_messages_conversation ON conversation_messages(conversation_id, id);
CREATE INDEX IF NOT EXISTS idx_conversation_messages_author ON conversation_messages(author_id, conversation_id, id);
CREATE INDEX IF NOT EXISTS idx_conversation_messages_created ON conversation_messages(created_at);
CREATE UNIQUE INDEX IF NOT EXISTS idx_conversation_messages_key ON conversation_messages(author_id, client_key)
  WHERE client_key IS NOT NULL;

CREATE TABLE IF NOT EXISTS message_files(message_id INTEGER NOT NULL, file_id INTEGER NOT NULL, position INTEGER NOT NULL,
  PRIMARY KEY (message_id, file_id));
CREATE UNIQUE INDEX IF NOT EXISTS idx_message_files_file ON message_files(file_id);

CREATE TABLE IF NOT EXISTS message_terms(conversation_id INTEGER NOT NULL, term TEXT NOT NULL, message_id INTEGER NOT NULL,
  PRIMARY KEY (conversation_id, term, message_id)) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS idx_message_terms_message ON message_terms(message_id);
