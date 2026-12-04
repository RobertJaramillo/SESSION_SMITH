# Feature requests

Signed-in users can send the team an idea from the **Request a feature** button.
The button appears in three places: the campaign dashboard header, the bottom of
the campaign workspace sidebar, and the player view of a shared campaign.

## What happens to a request

1. The browser sends `POST /v1/feature-requests` with `{ "message", "page" }`. `page`
   is the app path the person was on, such as `/campaigns/abc/session-prep`.
2. The API checks the request:
   - The person must be signed in.
   - The message must be 1–4,000 characters.
   - Each account can send 5 requests per 15 minutes; the sixth gets `429`.
3. The request is saved to the `feature_requests` table (migration
   `012_feature_requests.sql`). The saved row is the permanent record, so nothing
   is lost if email is down.
4. After the API responds, it emails the request to `FEATURE_REQUEST_INBOX`. The
   email includes the person's name, email, user ID, page and request ID.
   `Reply-To` is set to the person's email, so replying from the inbox answers
   them directly.
5. The row's `email_status` becomes `sent`, `failed` (with `email_error`) or
   `not_configured`. Failures are also logged as warnings.

If someone deletes their account, their saved requests are deleted with it.

Without `DATABASE_URL`, requests are kept in memory for local UI work.

## Configuration

Set these in the server's `.env`. `compose.yaml` passes them to the `api`
container. If `FEATURE_REQUEST_INBOX` or `SMTP_HOST` is missing, requests are
still saved, just not emailed.

| Variable | Example | Notes |
| --- | --- | --- |
| `FEATURE_REQUEST_INBOX` | `ideas@session-smith.com` | The team's dedicated inbox. Any mailbox works, including Gmail. |
| `SMTP_HOST` | `smtp.sendgrid.net` | The provider that *sends* the email. |
| `SMTP_PORT` | `2525` | Defaults to `587`. See the DigitalOcean note below. |
| `SMTP_SECURITY` | `starttls` | `starttls` (default), `ssl` (implicit TLS, usually port 465), or `none`. `none` is only for a local test server and is refused if a username or password is set. |
| `SMTP_USERNAME` | `apikey` | Login for the SMTP provider. |
| `SMTP_PASSWORD` | *(secret)* | An app password or API key. Never a personal password. Never commit it. |
| `SMTP_FROM` | `Session Smith <noreply@session-smith.com>` | Sender address. Defaults to `SMTP_USERNAME`. Most providers require a verified sender or domain. |

Settings are read on every send. After editing `.env`, recreate the API
container (`docker compose up -d api`) so it picks up the new values.

### Our setup: Gmail inbox + Resend

Requests go to a dedicated team Gmail account. They are sent through
[Resend](https://resend.com)'s free plan (100 emails per day). Resend accepts
SMTP on port 2465, which DigitalOcean does not block. The repository is public,
so the inbox address lives only in the droplet's `.env`. Ask Jay for it.

1. Create a Resend account and add the domain `session-smith.com`.
2. Add the DNS records Resend shows to session-smith.com. Wait until Resend
   marks the domain as verified.
3. Create a Resend API key with sending access only.
4. Put these in the droplet's `.env`:

   ```dotenv
   FEATURE_REQUEST_INBOX=<the team Gmail address>
   SMTP_HOST=smtp.resend.com
   SMTP_PORT=2465
   SMTP_SECURITY=ssl
   SMTP_USERNAME=resend
   SMTP_PASSWORD=<the Resend API key>
   SMTP_FROM=Session Smith <noreply@session-smith.com>
   ```

5. Restart the API and send a test request (see "Checking delivery after a
   deploy" below). If the first email lands in Gmail's Spam folder, mark it
   "Not spam".

The app never signs in to the Gmail account; it only sends to it. The Gmail
password stays with the team and never goes in `.env`.

### DigitalOcean Droplets block the usual SMTP ports

DigitalOcean blocks outgoing SMTP on ports 25, 465 and 587 on Droplets by
default ([DigitalOcean docs](https://docs.digitalocean.com/support/why-is-smtp-blocked/)).
On the Droplet, either:

- use a mail provider that also accepts an alternate port such as 2525, with
  `SMTP_SECURITY=starttls` (check your provider's SMTP docs for its ports), or
- ask DigitalOcean support to lift the block for the account.

Sending through Gmail directly (`smtp.gmail.com`) only works on 465/587, so it
will not work from the Droplet while the block is in place. A Gmail address can
still be the receiving `FEATURE_REQUEST_INBOX`.

### Checking delivery after a deploy

1. Sign in with a test account, open **Request a feature**, and send a short test.
2. Check that the email arrives in the inbox.
3. If it does not arrive, check the API logs and the saved row:

```bash
docker compose logs api | grep "Feature request"
docker compose exec -T db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "SELECT id, email_status, email_error, created_at FROM feature_requests ORDER BY created_at DESC LIMIT 5"'
```

A `ConnectionRefusedError` or timeout usually means a blocked port. An
`SMTPAuthenticationError` means the username or password is wrong.

### Local testing with a fake inbox

`compose.mailpit.yaml` adds [Mailpit](https://github.com/axllent/mailpit), a
fake inbox that catches every email locally. Nothing is sent to the internet.
Start the full stack with it:

```bash
docker compose -f compose.yaml -f compose.mailpit.yaml up -d --build
```

Open the app at <http://localhost:8080>, send a request, and read the email at
<http://localhost:8025>. Stop with the same `-f` flags:

```bash
docker compose -f compose.yaml -f compose.mailpit.yaml down
```

The add-on overrides any `SMTP_*` values in `.env`, so real credentials are
never used while testing. Never use it in production.

## Future work

- **Agent triage:** a future agent can read new rows from `feature_requests`
  (and join `app_users` for the sender) to group, label or reply to requests.
  Nothing in this feature depends on email for that.
- **Volume:** `SELECT date_trunc('week', created_at), count(*) FROM
  feature_requests GROUP BY 1 ORDER BY 1` gives requests per week.
- **Retries:** rows with `email_status = 'failed'` are not retried
  automatically yet.
