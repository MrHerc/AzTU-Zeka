-- SEC-2: an approved erasure finds other people's notices and e-mails of the person by their link, inside its write lock.
CREATE INDEX IF NOT EXISTS idx_notifications_link ON notifications(link);
CREATE INDEX IF NOT EXISTS idx_outbox_link ON outbox(json_extract(params, '$.link'));
CREATE INDEX IF NOT EXISTS idx_conversations_second ON conversations(b_user_id) WHERE kind = 'direct';
CREATE INDEX IF NOT EXISTS idx_interventions_author ON interventions(created_by);
