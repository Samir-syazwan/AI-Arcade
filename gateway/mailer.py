"""Password-reset mail.

MAIL_BACKEND:
  smtp      send through SMTP (Mailpit on localhost:1025 while developing,
            or the player's own email + app password in the Player build)
  memory    keep messages in OUTBOX (tests)
  disabled  password reset is off (Player build with no email configured)

The reset token is placed in the URL *fragment* (after ``#``). Browsers never
send the fragment to a server, so the token does not reach server logs,
proxies or the Referer header. The reset page reads it and POSTs it in the body.
"""
from __future__ import annotations

import smtplib
from dataclasses import dataclass
from email.message import EmailMessage

from gateway import config
from shared.arcade import flag, setting
from shared.logs import log_event


@dataclass
class Mail:
    to: str
    subject: str
    body: str


OUTBOX: list[Mail] = []


def backend() -> str:
    return setting("MAIL_BACKEND", "disabled").lower()


def reset_enabled() -> bool:
    return backend() in {"smtp", "memory"}


def reset_link(token: str) -> str:
    return f"{config.SITE_URL}/reset-password#token={token}"


def send_reset_email(to: str, token: str) -> None:
    body = (
        "Someone asked to reset the password for your AI Arcade account.\n\n"
        f"Open this link within {config.RESET_MINUTES} minutes to choose a new password:\n"
        f"{reset_link(token)}\n\n"
        "If this was not you, ignore this email. Your password has not changed."
    )
    mail = Mail(to=to, subject="Reset your AI Arcade password", body=body)
    kind = backend()
    if kind == "memory":
        OUTBOX.append(mail)
    elif kind == "smtp":
        _send_smtp(mail)
    # disabled: nothing is sent; the route refuses earlier.
    log_event("INFO", "reset_mail_sent", backend=kind)


def _send_smtp(mail: Mail) -> None:
    msg = EmailMessage()
    msg["From"] = setting("MAIL_FROM", "AI Arcade <no-reply@arcade.localhost>")
    msg["To"] = mail.to
    msg["Subject"] = mail.subject
    msg.set_content(mail.body)
    host = setting("MAIL_HOST", "localhost")
    port = int(setting("MAIL_PORT", "1025"))
    user = setting("MAIL_USERNAME", "")
    pwd = setting("MAIL_PASSWORD", "")
    try:
        with smtplib.SMTP(host, port, timeout=10) as smtp:
            if flag("MAIL_USE_TLS", False):
                smtp.starttls()
            if user and pwd:
                smtp.login(user, pwd)
            smtp.send_message(msg)
    except (OSError, smtplib.SMTPException) as exc:
        # Never fail the request (that would reveal the account exists); log the type only.
        log_event("ERROR", "reset_mail_failed", error=type(exc).__name__)
