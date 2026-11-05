"""The buying journey of one lead, stated plainly: what has happened and what we are waiting for.

    shortlist emailed -> home chosen -> confirmation call -> negotiable quotation -> site visit -> final quotation

Everything here is read from facts the system already stores (the outbox, the deal, the call record, quotations,
visits); nothing is written. The CRM's lead page draws it as a tracker so a person can see at a glance where a
lead is, how they chose their home (email link, call, or a person) and what is holding them up.

Each step: {key, label, status, at, detail, ...extras}. status is one of
  done      it happened
  active    in progress right now (a call is out, time options are out)
  waiting   waiting on someone: the lead, or a person in the Inbox
  pending   not reached yet
  skipped   will not happen (no email address, the lead chose before the call was needed)
  failed    gave up or was blocked
"""
from bson import ObjectId
from motor.motor_asyncio import AsyncIOMotorDatabase

from app.core.config import settings
from app.services.agent_runtime.qualified_email import SELECTION_WAIT_DAYS
from app.services.cadence import MAX_ATTEMPTS
from app.services.deal.schemas import TERMINAL_DEAL_STAGES

STEP_ORDER = ("shortlist", "selection", "call", "quotation", "visit", "final")
_DELIVERED = ("sent", "simulated")
_SOURCE_LABEL = {"email": "the email link", "call": "the confirmation call", "manual": "a team member"}


def _step(key: str, label: str, status: str, *, at=None, detail: str | None = None, **extra) -> dict:
    return {"key": key, "label": label, "status": status, "at": at, "detail": detail, **extra}


async def _shortlist_step(db: AsyncIOMotorDatabase, lead: dict, deal: dict | None) -> dict:
    mail = await db.outbox.find_one(
        {"lead_id": lead["_id"], "channel": "email", "related.purpose": "qualified_matches", "status": {"$in": list(_DELIVERED)}},
        sort=[("created_at", -1)],
    )
    if mail:
        homes = len((mail.get("related") or {}).get("match_units") or []) or len((deal or {}).get("units_of_interest") or [])
        return _step("shortlist", "Shortlist emailed", "done", at=mail["created_at"],
                     detail=f"{homes} home{'s' if homes != 1 else ''} sent to {mail.get('to') or 'the lead'}" if homes else "Sent")
    blocked = await db.outbox.find_one(
        {"lead_id": lead["_id"], "channel": "email", "related.purpose": "qualified_matches", "status": {"$in": ["blocked", "failed"]}},
        sort=[("created_at", -1)],
    )
    if blocked:
        return _step("shortlist", "Shortlist emailed", "failed", at=blocked["created_at"], detail=blocked.get("error") or "The email did not go out")
    if not lead.get("email"):
        return _step("shortlist", "Shortlist emailed", "skipped", detail="No email address on file")
    if deal and deal.get("units_of_interest"):
        return _step("shortlist", "Shortlist emailed", "waiting", detail="Homes are matched; the email has not gone out yet")
    return _step("shortlist", "Shortlist emailed", "pending", detail="Waiting for property matching")


async def _selection_step(db: AsyncIOMotorDatabase, deal: dict | None, shortlist: dict) -> dict:
    unit_id = (deal or {}).get("confirmed_unit_id")
    if unit_id and ObjectId.is_valid(str(unit_id)):
        unit = await db.property_units.find_one({"_id": ObjectId(str(unit_id))}) or {}
        project = await db.property_projects.find_one({"_id": unit.get("project_id")}) or {}
        home = " · ".join(x for x in (project.get("name"), unit.get("unit_number"), unit.get("configuration")) if x) or "A home"
        source = deal.get("confirmed_unit_source") or "manual"
        wants = deal.get("preferred_visit_text")
        return _step(
            "selection", "Home chosen", "done", at=deal.get("confirmed_unit_at"),
            detail=f"{home} — chosen via {_SOURCE_LABEL.get(source, source)}" + (f" · visit requested for {wants}" if wants else ""),
            preferred_visit=wants,
            unit_id=str(unit_id), source=source, project=project.get("name"), unit_number=unit.get("unit_number"),
            configuration=unit.get("configuration"), price=unit.get("base_price"), location=project.get("location"),
            tower=unit.get("tower"), floor=unit.get("floor"), carpet_area=unit.get("carpet_area"),
        )
    if shortlist["status"] == "done":
        return _step("selection", "Home chosen", "waiting",
                     detail=f"Waiting for the lead to choose (email link or the confirmation call); after {SELECTION_WAIT_DAYS} days a visit link goes out anyway")
    return _step("selection", "Home chosen", "pending", detail="Comes after the shortlist email")


async def _call_step(db: AsyncIOMotorDatabase, lead: dict, deal: dict | None, selection: dict) -> dict:
    doc = await db.property_calls.find_one({"lead_id": lead["_id"]}, sort=[("created_at", -1)])
    if not doc:
        if selection["status"] == "done":
            return _step("call", "Confirmation call", "skipped", detail="The lead already chose a home, so no call was needed")
        if not settings.estate360_property_call_enabled:
            return _step("call", "Confirmation call", "skipped", detail="Confirmation calls are switched off")
        return _step("call", "Confirmation call", "pending", detail="Rings the lead straight after the shortlist email")
    attempts, outcome = doc.get("attempts", 0), doc.get("outcome")
    extra = {"attempts": attempts, "max_attempts": MAX_ATTEMPTS, "last_status": doc.get("last_status"), "outcome": outcome}
    at = doc.get("last_call_at")
    if doc["status"] == "calling":
        how = f"Call {attempts} of {MAX_ATTEMPTS}" + (f" — {doc['last_status']}" if doc.get("last_status") else " placed")
        return _step("call", "Confirmation call", "active", at=at, detail=how, **extra)
    if doc["status"] == "fallback":
        return _step("call", "Confirmation call", "failed", at=at, detail=doc.get("reason") or "Gave up calling; the email link is the way to choose", **extra)
    if outcome in ("selected", "selected_by_email", "selected_by_manual"):
        return _step("call", "Confirmation call", "done" if outcome == "selected" else "skipped", at=at,
                     detail="The lead confirmed their home on the call" if outcome == "selected" else "The lead chose before the call was needed", **extra)
    return _step("call", "Confirmation call", "done", at=at, detail=f"Ended: {(outcome or 'finished').replace('_', ' ')}", **extra)


async def _quotation_step(db: AsyncIOMotorDatabase, deal: dict | None, selection: dict, *, final: bool = False) -> dict:
    """The estimate (sent before the visit) or the final quotation (re-issued after it)."""
    key, label = ("final", "Final quotation") if final else ("quotation", "Negotiable quotation")
    if not deal:
        return _step(key, label, "pending")
    kind_filter = {"kind": "final"} if final else {"kind": {"$ne": "final"}}
    quote = await db.quotations.find_one({"deal_id": deal["_id"], **kind_filter}, sort=[("version", -1), ("created_at", -1)])
    if not quote:
        if final:
            return _step(key, label, "pending", detail="Re-issued after the site visit")
        return _step(key, label, "pending",
                     detail="Drafted as soon as a home is chosen" if selection["status"] != "done" else "Being drafted")
    extra = {"quotation_id": str(quote["_id"]), "total": quote.get("total_amount"), "version": quote.get("version")}
    status, when = quote.get("status"), quote.get("sent_at") or quote.get("created_at")
    if quote.get("awaiting_confirmation"):
        return _step(key, label, "waiting", at=quote.get("created_at"), detail="Drafted — a person confirms it in the Inbox, then it is sent", **extra)
    if quote.get("superseded_by"):
        return _step(key, label, "done", at=when, detail="Sent, then replaced by the final quotation", **extra)
    if status == "Accepted":
        return _step(key, label, "done", at=when, detail="Approved by the lead", **extra)
    if status == "Sent":
        return _step(key, label, "done", at=when, detail="Sent — waiting for the lead's approval" if not quote.get("buyer_response") else f"Sent — lead replied: {quote['buyer_response'].replace('_', ' ')}", **extra)
    if status == "Draft":
        return _step(key, label, "waiting", at=quote.get("created_at"), detail="Held for a manager's approval", **extra)
    return _step(key, label, "failed", at=when, detail=f"Quotation {str(status).lower()}", **extra)


async def _visit_step(db: AsyncIOMotorDatabase, lead: dict, quotation: dict) -> dict:
    visit = await db.site_visits.find_one({"lead_id": lead["_id"]}, sort=[("created_at", -1)])
    if visit:
        done = bool(visit.get("evaluation"))
        outcome = (visit.get("evaluation") or {}).get("outcome")
        when = visit.get("scheduled_at")
        return _step("visit", "Site visit", "done" if done else "active", at=when,
                     detail=(f"Visit completed — {outcome}" if outcome else "Visit completed") if done else "Visit booked — happens at the time shown",
                     visit_id=str(visit["_id"]), scheduled_at=when, concluded=done)
    invitation = await db.visit_invitations.find_one({"lead_id": lead["_id"], "status": "pending"})
    if invitation:
        return _step("visit", "Site visit", "active", at=invitation.get("last_sent_at"), detail="Time options sent — waiting for the lead to pick one")
    return _step("visit", "Site visit", "pending",
                 detail="Offered once the quotation has gone out" if quotation["status"] != "done" else "About to be offered")


async def _emails_by_step(db: AsyncIOMotorDatabase, lead_id) -> dict[str, list[dict]]:
    """Every message sent to the lead, filed under the pipeline step it belongs to (oldest first)."""
    quote_kinds = {str(q["_id"]): q.get("kind") async for q in db.quotations.find({"lead_id": {"$in": [lead_id, str(lead_id)]}}, {"kind": 1})}
    out: dict[str, list[dict]] = {k: [] for k in STEP_ORDER}
    async for m in db.outbox.find({"lead_id": lead_id}).sort([("created_at", 1), ("_id", 1)]):
        rel = m.get("related") or {}
        if rel.get("purpose") in ("qualified_matches", "qualified_thanks"):
            step = "shortlist"
        elif rel.get("purpose") == "property_selected":
            step = "selection"
        elif rel.get("type") == "quotation":
            step = "final" if quote_kinds.get(str(rel.get("id"))) == "final" else "quotation"
        elif rel.get("type") in ("visit_invitation", "site_visit"):
            step = "visit"
        else:
            continue
        out[step].append({
            "subject": m.get("subject") or (m.get("body") or "")[:60], "at": m.get("sent_at") or m.get("created_at"),
            "status": m.get("status"), "channel": m.get("channel"), "to": m.get("to"),
        })
    return out


async def get_journey(db: AsyncIOMotorDatabase, lead_id: str) -> dict | None:
    """The five-step journey for a lead, or None when the lead does not exist."""
    if not ObjectId.is_valid(lead_id or ""):
        return None
    lead = await db.leads.find_one({"_id": ObjectId(lead_id)})
    if not lead:
        return None
    deal = await db.deals.find_one({"lead_id": lead["_id"], "stage": {"$nin": [s.value for s in TERMINAL_DEAL_STAGES]}})
    shortlist = await _shortlist_step(db, lead, deal)
    selection = await _selection_step(db, deal, shortlist)
    call = await _call_step(db, lead, deal, selection)
    quotation = await _quotation_step(db, deal, selection)
    visit = await _visit_step(db, lead, quotation)
    final = await _quotation_step(db, deal, selection, final=True)
    # The stage bar and these cards must tell one story: a deal that was booked or won without a visit has no visit step.
    if visit["status"] == "done" and final["status"] == "pending":
        final.update(status="waiting", detail="The visit is concluded. Create the final quotation from Visit & deal, or press the button here.")
    if (lead.get("customer_state") or {}).get("stage") in ("Booked", "Won") and visit["status"] != "done":
        visit.update(status="skipped", detail="The deal was booked before a visit was held", at=None)
        if final["status"] == "pending":
            final.update(status="skipped", detail="No visit was held, so there is no post-visit quotation")
    steps = [shortlist, selection, call, quotation, visit, final]
    emails = await _emails_by_step(db, lead["_id"])
    for step in steps:
        step["emails"] = emails.get(step["key"], [])
    current = next((s["key"] for s in steps if s["status"] not in ("done", "skipped")), None)
    return {
        "lead_id": lead_id,
        "stage": (lead.get("customer_state") or {}).get("stage"),
        "has_deal": deal is not None,
        "current": current,
        "steps": steps,
    }
