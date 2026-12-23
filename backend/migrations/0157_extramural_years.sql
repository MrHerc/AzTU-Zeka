-- The length of study of the extramural form differs from the full-time one: the registry holds it apart (NULL: not stated, and
-- a certificate then names the year of admission only, as before).
ALTER TABLE specialties ADD COLUMN years_extramural INTEGER;
