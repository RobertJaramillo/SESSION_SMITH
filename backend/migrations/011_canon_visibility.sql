-- Existing canon becomes private until its owner explicitly shares it.
ALTER TABLE canon_events
    ADD COLUMN visibility TEXT NOT NULL DEFAULT 'private'
    CHECK (visibility IN ('private', 'shared'));
