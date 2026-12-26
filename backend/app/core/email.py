"""Outgoing email. One SMTP sender covers both environments: Mailpit locally, and Amazon SES's
SMTP endpoint in ca-central-1 in production (keeps email content inside Canada).
The "memory" backend collects messages in a list for tests."""

import smtplib
from dataclasses import dataclass
from email.message import EmailMessage

from app.core.config import get_settings


@dataclass(frozen=True)
class SentEmail:
    to: str
    subject: str
    body: str


outbox: list[SentEmail] = []  # used only by the "memory" backend


def send_email(to: str, subject: str, body: str) -> None:
    settings = get_settings()
    if settings.email_backend == "memory":
        outbox.append(SentEmail(to=to, subject=subject, body=body))
        return

    message = EmailMessage()
    message["From"] = settings.email_from
    message["To"] = to
    message["Subject"] = subject
    message.set_content(body)

    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=10) as smtp:
        if settings.smtp_use_tls:
            smtp.starttls()
        if settings.smtp_username and settings.smtp_password:
            smtp.login(settings.smtp_username, settings.smtp_password)
        smtp.send_message(message)
