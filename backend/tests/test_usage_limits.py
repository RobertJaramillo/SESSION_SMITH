"""Spending and rate limits for generation paid by the server's key."""
import os
import unittest
from datetime import datetime, timezone
from unittest.mock import patch
from uuid import uuid4

from fastapi import HTTPException

from backend import usage_limits
from backend.accounts import accounts
from backend.db import postgres_enabled

NOW = datetime(2026, 12, 15, 12, 0, tzinfo=timezone.utc).timestamp()
NEXT_MONTH = datetime(2027, 1, 1, 0, 0, tzinfo=timezone.utc).timestamp()
LIMITS = {
    "HOSTED_USER_MONTHLY_USD": "0.50",
    "HOSTED_GLOBAL_MONTHLY_USD": "0.70",
    "HOSTED_USER_REQUESTS_PER_MINUTE": "3",
}


class UsageLimitTests(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, LIMITS)
        env.start()
        self.addCleanup(env.stop)
        with accounts.transaction() as sql:
            sql("DELETE FROM ai_charges")

    def user(self):
        user_id = uuid4().hex
        if postgres_enabled():
            with accounts.transaction() as sql:
                sql("INSERT INTO app_users(id,email,name,password_hash) VALUES (%s,%s,'U','x')", (user_id, f"{user_id}@example.com"))
        return user_id

    def refused(self, user_id, kind, now):
        with self.assertRaises(HTTPException) as caught:
            usage_limits.reserve(user_id, kind, now=now)
        self.assertEqual(caught.exception.status_code, 429)
        return caught.exception.detail["code"]

    def test_requests_per_minute(self):
        user = self.user()
        for second in range(3):
            usage_limits.reserve(user, "extract", now=NOW + second)
        self.assertEqual(self.refused(user, "extract", NOW + 3), "ai_limit_rate")
        usage_limits.reserve(user, "extract", now=NOW + 61)

    def test_monthly_user_allowance_resets_with_the_month(self):
        user = self.user()
        usage_limits.reserve(user, "world", now=NOW)
        usage_limits.reserve(user, "world", now=NOW + 100)
        self.assertEqual(self.refused(user, "extract", NOW + 200), "ai_limit_user")
        usage_limits.reserve(user, "world", now=NEXT_MONTH)

    def test_global_cap_applies_across_users(self):
        first, second = self.user(), self.user()
        usage_limits.reserve(first, "world", now=NOW)
        usage_limits.reserve(first, "world", now=NOW + 100)
        self.assertEqual(self.refused(second, "world", NOW + 200), "ai_limit_global")

    def test_success_is_charged_what_it_cost(self):
        user = self.user()
        charge = usage_limits.reserve(user, "world", now=NOW)
        usage_limits.settle(charge, succeeded=True, cost=0.03)
        self.assertAlmostEqual(usage_limits.summary(user, now=NOW)["spentUsd"], 0.03)

    def test_failure_or_unknown_cost_keeps_the_estimate(self):
        user = self.user()
        for second, (succeeded, cost) in enumerate([(False, 0.01), (True, 0.0)]):
            charge = usage_limits.reserve(user, "prep", now=NOW + second)
            usage_limits.settle(charge, succeeded=succeeded, cost=cost)
        self.assertAlmostEqual(usage_limits.summary(user, now=NOW)["spentUsd"], 0.10)

    def test_released_reservation_costs_nothing(self):
        user = self.user()
        usage_limits.release(usage_limits.reserve(user, "world", now=NOW))
        self.assertEqual(usage_limits.summary(user, now=NOW)["spentUsd"], 0)

    def test_only_the_server_key_is_limited(self):
        class Provider:
            def __init__(self, name):
                self.name = name

        self.assertTrue(usage_limits.is_hosted(Provider("openai"), {}))
        self.assertFalse(usage_limits.is_hosted(Provider("openai"), {"X-Session-Smith-Provider": "openai"}))
        self.assertFalse(usage_limits.is_hosted(Provider("demo"), {}))


@unittest.skipUnless(postgres_enabled(), "DATABASE_URL is not configured")
class HostedEndpointTests(unittest.TestCase):
    def test_refused_request_saves_nothing_and_success_records_real_cost(self):
        import asyncio
        import json

        import backend.app as api
        from backend.llm_provider import DemoProvider
        from backend.tests._asgi_client import request_raw

        class PaidDemo(DemoProvider):
            name = "openai"

        async def scenario():
            async def call(method, path, body=None, cookie="", expected=200):
                code, headers, raw = await request_raw(method, path, body=body, headers={"cookie": cookie}, client="usage-test")
                response = json.loads(raw)
                self.assertEqual(code, expected, response)
                return response.get("data", response.get("error")), headers.get("set-cookie", "").split(";")[0]

            _, cookie = await call("POST", "/v1/auth/register", {"name": "U", "email": f"{uuid4().hex}@example.com", "password": "strong-password-x"})
            campaign, _ = await call("POST", "/v1/campaigns", {"name": "Paid"}, cookie, 201)
            cid = campaign["campaignId"]
            note = {"content": "The council raised taxes.", "sessionNumber": "1"}
            with patch.object(api, "_provider_for_request", lambda *_: PaidDemo()):
                with patch.dict(os.environ, {"HOSTED_USER_MONTHLY_USD": "0"}):
                    error, _ = await call("POST", f"/v1/campaigns/{cid}/notes", note, cookie, 429)
                    self.assertEqual(error["code"], "ai_limit_user")
                    await call("POST", f"/v1/campaigns/{cid}/prep-jobs", {}, cookie, 429)
                    await call("POST", f"/v1/campaigns/{cid}/build-world", {}, cookie, 429)
                workspace, _ = await call("GET", f"/v1/campaigns/{cid}/workspace", cookie=cookie)
                self.assertEqual(workspace["sessionDocCount"], 0)
                await call("POST", f"/v1/campaigns/{cid}/notes", note, cookie, 202)
            usage, _ = await call("GET", "/v1/usage", cookie=cookie)
            # The stand-in reports no price, so the estimate is what gets charged.
            self.assertAlmostEqual(usage["spentUsd"], 0.02)
            with accounts.transaction() as sql:
                row = sql("SELECT actual_usd FROM ai_charges ORDER BY created_at DESC LIMIT 1").fetchone()
            self.assertIsNotNone(row["actual_usd"])

        with patch.dict(os.environ, LIMITS):
            with accounts.transaction() as sql:
                sql("DELETE FROM ai_charges")
            asyncio.run(scenario())

    def test_a_users_own_key_is_never_limited_or_charged(self):
        import asyncio
        import json

        import backend.app as api
        from backend.llm_provider import DemoProvider
        from backend.tests._asgi_client import request_raw

        keys_used = []

        class PaidDemo(DemoProvider):
            name = "openai"

        def stand_in(name, **kwargs):
            # Replaces only the network client; the real provider selection runs.
            keys_used.append(kwargs.get("api_key"))
            return PaidDemo()

        async def scenario():
            own_key = {"x-session-smith-provider": "openai", "x-session-smith-api-key": "test-users-own-key"}

            async def call(method, path, body=None, cookie="", expected=200, extra=None):
                code, headers, raw = await request_raw(method, path, body=body, headers={"cookie": cookie, **(extra or {})}, client="byok-test")
                response = json.loads(raw)
                self.assertEqual(code, expected, response)
                return response.get("data"), headers.get("set-cookie", "").split(";")[0]

            account, cookie = await call("POST", "/v1/auth/register", {"name": "U", "email": f"{uuid4().hex}@example.com", "password": "strong-password-x"})
            campaign, _ = await call("POST", "/v1/campaigns", {"name": "Own key"}, cookie, 201)
            cid = campaign["campaignId"]
            nothing_allowed = {"HOSTED_USER_MONTHLY_USD": "0", "HOSTED_GLOBAL_MONTHLY_USD": "0", "HOSTED_USER_REQUESTS_PER_MINUTE": "0"}
            with patch.object(api, "get_provider", stand_in), patch.dict(os.environ, nothing_allowed):
                for path, body in (("notes", {"content": "Taxes rose.", "sessionNumber": "1"}), ("prep-jobs", {}), ("build-world", {})):
                    await call("POST", f"/v1/campaigns/{cid}/{path}", body, cookie, 202, own_key)
            with accounts.transaction() as sql:
                charged = sql("SELECT COUNT(*) AS total FROM ai_charges WHERE user_id=%s", (account["id"],)).fetchone()["total"]
            self.assertEqual(charged, 0)
            self.assertEqual(keys_used, ["test-users-own-key"] * 3)

        asyncio.run(scenario())


if __name__ == "__main__":
    unittest.main()
