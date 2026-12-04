-- Spend on the server's AI key. No campaign link: charges outlive campaigns.
CREATE TABLE ai_charges (
    id text PRIMARY KEY,
    user_id text NOT NULL,
    created_at double precision NOT NULL,
    reserved_usd double precision NOT NULL,
    actual_usd double precision
);

CREATE INDEX ai_charges_created_idx ON ai_charges (created_at, user_id);
