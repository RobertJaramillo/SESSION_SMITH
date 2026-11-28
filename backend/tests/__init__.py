"""Test package init.

Runs before any test submodule is imported, so it's the one place that's
guaranteed to win the race against import order: test files import
`backend.app` directly (or via `_asgi_client`) in whatever order unittest
discovers them, and `backend.app` reads LLM_PROVIDER from the environment at
import time. Force the deterministic DemoProvider here so a developer's local
.env (loaded by backend/db.py) can never make `python -m unittest` silently
place real LLM API calls. `setdefault` still lets an explicitly-exported env
var override this for a one-off manual run.
"""

import os

os.environ.setdefault("LLM_PROVIDER", "demo")

# Authentication tests opt into Firebase with mocks; never inherit live mode.
os.environ["AUTH_PROVIDER"] = "local"

# backend/auth.py gates /v1/* when Google OAuth credentials are configured, and
# backend/db.py's load_dotenv() would pull them from the developer's .env.
# Blank values set first make load_dotenv leave them alone, so the gate stays
# off for unittest runs too (conftest.py does the same for pytest).
os.environ.setdefault("GOOGLE_CLIENT_ID", "")
os.environ.setdefault("GOOGLE_CLIENT_SECRET", "")
