-- What an official document says of its holder's faculty and specialty comes from the registry (the joint acceptance of
-- 2026-12-22, STAFF-1): the English names and the standard length of study. A document that needs a missing one is refused.
ALTER TABLE faculties ADD COLUMN name_en TEXT;
ALTER TABLE specialties ADD COLUMN name_en TEXT;
ALTER TABLE specialties ADD COLUMN years INTEGER;
-- the two settings every document was made from before, for the rows they name
UPDATE faculties SET name_en = (SELECT json_extract(value, '$.name_en') FROM settings WHERE key = 'faculty')
 WHERE name = (SELECT json_extract(value, '$.name') FROM settings WHERE key = 'faculty');
UPDATE specialties SET name_en = (SELECT json_extract(value, '$.name_en') FROM settings WHERE key = 'specialty'),
                       years = (SELECT json_extract(value, '$.years') FROM settings WHERE key = 'specialty')
 WHERE name = (SELECT json_extract(value, '$.name') FROM settings WHERE key = 'specialty');
