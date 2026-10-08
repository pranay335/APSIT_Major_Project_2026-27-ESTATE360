"""Personal-data erasure for one lead (NFR-COMP-004, DPDP Act 2023).

The lead's identity and everything said to or by them is anonymised or removed; the commercial
facts the business must keep (deals, quotations, bookings, payments, stage history, the governance
audit log) stay, with no way to tell who the person was. Consent is withdrawn on every channel, the
lead is hidden from the autonomous scheduler (`deleted_at`), and the erasure itself is written to the
audit log, which holds no personal data.
"""
from datetime import datetime, timezone

from bson import ObjectId
from motor.motor_asyncio import AsyncIOMotorDatabase

from app.services.governance.audit_log import write_entry
from app.services.governance.schemas import Decision
from app.services.lead.service import LeadNotFoundError, get_lead

ERASED_NAME = "Erased lead"
_CHANNELS = ("call", "whatsapp", "email")


async def erase_lead_personal_data(
    db: AsyncIOMotorDatabase, lead_id: str, *, actor: str = "Manual", now: datetime | None = None
) -> dict:
    if not ObjectId.is_valid(lead_id or ""):
        raise LeadNotFoundError(f"Lead {lead_id!r} does not exist")
    lead = await get_lead(db, lead_id)
    if not lead:
        raise LeadNotFoundError(f"Lead {lead_id!r} does not exist")
    if lead.get("erased_at"):
        return {"lead_id": lead_id, "already_erased": True, "erased_at": lead["erased_at"], "records": {}}

    now = now or datetime.now(timezone.utc)
    oid = lead["_id"]
    placeholder_phone = f"erased-{lead_id}"  # unique, so a later lead with the same real number cannot collide
    consent = {ch: {**(lead.get("consent", {}).get(ch) or {}), "granted": False} for ch in _CHANNELS}

    await db.leads.update_one({"_id": oid}, {"$set": {
        "name": ERASED_NAME, "phone": placeholder_phone, "email": None, "raw_inquiry": None, "consent": consent,
        "customer_state.memory_summary": None, "customer_state.objections": [],
        "deleted_at": now, "erased_at": now, "erased_by": actor, "updated_at": now,
    }})

    both = {"$in": [oid, str(oid)]}  # a few collections store the id as text
    records = {
        "pre_leads": (await db.pre_leads.update_many({"lead_id": both}, {"$set": {
            "name": ERASED_NAME, "phone": placeholder_phone, "email": None, "raw_inquiry": None}})).modified_count,
        "conversations": (await db.conversations.update_many({"lead_id": both}, {"$set": {
            "turns": [], "summary": None, "extracted": {}}})).modified_count,
        "call_records": (await db.call_records.update_many({"lead_id": both}, {"$set": {
            "transcript": [], "phone": None, "qualification_state": None}})).modified_count,
        "messages": (await db.outbox.update_many({"lead_id": both}, {"$set": {
            "to": None, "subject": None, "body": "[erased]", "attachments": []}})).modified_count,
        "inbox_items": (await db.escalations.update_many({"lead_id": both}, {"$set": {
            "title": f"{ERASED_NAME} — personal data removed", "reason": "Personal data was erased on request."}})).modified_count,
        "call_attempts": (await db.call_attempts.update_many({"lead_id": both}, {"$set": {"to": None}})).modified_count,
        "portal_links": (await db.portal_links.delete_many({"lead_id": both})).deleted_count,
    }

    await write_entry(
        db, action_type="data_erasure", proposed_by=actor, decision=Decision.ALLOWED,
        rules_checked=[], human_approval_required=False, subject_lead_id=lead_id,
    )
    stored = await db.leads.find_one({"_id": oid}, {"erased_at": 1})  # as stored, so a repeat request reports the identical value
    return {"lead_id": lead_id, "already_erased": False, "erased_at": stored["erased_at"], "records": records}
