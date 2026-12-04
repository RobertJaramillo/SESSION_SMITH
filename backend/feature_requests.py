"""In-app "Request a feature" box: store each request, then email the team inbox.

The stored row is the durable record (and what a future triage agent would
read); the email is the notification. Delivery runs after the response is sent,
so a slow or unavailable SMTP server never blocks the user, and a failed
delivery is recorded on the row instead of losing the request.

Configure the destination with FEATURE_REQUEST_INBOX and SMTP with the
variables documented in backend/mailer.py and docs/FEATURE_REQUESTS.md.
"""

from __future__ import annotations

import logging
import os
import time
from collections import defaultdict, deque
from datetime import datetime, timezone
from threading import Lock
from typing import Any
from uuid import uuid4

from fastapi import APIRouter, BackgroundTasks, HTTPException, Request, status
from fastapi.responses import JSONResponse

from backend import mailer
from backend.accounts import public
from backend.db import connect, postgres_enabled
from backend.models.requests import FeatureRequestCreate

logger = logging.getLogger("session_smith.feature_requests")
router = APIRouter(prefix="/v1")

# Per-user limit that keeps the inbox usable. In-process, like the login
# limiter in access.py; the deployment runs a single API worker.
RATE_LIMIT_COUNT = 5
RATE_LIMIT_WINDOW_SECONDS = 15 * 60
_recent: dict[str, deque[float]] = defaultdict(deque)
_recent_lock = Lock()

# Development fallback when DATABASE_URL is not configured.
memory_store: list[dict[str, Any]] = []
_memory_lock = Lock()


def _within_rate_limit(user_id: str) -> bool:
    now = time.monotonic()
    with _recent_lock:
        for key in [key for key, stamps in _recent.items() if not stamps or stamps[-1] < now - RATE_LIMIT_WINDOW_SECONDS]:
            del _recent[key]
        stamps = _recent[user_id]
        while stamps and stamps[0] < now - RATE_LIMIT_WINDOW_SECONDS:
            stamps.popleft()
        if len(stamps) >= RATE_LIMIT_COUNT:
            return False
        stamps.append(now)
        return True


def reset_rate_limit() -> None:
    """Test hook: forget recent submissions."""
    with _recent_lock:
        _recent.clear()


def _save(record: dict[str, Any]) -> None:
    if postgres_enabled():
        with connect() as connection:
            connection.execute(
                "INSERT INTO feature_requests (id, user_id, message, page, created_at) VALUES (%s, %s, %s, %s, %s)",
                (record["id"], record["userId"], record["message"], record["page"], record["createdAt"]),
            )
        return
    with _memory_lock:
        memory_store.append(dict(record, emailStatus="pending", emailError=None))


def _record_delivery(request_id: str, email_status: str, error: str | None = None) -> None:
    error = error[:500] if error else None
    if postgres_enabled():
        with connect() as connection:
            connection.execute(
                "UPDATE feature_requests SET email_status=%s, email_error=%s, "
                "emailed_at=CASE WHEN %s='sent' THEN now() ELSE NULL END WHERE id=%s",
                (email_status, error, email_status, request_id),
            )
        return
    with _memory_lock:
        for record in memory_store:
            if record["id"] == request_id:
                record.update(emailStatus=email_status, emailError=error)


def _subject(message: str) -> str:
    first_line = " ".join(message.splitlines()[0].split()) if message else ""
    if len(first_line) > 70:
        first_line = first_line[:69].rstrip() + "…"
    return f"[Session Smith] Feature request: {first_line}"


def _body(record: dict[str, Any], user: dict[str, Any]) -> str:
    return (
        "Someone submitted a feature request from Session Smith.\n\n"
        f"From:       {' '.join(str(user.get('name', '')).split())} <{user.get('email', '')}>\n"
        f"User ID:    {user.get('id', '')}\n"
        f"Page:       {record['page'] or '(not provided)'}\n"
        f"Submitted:  {record['createdAt'].strftime('%Y-%m-%d %H:%M UTC')}\n"
        f"Request ID: {record['id']}\n\n"
        "Request\n"
        "-------\n"
        f"{record['message']}\n\n"
        "Reply to this email to answer the person who sent it.\n"
    )


def deliver(record: dict[str, Any], user: dict[str, Any]) -> None:
    """Email one stored request to the team inbox and record the outcome."""
    inbox = os.getenv("FEATURE_REQUEST_INBOX", "").strip()
    try:
        if not inbox:
            raise mailer.MailNotConfigured("FEATURE_REQUEST_INBOX is not set.")
        mailer.send_email(
            to=inbox,
            subject=_subject(record["message"]),
            body=_body(record, user),
            reply_to=user.get("email") or None,
        )
    except mailer.MailNotConfigured as error:
        logger.warning("Feature request %s was saved but not emailed: %s", record["id"], error)
        _record_delivery(record["id"], "not_configured", str(error))
        return
    except Exception as error:  # SMTP, TLS, DNS or configuration failure
        logger.warning("Feature request %s was saved but email delivery failed: %s", record["id"], error)
        _record_delivery(record["id"], "failed", f"{type(error).__name__}: {error}")
        return
    _record_delivery(record["id"], "sent")


@router.post("/feature-requests")
def create_feature_request(payload: FeatureRequestCreate, request: Request, background_tasks: BackgroundTasks) -> Any:
    user = request.state.user
    if not _within_rate_limit(user["id"]):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail={
                "code": "feature_request_rate_limited",
                "message": "You have sent several requests in a short time. Please try again in a few minutes.",
            },
        )
    record = {
        "id": f"feature_{uuid4().hex[:12]}",
        "userId": user["id"],
        "message": payload.message,
        "page": payload.page,
        "createdAt": datetime.now(timezone.utc),
    }
    _save(record)
    background_tasks.add_task(deliver, record, public(user))
    return JSONResponse(
        status_code=status.HTTP_201_CREATED,
        content={"data": {"id": record["id"], "status": "received"}},
    )
