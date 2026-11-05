"""One lead's buying journey and what is wrong with it - mounted under /leads."""
from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException
from motor.motor_asyncio import AsyncIOMotorDatabase

from app.db.mongo import get_db
from app.services.agent_runtime.qualified_email import send_qualified_email
from app.services.agent_runtime.selection_email import send_selection_email
from app.services.journey.service import get_journey
from app.services.recovery.service import get_recovery

router = APIRouter()


@router.get("/{lead_id}/journey")
async def lead_journey(lead_id: str, db: AsyncIOMotorDatabase = Depends(get_db)) -> dict:
    """Shortlist emailed -> home chosen (and how) -> confirmation call -> quotation -> site visit, with the status of each."""
    journey = await get_journey(db, lead_id)
    if journey is None:
        raise HTTPException(status_code=404, detail={"error": {"code": "not_found", "message": "Lead not found"}})
    return journey


@router.get("/{lead_id}/recovery")
async def lead_recovery(lead_id: str, db: AsyncIOMotorDatabase = Depends(get_db)) -> dict:
    """What is wrong with this lead and what a person can press to fix it (most urgent first; empty when healthy)."""
    recovery = await get_recovery(db, lead_id)
    if recovery is None:
        raise HTTPException(status_code=404, detail={"error": {"code": "not_found", "message": "Lead not found"}})
    return recovery


_EMAIL_RESULT = {
    "sent_matches": "The shortlist email was sent.", "sent_thanks": "A thank-you email was sent (no homes matched yet).",
    "sent": "The selected-home email was sent.",
    "skipped:no_email": "This lead has no email address.", "skipped:no_deal": "This lead has no open deal yet.",
    "skipped:no_unit": "The lead has not chosen a home yet.", "skipped:no_lead": "Lead not found.",
    "blocked": "The email was blocked (no email consent, or a governance rule). See Messages.",
    "failed": "The email provider failed. See Messages and try again.",
}


@router.post("/{lead_id}/journey/emails/{which}")
async def send_journey_email(lead_id: str, which: str, db: AsyncIOMotorDatabase = Depends(get_db)) -> dict:
    """A person presses Send / Resend on the shortlist ("shortlist") or the chosen-home ("selection") email.
    It goes through the same consent / governance checks as an automatic send."""
    if which not in ("shortlist", "selection"):
        raise HTTPException(status_code=404, detail={"error": {"code": "not_found", "message": "Unknown email"}})
    if not ObjectId.is_valid(lead_id) or not await db.leads.find_one({"_id": ObjectId(lead_id)}):
        raise HTTPException(status_code=404, detail={"error": {"code": "not_found", "message": "Lead not found"}})
    if which == "shortlist":
        result = await send_qualified_email(db, lead_id, force=True)
    else:
        deal = await db.deals.find_one({"lead_id": ObjectId(lead_id), "confirmed_unit_id": {"$exists": True, "$ne": None}})
        if not deal:
            result = "skipped:no_unit"
        else:
            result = await send_selection_email(db, lead_id, str(deal["_id"]), str(deal["confirmed_unit_id"]), force=True)
    ok = result in ("sent_matches", "sent_thanks", "sent")
    if not ok:
        raise HTTPException(status_code=409, detail={"error": {"code": "not_sent", "message": _EMAIL_RESULT.get(result, result)}})
    return {"result": result, "message": _EMAIL_RESULT[result]}
