"""The in-app "Request a feature" box: storage, email delivery and abuse limits."""
import asyncio
import json
import os
import smtplib
import unittest
from email.message import EmailMessage
from unittest.mock import patch
from uuid import uuid4

import backend.feature_requests as feature_requests
from backend import mailer
from backend.db import connect, postgres_enabled
from backend.tests._asgi_client import request_raw

MAIL_ENV = {
    "FEATURE_REQUEST_INBOX": "ideas@example.com",
    "SMTP_HOST": "smtp.example.com",
    "SMTP_PORT": "587",
    "SMTP_SECURITY": "starttls",
    "SMTP_USERNAME": "bot@example.com",
    "SMTP_PASSWORD": "app-password",
    "SMTP_FROM": "Session Smith <bot@example.com>",
}
NO_MAIL_ENV = {key: "" for key in MAIL_ENV}


class FakeSMTP:
    """Stands in for smtplib.SMTP/SMTP_SSL and records what would be sent."""

    instances: list["FakeSMTP"] = []
    fail_with: Exception | None = None

    def __init__(self, host, port, timeout=None, context=None):
        self.host, self.port, self.context = host, port, context
        self.calls: list[str] = []
        self.sent: list[EmailMessage] = []
        FakeSMTP.instances.append(self)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def starttls(self, context=None):
        self.calls.append("starttls")

    def login(self, username, password):
        self.calls.append(f"login:{username}")

    def send_message(self, message):
        if FakeSMTP.fail_with:
            raise FakeSMTP.fail_with
        self.sent.append(message)


def _clear_login_rate_limit():
    from backend.access import AccountAccessMiddleware
    from backend.app import app

    middleware = app.middleware_stack
    while middleware is not None:
        if isinstance(middleware, AccountAccessMiddleware):
            middleware.attempts.clear()
        middleware = getattr(middleware, "app", None)


class FeatureRequestApiTests(unittest.TestCase):
    def setUp(self):
        _clear_login_rate_limit()
        feature_requests.reset_rate_limit()
        FakeSMTP.instances = []
        FakeSMTP.fail_with = None
        # Exercise the in-memory store so these tests are independent of a database.
        storage = patch.object(feature_requests, "postgres_enabled", return_value=False)
        storage.start()
        self.addCleanup(storage.stop)
        for name in ("SMTP", "SMTP_SSL"):
            fake = patch.object(mailer.smtplib, name, FakeSMTP)
            fake.start()
            self.addCleanup(fake.stop)
        with feature_requests._memory_lock:
            feature_requests.memory_store.clear()

    def env(self, values):
        patcher = patch.dict(os.environ, values)
        patcher.start()
        self.addCleanup(patcher.stop)

    async def sign_up(self, name="Ideas GM"):
        email = f"{uuid4().hex}@example.com"
        code, headers, raw = await request_raw(
            "POST", "/v1/auth/register", body={"name": name, "email": email, "password": "strong-password"},
        )
        self.assertEqual(code, 200, raw)
        return json.loads(raw)["data"], headers["set-cookie"].split(";")[0]

    async def submit(self, cookie, body, expected=201):
        code, _, raw = await request_raw("POST", "/v1/feature-requests", body=body, headers={"cookie": cookie})
        response = json.loads(raw)
        self.assertEqual(code, expected, response)
        return response

    def test_requires_a_signed_in_user(self):
        async def scenario():
            await self.submit("", {"message": "Dice roller"}, expected=401)

        asyncio.run(scenario())
        self.assertEqual(feature_requests.memory_store, [])

    def test_request_is_saved_and_emailed_to_the_team_inbox(self):
        self.env(MAIL_ENV)

        async def scenario():
            user, cookie = await self.sign_up()
            response = await self.submit(cookie, {
                "message": "  Initiative tracker for combat\nShow turn order on the session prep page.  ",
                "page": "/campaigns/abc/session-prep",
            })
            return user, response

        user, response = asyncio.run(scenario())
        self.assertEqual(response["data"]["status"], "received")
        [record] = feature_requests.memory_store
        self.assertEqual(record["id"], response["data"]["id"])
        self.assertEqual(record["userId"], user["id"])
        self.assertEqual(record["emailStatus"], "sent")

        [smtp] = FakeSMTP.instances
        self.assertEqual((smtp.host, smtp.port), ("smtp.example.com", 587))
        self.assertEqual(smtp.calls, ["starttls", "login:bot@example.com"])
        [message] = smtp.sent
        self.assertEqual(message["To"], "ideas@example.com")
        self.assertEqual(message["From"], "Session Smith <bot@example.com>")
        self.assertEqual(message["Reply-To"], user["email"])
        self.assertEqual(message["Subject"], "[Session Smith] Feature request: Initiative tracker for combat")
        body = message.get_content()
        self.assertIn("Initiative tracker for combat\nShow turn order on the session prep page.", body)
        self.assertIn(f"Ideas GM <{user['email']}>", body)
        self.assertIn("/campaigns/abc/session-prep", body)
        self.assertIn(record["id"], body)
        self.assertNotIn("password", body.lower())

    def test_blank_or_oversized_requests_are_rejected(self):
        self.env(MAIL_ENV)

        async def scenario():
            _, cookie = await self.sign_up()
            await self.submit(cookie, {"message": "   \n  "}, expected=422)
            await self.submit(cookie, {"message": "x" * 4001}, expected=422)
            await self.submit(cookie, {}, expected=422)

        asyncio.run(scenario())
        self.assertEqual(feature_requests.memory_store, [])
        self.assertEqual(FakeSMTP.instances, [])

    def test_only_app_paths_are_kept_as_page_context(self):
        self.env(NO_MAIL_ENV)

        async def scenario():
            _, cookie = await self.sign_up()
            for page in ("https://evil.example/phish", "//evil.example", "javascript:alert(1)"):
                await self.submit(cookie, {"message": "Idea", "page": page})

        with self.assertLogs("session_smith.feature_requests", "WARNING"):
            asyncio.run(scenario())
        self.assertEqual([record["page"] for record in feature_requests.memory_store], ["", "", ""])

    def test_request_is_kept_when_email_is_not_configured(self):
        self.env(NO_MAIL_ENV)

        async def scenario():
            _, cookie = await self.sign_up()
            await self.submit(cookie, {"message": "Export to Foundry VTT"})

        with self.assertLogs("session_smith.feature_requests", "WARNING"):
            asyncio.run(scenario())
        [record] = feature_requests.memory_store
        self.assertEqual(record["emailStatus"], "not_configured")
        self.assertEqual(FakeSMTP.instances, [])

    def test_delivery_failure_is_recorded_without_failing_the_user(self):
        self.env(MAIL_ENV)
        FakeSMTP.fail_with = smtplib.SMTPAuthenticationError(535, b"5.7.8 Username and Password not accepted")

        async def scenario():
            _, cookie = await self.sign_up()
            await self.submit(cookie, {"message": "Map uploads"})

        with self.assertLogs("session_smith.feature_requests", "WARNING"):
            asyncio.run(scenario())
        [record] = feature_requests.memory_store
        self.assertEqual(record["emailStatus"], "failed")
        self.assertIn("SMTPAuthenticationError", record["emailError"])
        self.assertNotIn("app-password", record["emailError"])

    def test_each_user_is_rate_limited(self):
        self.env(NO_MAIL_ENV)

        async def scenario():
            _, cookie = await self.sign_up()
            _, other = await self.sign_up("Other GM")
            with self.assertLogs("session_smith.feature_requests", "WARNING"):
                for index in range(feature_requests.RATE_LIMIT_COUNT):
                    await self.submit(cookie, {"message": f"Idea {index}"})
            limited = await self.submit(cookie, {"message": "One more"}, expected=429)
            self.assertEqual(limited["error"]["code"], "feature_request_rate_limited")
            with self.assertLogs("session_smith.feature_requests", "WARNING"):
                await self.submit(other, {"message": "A different person"})

        asyncio.run(scenario())
        self.assertEqual(len(feature_requests.memory_store), feature_requests.RATE_LIMIT_COUNT + 1)


class FeatureRequestEmailTests(unittest.TestCase):
    def setUp(self):
        FakeSMTP.instances = []
        FakeSMTP.fail_with = None
        for name in ("SMTP", "SMTP_SSL"):
            fake = patch.object(mailer.smtplib, name, FakeSMTP)
            fake.start()
            self.addCleanup(fake.stop)

    def record(self, message="Add dice"):
        from datetime import datetime, timezone
        return {"id": "feature_test", "userId": "u1", "message": message, "page": "", "createdAt": datetime.now(timezone.utc)}

    def test_user_text_cannot_add_email_headers(self):
        user = {"id": "u1", "name": "Eve\r\nBcc: victim@example.com", "email": "eve@example.com"}
        with patch.dict(os.environ, MAIL_ENV), \
                patch.object(feature_requests, "_record_delivery") as recorded:
            feature_requests.deliver(self.record("Add dice\r\nBcc: victim@example.com\n\nmore"), user)
        recorded.assert_called_once_with("feature_test", "sent")
        [message] = FakeSMTP.instances[0].sent
        self.assertIsNone(message["Bcc"])
        self.assertEqual(message["Subject"], "[Session Smith] Feature request: Add dice")
        self.assertEqual(message.get_all("To"), ["ideas@example.com"])

    def test_long_first_lines_are_shortened_in_the_subject(self):
        subject = feature_requests._subject("word " * 40)
        self.assertLessEqual(len(subject), len("[Session Smith] Feature request: ") + 70)
        self.assertTrue(subject.endswith("…"))

    def test_implicit_tls_uses_smtp_ssl(self):
        env = {**MAIL_ENV, "SMTP_PORT": "465", "SMTP_SECURITY": "ssl"}
        with patch.dict(os.environ, env):
            mailer.send_email(to="ideas@example.com", subject="Hi", body="Body")
        [smtp] = FakeSMTP.instances
        self.assertEqual(smtp.port, 465)
        self.assertIsNotNone(smtp.context)
        self.assertEqual(smtp.calls, ["login:bot@example.com"])

    def test_credentials_are_never_sent_without_tls(self):
        with patch.dict(os.environ, {**MAIL_ENV, "SMTP_SECURITY": "none"}):
            with self.assertRaises(mailer.MailConfigError):
                mailer.send_email(to="ideas@example.com", subject="Hi", body="Body")
        self.assertEqual(FakeSMTP.instances, [])

    def test_missing_host_means_not_configured(self):
        with patch.dict(os.environ, NO_MAIL_ENV):
            with self.assertRaises(mailer.MailNotConfigured):
                mailer.smtp_config()

    def test_invalid_settings_are_reported(self):
        for override in ({"SMTP_PORT": "abc"}, {"SMTP_SECURITY": "tls1.0"}, {"SMTP_FROM": "", "SMTP_USERNAME": "", "SMTP_PASSWORD": ""}):
            with self.subTest(override=override), patch.dict(os.environ, {**MAIL_ENV, **override}):
                with self.assertRaises(mailer.MailConfigError):
                    mailer.smtp_config()


@unittest.skipUnless(postgres_enabled(), "DATABASE_URL is not configured")
class FeatureRequestPostgresTests(unittest.TestCase):
    def test_saved_request_records_delivery_status(self):
        from datetime import datetime, timezone
        user_id = uuid4().hex
        with connect() as connection:
            connection.execute(
                "INSERT INTO app_users (id, email, name, password_hash) VALUES (%s, %s, %s, 'x')",
                (user_id, f"{user_id}@example.com", "Postgres GM"),
            )
        record = {"id": f"feature_{uuid4().hex[:12]}", "userId": user_id, "message": "Persist me",
                  "page": "/campaigns", "createdAt": datetime.now(timezone.utc)}
        feature_requests._save(record)
        feature_requests._record_delivery(record["id"], "sent")
        with connect() as connection:
            row = connection.execute("SELECT * FROM feature_requests WHERE id=%s", (record["id"],)).fetchone()
            self.assertEqual((row["message"], row["page"], row["email_status"]), ("Persist me", "/campaigns", "sent"))
            self.assertIsNotNone(row["emailed_at"])
            feature_requests._record_delivery(record["id"], "failed", "SMTPServerDisconnected: gone")
            row = connection.execute("SELECT * FROM feature_requests WHERE id=%s", (record["id"],)).fetchone()
            self.assertEqual(row["email_status"], "failed")
            self.assertIsNone(row["emailed_at"])
            # Deleting an account removes the person's stored requests too.
            connection.execute("DELETE FROM app_users WHERE id=%s", (user_id,))
            self.assertIsNone(connection.execute("SELECT 1 FROM feature_requests WHERE id=%s", (record["id"],)).fetchone())


if __name__ == "__main__":
    unittest.main()
