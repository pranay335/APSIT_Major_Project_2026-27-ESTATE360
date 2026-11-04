"""What needs a person, for every lead on a list page - without a query per lead.

The lead list used to say "Risk: High" from how long ago anything happened, which cannot tell a lead the system is
quietly working on from one that is stuck. This reads three things the system already stores and says it plainly:

  * the lead's OPEN Inbox items (a decision is waiting on a person)
  * the lead's open deal (stage, whether a home was chosen, whether it has stalled)
  * the lead's confirmation-call record (whether the call failed)

Three queries for the whole page (`$in` over the page's lead ids), then the answer is worked out in Python.
"""
from motor.motor_asyncio import AsyncIOMotorDatabase

from app.services.deal.schemas import TERMINAL_DEAL_STAGES

_STAGE_STEP = {
    "New": "Make first contact",
    "ContactAttempted": "Try to reach them",
    "Contacted": "Finish qualifying",
    "Nurturing": "Follow up when they re-engage",
    "QuotationApproved": "Send the booking form",
    "Booked": "Collect payments",
    "Won": "Done",
    "Lost": "Closed",
}


def _next_step(stage: str, has_deal: bool, home_chosen: bool, has_units: bool, has_email: bool) -> str:
    """One short phrase for the 'Next step' column. Derived from the stage and the deal's facts, not the journey."""
    if stage in _STAGE_STEP:
        return _STAGE_STEP[stage]
    if stage == "Qualified":
        if not has_deal or not has_units:
            return "Match homes"
        return "Draft the quotation" if home_chosen else ("Waiting for them to choose a home" if has_email else "Get an email address")
    if stage == "QuotationSent":
        return "Waiting for approval · offer a visit"
    if stage == "SiteVisitScheduled":
        return "Hold the visit"
    if stage == "SiteVisitCompleted":
        return "Follow up on the quotation"
    return "—"


async def attention_for(db: AsyncIOMotorDatabase, leads: list[dict]) -> dict:
    """{lead_id (str): attention dict} for the given lead documents."""
    if not leads:
        return {}
    ids = [d["_id"] for d in leads]

    open_items: dict = {}
    async for e in db.escalations.find({"lead_id": {"$in": ids}, "status": "open", "type": {"$exists": True}}).sort("created_at", -1):
        entry = open_items.setdefault(e["lead_id"], {"count": 0, "top": e["type"]})
        entry["count"] += 1

    deals: dict = {}
    async for d in db.deals.find({"lead_id": {"$in": ids}, "stage": {"$nin": [s.value for s in TERMINAL_DEAL_STAGES]}}).sort("created_at", 1):
        deals[d["lead_id"]] = d  # the newest open deal wins

    calls: dict = {}
    async for c in db.property_calls.find({"lead_id": {"$in": ids}}).sort("created_at", 1):
        calls[c["lead_id"]] = c

    out: dict = {}
    for lead in leads:
        oid = lead["_id"]
        stage = lead["customer_state"]["stage"]
        deal = deals.get(oid)
        call = calls.get(oid)
        items = open_items.get(oid, {"count": 0, "top": None})
        has_email = bool(lead.get("email"))
        home_chosen = bool(deal and deal.get("confirmed_unit_id"))
        has_units = bool(deal and deal.get("units_of_interest"))
        live = stage not in ("Lost", "Won")
        call_status = None
        if call:
            call_status = (
                "fallback" if call.get("status") == "fallback"
                else "failed" if call.get("last_status") in ("not_placed", "failed", "busy", "no-answer") and call.get("status") == "calling"
                else call.get("outcome") or call.get("status")
            )
        stalled = bool(deal and deal.get("stalled_since"))
        out[str(oid)] = {
            "open_items": items["count"],
            "top_item_type": items["top"],
            "has_email": has_email,
            "deal_stage": deal["stage"] if deal else None,
            "home_chosen": home_chosen,
            "last_call_status": call_status,
            "stalled": stalled,
            "next_step": _next_step(stage, deal is not None, home_chosen, has_units, has_email),
            # The flags the list's preset filters use.
            "needs_me": live and items["count"] > 0,
            "stuck": live and (stalled or call_status in ("fallback", "failed")),
            "no_email": live and not has_email and stage in ("Qualified", "QuotationSent", "SiteVisitScheduled", "SiteVisitCompleted", "QuotationApproved"),
            "call_failed": live and call_status in ("fallback", "failed"),
            "no_home": live and stage == "Qualified" and has_units and not home_chosen,
            # Higher = look at it sooner (the default list order).
            "priority": (items["count"] * 10 if live else 0) + (6 if stalled and live else 0)
            + (4 if live and call_status in ("fallback", "failed") else 0) + (3 if live and not has_email and stage == "Qualified" else 0),
        }
    return out
