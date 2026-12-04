-- Task 46, the owner's decision of 2026-12-04: a group's monitor (starosta) files a timetable change on behalf of the group.
-- study_groups.monitor_user_id: the group's monitor, one student of the group, set by the faculty's dean's office.
-- The e-service "Cədvəl dəyişikliyi" (generated from content/seed.json: the same texts, so the translation keys match;
-- tests/integration/test_service_honesty.py compares them): one step, the group's dean's office; effect none. As with
-- 0461, a prod database gets it closed (enabled stays 0 until the administrator opens it); a demo database (it has the
-- demo logins) offers it, and the demo student is the monitor of the demo group.
ALTER TABLE study_groups ADD COLUMN monitor_user_id INTEGER;
CREATE INDEX IF NOT EXISTS idx_study_groups_monitor ON study_groups(monitor_user_id);
INSERT INTO request_types(code, seq, category, name, icon, sla_hours, document, document_en, prefix, description, needs, outcome, privacy, fields, attachments, steps, answer, popular, step_roles, effect) VALUES
('schedule_change', 13, 'academic', 'Cədvəl dəyişikliyi', 'calendar', 72, NULL, NULL, 'CDD', 'Qrupun starostası qrupun adından dərsin vaxtının dəyişdirilməsini istəyir. Dekanlıq yeni vaxtı cədvəldə toqquşmalara görə yoxlayır və qərar verir; cədvəl dəyişərsə, qrupa və müəllimə bildiriş göndərilir.', '["Müraciəti yalnız qrupun starostası verir"]', 'Dekanlığın yazılı qərarı; cədvəl dəyişərsə, qrupa və müəllimə bildiriş.', '', '[{"name": "lesson", "label": "Dərs", "type": "lesson", "required": true}, {"name": "reason", "label": "Səbəb", "type": "textarea", "required": true}, {"name": "day", "label": "İstənilən gün", "type": "select", "required": true, "options": ["Bazar ertəsi", "Çərşənbə axşamı", "Çərşənbə", "Cümə axşamı", "Cümə", "Şənbə"]}, {"name": "time", "label": "İstənilən vaxt", "type": "select", "required": true, "options": ["09:00–10:20", "10:30–11:50", "12:00–13:20", "13:30–14:50", "15:00–16:20", "16:30–17:50", "18:00–19:20"]}]', 'null', '["Dekanlıq baxır və qərar verir"]', '', 0, '["office"]', 'none')
ON CONFLICT(code) DO UPDATE SET seq=excluded.seq, category=excluded.category, name=excluded.name, icon=excluded.icon, sla_hours=excluded.sla_hours, document=excluded.document, document_en=excluded.document_en, prefix=excluded.prefix, description=excluded.description, needs=excluded.needs, outcome=excluded.outcome, privacy=excluded.privacy, fields=excluded.fields, attachments=excluded.attachments, steps=excluded.steps, answer=excluded.answer, popular=excluded.popular, step_roles=excluded.step_roles, effect=excluded.effect;
UPDATE request_types SET enabled=1 WHERE code='schedule_change' AND EXISTS (SELECT 1 FROM settings WHERE key='demo_logins');
UPDATE study_groups SET monitor_user_id=(SELECT id FROM users WHERE username='aysel' AND group_id=study_groups.id)
  WHERE monitor_user_id IS NULL AND EXISTS (SELECT 1 FROM settings WHERE key='demo_logins')
    AND id=(SELECT group_id FROM users WHERE username='aysel');
