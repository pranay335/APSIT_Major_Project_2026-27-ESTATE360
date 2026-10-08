"""Channel layer — the ONLY way the system messages a lead.

Every send: look up the address → governance check (consent, DLT template for
WhatsApp, …; audited) → provider → outbox record. A refused or failed send is
recorded too, so the lead page shows exactly what happened. Nothing sends
around this layer.
"""
from datetime import datetime, timezone

from bson import ObjectId
from motor.motor_asyncio import AsyncIOMotorDatabase

from app.core.config import settings
from app.services.channels import providers, rera
from app.services.channels.schemas import Attachment, MessageChannel, OutboxOut, OutboxStatus
from app.services.governance.schemas import ActionType, Decision, GovernanceCheckRequest
from app.services.governance.service import evaluate
from app.services.lead.service import LeadNotFoundError, get_lead


class ChannelBlockedError(Exception):
    """Governance (or a missing address) refused the send. Recorded in the outbox."""

    def __init__(self, message: str, outbox: OutboxOut):
        super().__init__(message)
        self.outbox = outbox


class ChannelSendError(Exception):
    """The provider failed. Recorded in the outbox."""

    def __init__(self, message: str, outbox: OutboxOut):
        super().__init__(message)
        self.outbox = outbox


def _to_out(doc: dict) -> OutboxOut:
    related = doc.get("related") or {}
    return OutboxOut(
        id=str(doc["_id"]),
        lead_id=str(doc["lead_id"]),
        channel=MessageChannel(doc["channel"]),
        to=doc.get("to"),
        subject=doc.get("subject"),
        body=doc["body"],
        attachments=doc.get("attachments", []),
        status=OutboxStatus(doc["status"]),
        provider=doc["provider"],
        error=doc.get("error"),
        template_id=doc.get("template_id"),
        related_type=related.get("type"),
        related_id=related.get("id"),
        created_at=doc["created_at"],
        sent_at=doc.get("sent_at"),
    )


async def send_message(
    db: AsyncIOMotorDatabase,
    lead_id: str,
    channel: MessageChannel,
    *,
    body: str,
    subject: str | None = None,
    html: str | None = None,
    attachments: list[Attachment] | None = None,
    template_id: str | None = None,
    related: dict | None = None,
    project_ids: list[str] | None = None,
    now: datetime | None = None,
) -> OutboxOut:
    """Send one message to a lead. Returns the outbox record on success;
    raises ChannelBlockedError / ChannelSendError (both carry the record).

    A message about a project carries that project's RERA disclosure (FR-GOV-004). `project_ids` names
    the projects it is about; if omitted, the projects behind the lead's open deal are used."""
    now = now or datetime.now(timezone.utc)
    lead = await get_lead(db, lead_id)
    if not lead:
        raise LeadNotFoundError(f"Lead {lead_id!r} does not exist")
    attachments = attachments or []

    projects = await rera.referenced_projects(db, lead, project_ids)
    projects_missing_rera = [p.get("name", "?") for p in projects if not rera.has_number(p)]
    body = rera.with_disclosure(body, projects)
    html = rera.html_with_disclosure(html, projects) if html and channel == MessageChannel.EMAIL else None

    to = lead.get("email") if channel == MessageChannel.EMAIL else lead.get("phone")
    base = {
        "lead_id": lead["_id"], "channel": channel.value, "to": to, "subject": subject, "body": body,
        "attachments": [a.meta() for a in attachments], "has_html": bool(html), "template_id": template_id,
        "related": related, "created_at": now, "sent_at": None, "error": None,
    }

    async def record(status: OutboxStatus, provider: str, error: str | None = None, sent: bool = False) -> OutboxOut:
        doc = {**base, "status": status.value, "provider": provider, "error": error, "sent_at": now if sent else None}
        doc["_id"] = (await db.outbox.insert_one(doc)).inserted_id
        return _to_out(doc)

    if not to:
        out = await record(OutboxStatus.BLOCKED, "none", f"The lead has no {'email address' if channel == MessageChannel.EMAIL else 'phone number'}.")
        raise ChannelBlockedError(out.error, out)

    decision = await evaluate(
        db,
        GovernanceCheckRequest(
            action_type=ActionType.EMAIL_SEND if channel == MessageChannel.EMAIL else ActionType.WHATSAPP_SEND,
            proposed_by="ChannelLayer", lead_id=lead_id, channel=channel.value, phone=lead.get("phone"),
            scheduled_at=now, template_id=template_id if channel == MessageChannel.WHATSAPP else None,
            projects_missing_rera=projects_missing_rera if projects else None,
        ),
        consent=lead.get("consent", {}),
    )
    if decision.decision != Decision.ALLOWED:
        failed = "; ".join(f"{r.rule}: {r.reason}" for r in decision.rules_checked if not r.result) or "see audit log"
        out = await record(OutboxStatus.BLOCKED, "governance", f"Governance {decision.decision.value.lower()} it — {failed}")
        raise ChannelBlockedError(out.error, out)

    provider = providers.get_email_provider() if channel == MessageChannel.EMAIL else providers.get_whatsapp_provider()
    try:
        result = await provider.send(to=to, subject=subject, body=body, attachments=attachments, html=html)
    except providers.ProviderError as e:
        out = await record(OutboxStatus.FAILED, provider.name, str(e))
        raise ChannelSendError(str(e), out) from e
    return await record(result.status, result.provider, sent=True)


def choose_message_channel(lead: dict) -> MessageChannel | None:
    """The channel the system may message this lead on: preferred if consented,
    else WhatsApp then email. Calls are excluded (no voice channel yet), and
    email needs an address. None means we can't contact them.

    With ESTATE360_FORCE_EMAIL_CHANNEL on, every message goes by email (WhatsApp is only
    simulated, so this delivers testing messages to real inboxes) and a lead with no
    email address cannot be reached."""
    if settings.estate360_force_email_channel:
        return MessageChannel.EMAIL if lead.get("email") else None

    from app.services.followup.policy import choose_channel  # lazy: keeps this module's imports light

    consent = {k: v for k, v in lead.get("consent", {}).items() if k != "call"}
    ch = choose_channel(consent, lead.get("customer_state", {}).get("preferred_channel"), has_email=bool(lead.get("email")))
    return MessageChannel(ch.value) if ch else None


async def list_outbox(db: AsyncIOMotorDatabase, *, lead_id: str | None = None, limit: int = 50) -> list[OutboxOut]:
    query = {"lead_id": ObjectId(lead_id)} if lead_id else {}
    # _id breaks ties: messages created in the same millisecond keep their true order.
    cursor = db.outbox.find(query).sort([("created_at", -1), ("_id", -1)]).limit(limit)
    return [_to_out(d) async for d in cursor]


async def get_outbox_item(db: AsyncIOMotorDatabase, outbox_id: str) -> OutboxOut | None:
    try:
        doc = await db.outbox.find_one({"_id": ObjectId(outbox_id)})
    except Exception:
        return None
    return _to_out(doc) if doc else None
