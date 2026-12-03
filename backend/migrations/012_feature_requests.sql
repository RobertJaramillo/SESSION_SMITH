-- Suggestions sent from the in-app "Request a feature" box. The row is the
-- durable record; the email to FEATURE_REQUEST_INBOX is only a notification,
-- so email_status shows whether that notification went out.
CREATE TABLE feature_requests (
    id text PRIMARY KEY,
    user_id text NOT NULL REFERENCES app_users(id) ON DELETE CASCADE,
    message text NOT NULL,
    page text NOT NULL DEFAULT '',
    email_status text NOT NULL DEFAULT 'pending'
        CHECK (email_status IN ('pending', 'sent', 'failed', 'not_configured')),
    email_error text,
    created_at timestamptz NOT NULL DEFAULT now(),
    emailed_at timestamptz
);
CREATE INDEX feature_requests_created_at ON feature_requests (created_at DESC);
