-- Task 51 (the tutor program, T-10, T-12; SA-T11): where a section of a material is, so a citation opens it.
-- page: the slide (pptx) or page (pdf) number, NULL for a text; section: the heading path (title › section › subsection);
-- anchor: [a-z0-9-]{1,80}, unique within its material, made by the server. Rows written before are filled in place at
-- the next start (store.fill_chunk_locs): their ids stay, so messages, questions and FAQ topics keep pointing at them.
ALTER TABLE chunks ADD COLUMN page INTEGER;
ALTER TABLE chunks ADD COLUMN section TEXT;
ALTER TABLE chunks ADD COLUMN anchor TEXT;
-- the course head's own synonyms for the tutor's search: «termin = sinonim, sinonim» lines (T-12)
ALTER TABLE courses ADD COLUMN tutor_terms TEXT;
