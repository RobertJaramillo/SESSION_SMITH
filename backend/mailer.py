"""Outbound email over SMTP, configured entirely from the environment.

Uses only the standard library (smtplib), so any SMTP provider works: a Gmail
or Outlook account with an app password, or a transactional service such as
Resend, SendGrid, Brevo or Mailgun. Configuration is read on every send, so a
restart is the only thing needed after changing ``.env``.

    SMTP_HOST       required, e.g. smtp.gmail.com
    SMTP_PORT       default 587
    SMTP_SECURITY   starttls (default), ssl (implicit TLS, usually port 465), or
                    none (local test servers such as Mailpit only)
    SMTP_USERNAME   optional; required by almost every real provider
    SMTP_PASSWORD   optional; an app password or API key, never a real password
    SMTP_FROM       sender address; defaults to SMTP_USERNAME
"""

from __future__ import annotations

import os
import smtplib
import ssl
from dataclasses import dataclass
from email.message import EmailMessage
from email.utils import formatdate, make_msgid

SMTP_TIMEOUT_SECONDS = 15


class MailNotConfigured(Exception):
    """SMTP settings are missing; nothing was sent."""


class MailConfigError(Exception):
    """SMTP settings are present but unsafe or invalid; nothing was sent."""


@dataclass(frozen=True)
class SmtpConfig:
    host: str
    port: int
    security: str
    username: str
    password: str
    sender: str


def smtp_config() -> SmtpConfig:
    host = os.getenv("SMTP_HOST", "").strip()
    if not host:
        raise MailNotConfigured("SMTP_HOST is not set.")
    try:
        port = int(os.getenv("SMTP_PORT", "").strip() or 587)
    except ValueError as error:
        raise MailConfigError("SMTP_PORT must be a number.") from error
    security = os.getenv("SMTP_SECURITY", "").strip().lower() or "starttls"
    if security not in ("starttls", "ssl", "none"):
        raise MailConfigError("SMTP_SECURITY must be starttls, ssl or none.")
    username = os.getenv("SMTP_USERNAME", "").strip()
    password = os.getenv("SMTP_PASSWORD", "")
    if security == "none" and (username or password):
        # Never send credentials over an unencrypted connection.
        raise MailConfigError("SMTP_SECURITY=none cannot be used with SMTP_USERNAME/SMTP_PASSWORD.")
    sender = os.getenv("SMTP_FROM", "").strip() or username
    if not sender:
        raise MailConfigError("Set SMTP_FROM (or SMTP_USERNAME) to the sender address.")
    return SmtpConfig(host, port, security, username, password, sender)


def _header(value: str) -> str:
    """Collapse whitespace so user-influenced text can never add header lines."""
    return " ".join(value.split())


def send_email(*, to: str, subject: str, body: str, reply_to: str | None = None) -> None:
    """Send a plain-text email. Raises MailNotConfigured, MailConfigError, or an
    smtplib/OSError on delivery failure."""
    config = smtp_config()
    message = EmailMessage()
    message["From"] = _header(config.sender)
    message["To"] = _header(to)
    message["Subject"] = _header(subject)
    if reply_to:
        message["Reply-To"] = _header(reply_to)
    message["Date"] = formatdate(usegmt=True)
    message["Message-ID"] = make_msgid(domain=config.sender.rpartition("@")[2] or None)
    message.set_content(body)

    context = ssl.create_default_context()
    if config.security == "ssl":
        with smtplib.SMTP_SSL(config.host, config.port, timeout=SMTP_TIMEOUT_SECONDS, context=context) as smtp:
            if config.username:
                smtp.login(config.username, config.password)
            smtp.send_message(message)
        return
    with smtplib.SMTP(config.host, config.port, timeout=SMTP_TIMEOUT_SECONDS) as smtp:
        if config.security == "starttls":
            smtp.starttls(context=context)
        if config.username:
            smtp.login(config.username, config.password)
        smtp.send_message(message)
