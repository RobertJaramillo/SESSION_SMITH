-- Deleted campaigns are hidden, not erased. Remove a row to restore one.
CREATE TABLE deleted_campaigns (
    campaign_id text PRIMARY KEY REFERENCES campaigns(id) ON DELETE CASCADE,
    deleted_at double precision NOT NULL
);
