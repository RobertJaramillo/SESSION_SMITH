# Session Smith

Session Smith is an AI-assisted campaign copilot for tabletop role-playing game
masters. It helps a GM build a campaign world, turn session notes into proposed
canon updates, review those proposals, and generate session-prep drafts from
approved campaign memory.

The core rule is simple: **the AI can propose; the GM decides what becomes
canon.** Raw notes, pending proposals, and approved canon are kept separate.

## What you can do

- Register, sign in, and organize campaigns with explicit ownership.
- Add friends and invite players or viewers to your campaigns.
- Build a world across 18 categories, then review and seal it.
- Submit session notes and receive proposed canon updates.
- Approve, edit, or reject proposals before they affect campaign memory.
- Generate and approve session-prep drafts using approved canon.
- Export a sealed world's canon as Markdown or PDF.
- Send the team a feature idea from the in-app **Request a feature** box.

## Stack

- React + Vite frontend
- FastAPI (Python) backend
- PostgreSQL for durable campaign data
- Docker Compose for the local full stack
- A provider-agnostic AI layer with an offline demo provider and optional OpenAI
  provider

## Quick start

### Prerequisites

Install and start [Docker](https://www.docker.com/products/docker-desktop/)
with Docker Compose v2. No API key is required for the default demo mode.

### Start the app

From the repository root, run:

```bash
./run
```

The script checks Docker, starts the Compose stack, applies migrations, and seeds
the demo campaign. Once it is ready, visit <http://localhost:8080>.

When prompted for an OpenAI API key, either enter one to use live AI generation
or press Enter to use the built-in, offline deterministic demo provider. The
key, if provided, is saved only to the gitignored `.env` file.

Useful lifecycle commands:

```bash
./run down    # stop the containers; retain PostgreSQL data
./run reset   # stop containers, remove the local database volume, and rebuild
docker compose logs -f api  # follow backend logs
```

`./run reset` permanently removes the local Docker database volume. Use it only
when you want a fresh local environment.

## Run the tests

Create the backend virtual environment once:

```bash
python3 -m venv backend/.venv
backend/.venv/bin/pip install -r backend/requirements.txt
```

Then run either the full suite or a single layer:

```bash
./test
./test backend
./test frontend
```

Tests use the offline demo provider and frontend mocks, so they do not make
live AI calls. Some PostgreSQL-backed backend tests self-skip unless
`DATABASE_URL` is configured.

## Local development without the full stack

For UI-only work, explicitly enable browser mocks (these do not provide real accounts or sharing):

```bash
cd frontend
npm install
VITE_USE_MOCKS=true npm run dev -- --port 5173
```

For the FastAPI backend's in-memory development mode, use the virtual
environment created above:

```bash
backend/.venv/bin/uvicorn backend.app:app --reload --port 8000
```

To use PostgreSQL while developing outside Docker Compose, first start the
database and run the migrations:

```bash
docker compose up -d db
export DATABASE_URL='postgresql://campaign_app:change-me-local-only@localhost:5432/campaign_orchestration'
backend/.venv/bin/python -m backend.migrate
backend/.venv/bin/python -m backend.seed_demo
backend/.venv/bin/uvicorn backend.app:app --reload --port 8000
```

Then start Vite with the real API enabled; its development proxy forwards `/v1`
requests to port 8000:

```bash
cd frontend
VITE_USE_MOCKS=false npm run dev -- --port 5173
```

## Accounts and sharing

Create an account from the sign-in page. Use **Friends & invitations** on the
dashboard for friend requests and incoming campaign invitations. Campaign owners
invite people and manage members in **Campaign Settings**. Invitations are delivered
in-app, including to people who register later with the invited email; no invitation
emails are sent. See [accounts and sharing](docs/ACCOUNTS_AND_SHARING.md) for roles,
persistence, and migrating existing campaigns.

## AI providers

The default `LLM_PROVIDER=demo` mode is offline and deterministic. It is useful
for demos, development, and tests, but its generated content is intentionally
simple. To use OpenAI, set these values in `.env` or the environment:

```dotenv
LLM_PROVIDER=openai
OPENAI_API_KEY=your_api_key_here
```

The `./run` helper can configure both values interactively. Do not commit `.env`
or API keys.

For the in-app private-beta experience, see [BYOK onboarding](docs/BYOK_ONBOARDING.md).
It explains the session-only OpenAI key flow, Gemini's current status, and why a
future hosted-AI subscription needs hard usage limits.

## Feature requests

The **Request a feature** button saves each idea and emails it to a dedicated
team inbox. Set `FEATURE_REQUEST_INBOX` and the `SMTP_*` variables to turn email
on; without them, requests are only saved. DigitalOcean blocks the usual SMTP
ports, so read [Feature requests](docs/FEATURE_REQUESTS.md) before deploying.

## Managed authentication

Firebase Authentication adds email verification and password recovery while keeping
Google sign-in and existing campaign accounts. See [Firebase setup and migration](docs/FIREBASE_AUTH.md).
Activation requires Firebase project configuration and the explicit account migration.
`AUTH_PROVIDER=local` remains available for offline development.

## Google Sign-In

Accounts are required for campaign access. Email/password sign-in works by
default; configuring `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET` also enables
"Continue with Google". Both methods use the same persistent account and session,
so campaign ownership, friends and invitations work with either sign-in method.
To link an existing email/password account, sign in with its password and use
"Connect Google account" in Settings with the same verified Google email. Subsequent
Google sign-ins use Google's stable subject ID, preserving ownership even when a
Google profile email changes. Google-only accounts have no usable password;
password recovery and password setup for these accounts are not yet available.
Apply migrations (including `007_accounts_and_sharing.sql` and
`008_google_identities.sql`) before starting an existing database. Existing
unowned demo campaigns remain inaccessible; accounts create their own campaigns.

1. In [Google Cloud Console](https://console.cloud.google.com/apis/credentials),
   create (or pick) a project, then **Create credentials → OAuth client ID**.
2. If prompted, configure the **OAuth consent screen** first (External is fine
   for testing; add yourself as a test user while the app is unpublished).
3. Application type: **Web application**. Under **Authorized redirect URIs**
   add both of these (register both — one per way you run the app locally):
   - `http://localhost:5173/auth/google/callback` — manual dev (`npm run dev`
     + `uvicorn`, per "Local development without the full stack" above)
   - `http://localhost:8080/auth/google/callback` — `./run` / Docker Compose
4. Copy the generated **Client ID** and **Client secret** into `.env`:

   ```dotenv
   GOOGLE_CLIENT_ID=your_client_id.apps.googleusercontent.com
   GOOGLE_CLIENT_SECRET=your_client_secret
   SESSION_SECRET=some_long_random_string
   ```

   `SESSION_SECRET` signs the session cookie — generate one with
   `openssl rand -hex 32`. If you leave it unset the app still works, but a
   restart invalidates pending OAuth handshakes. Account sessions remain in the database.
5. Restart the stack (`./run`, or restart `uvicorn` for manual dev). Signing
   in with a Google account that isn't an approved test user (while the
   consent screen is unpublished) will be rejected by Google, not by this app.

## Repository guide

| Path | Purpose |
| --- | --- |
| `frontend/` | React/Vite application and frontend tests |
| `backend/` | FastAPI API, AI workflows, migrations, and backend tests |
| `backend/evaluation/` | Evaluation pipeline, datasets, and reports |
| `docs/AI_ARCHITECTURE.md` | AI design: retrieval, prompting, validation, and GM review |
| `docs/DATA_MODEL.md` | Campaign-memory data model |
| `docs/KNOWN_LIMITATIONS.md` | Current gaps and scaling limits |
| `docs/FEATURE_REQUESTS.md` | Request-a-feature flow, inbox/SMTP setup, and delivery checks |
| [Droplet deployment](docs/DROPLET_DEPLOYMENT.md) | Production configuration, backups, Firebase cutover, and deployment verification |
| `scripts/` | PostgreSQL backup, restore, and Markdown-to-PDF utilities |
| `session-notes/` | Example campaign session notes |

## Documentation note

`docs/SOFTWARE_ARCHITECTURE.md` describes a longer-term DigitalOcean deployment
target that uses Go services and a separate worker. The runnable code in this
repository currently uses Python/FastAPI and executes AI jobs through its
backend workflow implementation. Treat the code and `compose.yaml` as the
source of truth for local setup.

## License

See [LICENSE](LICENSE).

### Canon visibility

Raw notes, World Builder inputs, and pending AI proposals are owner-only.
Approving a proposal defaults to **Private — owner only**; the owner may choose
**Shared with players** during review or change it later in the canon browser.
Players receive only shared canon from the API and cannot change visibility.
Private canon remains available to the owner's AI prep and exports.

Migration `011_canon_visibility.sql` makes existing canon private until explicitly
shared. The Docker stack applies migrations on startup; rebuild with
`docker compose up -d --build`. For manual development, run
`python -m backend.migrate` before starting the updated API.
Changing shared canon back to private removes it from subsequent player requests;
it cannot retract information players have already seen or copied.
