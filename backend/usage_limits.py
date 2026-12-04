"""Limits on generation paid for by the server's own key (docs/USAGE_LIMITS.md)."""
from __future__ import annotations

import os
import time
from collections.abc import Mapping
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from fastapi import HTTPException

from backend.accounts import accounts
from backend.db import connect, postgres_enabled

# Held against the allowance until the job's real cost is known.
ESTIMATE_USD = {"extract": 0.02, "prep": 0.05, "world": 0.25}
_LOCK_KEY = 728_114
_SPENT = "SELECT COALESCE(SUM(COALESCE(actual_usd, reserved_usd)), 0) AS total FROM ai_charges WHERE created_at >= %s"


def is_hosted(provider: Any, headers: Mapping[str, str]) -> bool:
    """True when the server's key pays: a live provider and no user-supplied key."""
    return getattr(provider, "name", None) == "openai" and not headers.get("X-Session-Smith-Provider")


def _setting(name: str, default: float) -> float:
    return float(os.getenv(name) or default)


def _month(now: float) -> tuple[float, float]:
    """Start of this calendar month and of the next, in UTC."""
    date = datetime.fromtimestamp(now, timezone.utc)
    start = datetime(date.year, date.month, 1, tzinfo=timezone.utc)
    end = datetime(date.year + (date.month == 12), date.month % 12 + 1, 1, tzinfo=timezone.utc)
    return start.timestamp(), end.timestamp()


def _refuse(code: str, message: str) -> None:
    raise HTTPException(429, detail={"code": code, "message": f"AI usage limit: {message}"})


def reserve(user_id: str, kind: str, now: float | None = None) -> str:
    """Hold this job's estimated cost, or refuse with 429. Returns a charge id."""
    now = time.time() if now is None else now
    estimate = ESTIMATE_USD[kind]
    start, _ = _month(now)
    charge_id = uuid4().hex
    with accounts.transaction() as sql:
        if postgres_enabled():
            # Serialize check-then-insert so two requests can't share the last of an allowance.
            sql("SELECT pg_advisory_xact_lock(%s)", (_LOCK_KEY,))
        recent = sql("SELECT COUNT(*) AS total FROM ai_charges WHERE user_id=%s AND created_at > %s", (user_id, now - 60)).fetchone()["total"]
        if recent >= _setting("HOSTED_USER_REQUESTS_PER_MINUTE", 5):
            _refuse("ai_limit_rate", "too many AI requests. Wait a minute and try again.")
        mine = float(sql(_SPENT + " AND user_id=%s", (start, user_id)).fetchone()["total"])
        # The tolerance keeps float rounding from refusing a request that exactly fits.
        if mine + estimate > _setting("HOSTED_USER_MONTHLY_USD", 1.0) + 1e-9:
            _refuse("ai_limit_user", "your monthly allowance is used up. It resets on the 1st, or connect your own key.")
        everyone = float(sql(_SPENT, (start,)).fetchone()["total"])
        if everyone + estimate > _setting("HOSTED_GLOBAL_MONTHLY_USD", 20.0) + 1e-9:
            _refuse("ai_limit_global", "hosted AI is paused for the rest of the month. You can connect your own key.")
        sql("INSERT INTO ai_charges(id,user_id,created_at,reserved_usd) VALUES (%s,%s,%s,%s)", (charge_id, user_id, now, estimate))
    return charge_id


def release(charge_id: str) -> None:
    """Drop a reservation for a job that never started."""
    with accounts.transaction() as sql:
        sql("DELETE FROM ai_charges WHERE id=%s", (charge_id,))


def settle(charge_id: str, *, succeeded: bool, cost: float) -> None:
    with accounts.transaction() as sql:
        reserved = float(sql("SELECT reserved_usd FROM ai_charges WHERE id=%s", (charge_id,)).fetchone()["reserved_usd"])
        # A failed or unpriced call may still have been billed, so don't undercharge it.
        actual = cost if succeeded and cost > 0 else max(reserved, cost)
        sql("UPDATE ai_charges SET actual_usd=%s WHERE id=%s", (actual, charge_id))


def settle_job(charge_id: str, job_id: str) -> None:
    """Settle from what the finished job recorded in PostgreSQL."""
    with connect() as connection:
        job = connection.execute("SELECT status FROM ai_jobs WHERE id=%s", (job_id,)).fetchone()
        cost = connection.execute("SELECT COALESCE(SUM(estimated_cost_usd), 0) AS total FROM usage_events WHERE job_id=%s", (job_id,)).fetchone()["total"]
    settle(charge_id, succeeded=bool(job) and job["status"] == "succeeded", cost=float(cost))


def summary(user_id: str, now: float | None = None) -> dict[str, Any]:
    start, end = _month(time.time() if now is None else now)
    with accounts.transaction() as sql:
        spent = float(sql(_SPENT + " AND user_id=%s", (start, user_id)).fetchone()["total"])
    return {
        "spentUsd": round(spent, 4),
        "limitUsd": _setting("HOSTED_USER_MONTHLY_USD", 1.0),
        "resetsAt": datetime.fromtimestamp(end, timezone.utc).isoformat().replace("+00:00", "Z"),
    }
