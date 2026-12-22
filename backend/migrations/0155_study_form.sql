-- The form of study belongs to the group (the joint acceptance of 2026-12-22): 'full' (əyani), 'extramural' (qiyabi) or NULL,
-- not stated. A certificate of study wrote «əyani» for everybody; it now states the group's form or is refused.
ALTER TABLE study_groups ADD COLUMN study_form TEXT CHECK (study_form IN ('full', 'extramural'));
-- the demo's groups are full-time; a real university states its own
UPDATE study_groups SET study_form = 'full' WHERE EXISTS (SELECT 1 FROM settings WHERE key = 'demo_logins');
