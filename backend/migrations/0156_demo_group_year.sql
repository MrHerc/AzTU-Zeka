-- The demo's groups held the year of study (2) where the registry holds the admission year, so the group form refused to
-- save them. A real university's groups never hold a year below 1990 (the form and the import refuse it): only the demo's.
UPDATE study_groups SET year = 2025 WHERE year = 2 AND EXISTS (SELECT 1 FROM settings WHERE key = 'demo_logins');
