"""Channel layer schemas. Every message the system sends to a lead is recorded
in the outbox, whether it was delivered, simulated, or refused by governance."""
from datetime import datetime
from enum import Enum

from pydantic import BaseModel


class MessageChannel(str, Enum):
    WHATSAPP = "whatsapp"
    EMAIL = "email"


class OutboxStatus(str, Enum):
    SENT = "sent"            # handed to a real provider
    SIMULATED = "simulated"  # recorded only — no provider configured / demo channel
    BLOCKED = "blocked"      # governance (or a missing address) stopped it
    FAILED = "failed"        # the provider errored


class Attachment(BaseModel):
    filename: str
    content_type: str = "application/octet-stream"
    data: bytes

    def meta(self) -> dict:
        return {"filename": self.filename, "content_type": self.content_type, "size": len(self.data)}


class OutboxOut(BaseModel):
    id: str
    lead_id: str
    channel: MessageChannel
    to: str | None = None
    subject: str | None = None
    body: str
    attachments: list[dict] = []
    status: OutboxStatus
    provider: str
    error: str | None = None
    template_id: str | None = None
    related_type: str | None = None
    related_id: str | None = None
    created_at: datetime
    sent_at: datetime | None = None
