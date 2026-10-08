"""Delivery providers. Each is swappable: the service only calls `send`.

  * Email  — real SMTP when ESTATE360_SMTP_HOST is set, otherwise simulated.
  * WhatsApp — simulated (no WhatsApp provider is integrated). A Twilio/Meta
    provider can replace `SimulatedProvider` without touching any caller.
"""
import asyncio
import smtplib
from dataclasses import dataclass
from email.message import EmailMessage
from typing import Protocol

from app.core.config import settings
from app.services.channels.schemas import Attachment, OutboxStatus


class ProviderError(Exception):
    pass


@dataclass
class ProviderResult:
    status: OutboxStatus
    provider: str


class Provider(Protocol):
    name: str

    async def send(self, *, to: str, subject: str | None, body: str, attachments: list[Attachment], html: str | None = None) -> ProviderResult: ...


class SimulatedProvider:
    def __init__(self, name: str):
        self.name = name

    async def send(self, *, to: str, subject: str | None, body: str, attachments: list[Attachment], html: str | None = None) -> ProviderResult:
        return ProviderResult(OutboxStatus.SIMULATED, self.name)


class SmtpEmailProvider:
    name = "smtp"

    def _deliver(self, to: str, subject: str | None, body: str, attachments: list[Attachment], html: str | None = None) -> None:
        msg = EmailMessage()
        msg["From"] = settings.estate360_smtp_from or settings.estate360_smtp_user
        msg["To"] = to
        msg["Subject"] = subject or "Message from Vastu Realty"
        msg.set_content(body)
        if html:
            msg.add_alternative(html, subtype="html")
        for a in attachments:
            maintype, _, subtype = a.content_type.partition("/")
            msg.add_attachment(a.data, maintype=maintype or "application", subtype=subtype or "octet-stream", filename=a.filename)
        with smtplib.SMTP(settings.estate360_smtp_host, settings.estate360_smtp_port, timeout=20) as smtp:
            if settings.estate360_smtp_use_tls:
                smtp.starttls()
            if settings.estate360_smtp_user:
                smtp.login(settings.estate360_smtp_user, settings.estate360_smtp_password)
            smtp.send_message(msg)

    async def send(self, *, to: str, subject: str | None, body: str, attachments: list[Attachment], html: str | None = None) -> ProviderResult:
        try:
            await asyncio.to_thread(self._deliver, to, subject, body, attachments, html)
        except (smtplib.SMTPException, OSError) as e:
            # Type only — the message text can echo the address or credentials.
            raise ProviderError(f"SMTP delivery failed: {type(e).__name__}") from e
        return ProviderResult(OutboxStatus.SENT, self.name)


def get_email_provider() -> Provider:
    return SmtpEmailProvider() if settings.estate360_smtp_host else SimulatedProvider("simulated-email")


def get_whatsapp_provider() -> Provider:
    return SimulatedProvider("simulated-whatsapp")
