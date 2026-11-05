"""Quotation Agent — automates Site Visit Completed → Quotation Sent → Quotation Approved.

  1. CONFIRM THE FLAT  — from the visit; if unclear, the lead is asked (secure link).
  2. DRAFT             — price from the unit, charges from settings, discount 0; a PDF.
  3. A PERSON CONFIRMS — every quotation PDF waits for a human (Inbox). Nothing is sent before that.
  4. FORWARD           — once confirmed it goes to the lead on WhatsApp and email, with the PDF.
  5. THE LEAD RESPONDS — approve / ask for changes / decline, through a secure link.
  6. REVISE            — a change request becomes a new draft (again human-confirmed). A discount
                         beyond what the system may offer, or any request it can't act on, goes to a person.

No LLM here: every figure on a quotation must be computed by code, and the messages are
fixed text. The agent's judgement is rules; the Inbox is where people decide.
"""
from datetime import datetime, timedelta, timezone

from bson import ObjectId
from motor.motor_asyncio import AsyncIOMotorDatabase

from app.core.config import settings
from app.services.cadence import MAX_ATTEMPTS, RESEND_AFTER_DAYS
from app.services.channels.schemas import Attachment, MessageChannel
from app.services.channels.service import ChannelBlockedError, ChannelSendError, send_message
from app.services.deal.schemas import TERMINAL_DEAL_STAGES
from app.services.deal.service import update_deal_value
from app.services.inbox.schemas import DecisionOption
from app.services.inbox.service import raise_escalation
from app.services.knowledge.service import UnitNotFoundError
from app.services.lead.schemas import LeadStage
from app.services.lead.service import get_lead
from app.services.quotation.pdf import build_quotation_pdf, inr, rs
from app.services.quotation_agent.email import build_quotation_email
from app.services.quotation.schemas import Charges, QuotationCreate, QuotationStatus
from app.services.quotation.service import (
    accept_quotation,
    approve_quotation,
    create_quotation,
    dispatch_quotation,
)

AGENT = "QuotationAgent"
MAX_REVISIONS = 3            # revised quotations after the first
CHASE_AFTER_DAYS = RESEND_AFTER_DAYS
MAX_CHASES = MAX_ATTEMPTS
UNIT_REQUEST_RESEND_DAYS = RESEND_AFTER_DAYS
MAX_UNIT_REQUESTS = MAX_ATTEMPTS
AUTO_DELIVER_WINDOW_DAYS = 3  # a hand-made quotation is forwarded only if it was sent this recently

T_SENT = "quotation_sent_v1"
T_UPDATE = "quotation_update_v1"


class QuotationAgentError(ValueError):
    pass


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def quote_no(doc: dict) -> str:
    return f"Q-{str(doc['_id'])[-6:].upper()}"


# ---- reading state --------------------------------------------------------------------

async def open_deal(db: AsyncIOMotorDatabase, lead_oid: ObjectId) -> dict | None:
    return await db.deals.find_one({"lead_id": lead_oid, "stage": {"$nin": [s.value for s in TERMINAL_DEAL_STAGES]}})


async def deal_quotations(db: AsyncIOMotorDatabase, deal_id: ObjectId) -> list[dict]:
    return [d async for d in db.quotations.find({"deal_id": deal_id}).sort("created_at", -1)]


async def _unit_project(db: AsyncIOMotorDatabase, unit_id) -> tuple[dict | None, dict | None]:
    unit = await db.property_units.find_one({"_id": ObjectId(str(unit_id))})
    project = await db.property_projects.find_one({"_id": unit["project_id"]}) if unit else None
    return unit, project


async def confirmed_unit(db: AsyncIOMotorDatabase, deal: dict) -> str | None:
    """The flat the quotation is for, if it's clear: one chosen already, only one
    candidate, or the visit settled it without the lead and site head disagreeing."""
    if deal.get("confirmed_unit_id"):
        return deal["confirmed_unit_id"]
    units = deal.get("units_of_interest") or []
    if len(units) == 1:
        return units[0]
    visit = await db.site_visits.find_one({"deal_id": deal["_id"], "evaluation": {"$ne": None}}, sort=[("created_at", -1)])
    ev = (visit or {}).get("evaluation") or {}
    if ev.get("liked_unit_id") and not ev.get("unit_conflict") and ev["liked_unit_id"] in units:
        return ev["liked_unit_id"]
    return None


def deliverable_channels(lead: dict) -> list[MessageChannel]:
    """WhatsApp and email, whichever the lead consented to (and we have an address for)."""
    consent = lead.get("consent", {})
    out = []
    if consent.get("whatsapp", {}).get("granted") and lead.get("phone"):
        out.append(MessageChannel.WHATSAPP)
    if consent.get("email", {}).get("granted") and lead.get("email"):
        out.append(MessageChannel.EMAIL)
    return out


# ---- drafting -------------------------------------------------------------------------------

def agent_contact_lines() -> list[str]:
    """Who to ask for, from settings — shown on the quotation PDF and in its email. Empty parts are left out."""
    lines = [settings.estate360_agent_name]
    for value in (settings.estate360_agent_phone.strip(), settings.estate360_agent_email.strip()):
        if value:
            lines.append(value)
    return lines


def charges_for(base_price: float, discount_pct: float) -> Charges:
    taxable = base_price * (1 - discount_pct / 100)
    return Charges(
        gst=round(taxable * settings.estate360_quotation_gst_pct / 100, 2),
        registration=round(taxable * settings.estate360_quotation_registration_pct / 100, 2),
        parking=settings.estate360_quotation_parking,
        amenity=settings.estate360_quotation_amenity,
    )


async def render_pdf(db: AsyncIOMotorDatabase, doc: dict) -> bytes:
    lead = await get_lead(db, str(doc["lead_id"])) or {}
    unit, project = await _unit_project(db, doc["unit_id"])
    issued = _aware(doc["created_at"])
    pdf = build_quotation_pdf(
        quotation_no=quote_no(doc), version=doc["version"], issued_on=issued,
        valid_until=issued + timedelta(days=settings.estate360_quotation_validity_days),
        lead_name=lead.get("name", "Valued customer"),
        project_name=(project or {}).get("name"), project_location=(project or {}).get("location"),
        unit={k: (unit or {}).get(k) for k in ("tower", "floor", "unit_number", "configuration", "carpet_area", "facing")},
        base_price=doc["base_price"], discount_pct=doc["discount_pct"], discount_amount=doc["discount_applied_amount"],
        charges=doc["charges"], total=doc["total_amount"], note=doc.get("note"),
        company=settings.estate360_company_name, contact_lines=agent_contact_lines(),
        rera_number=(project or {}).get("rera_registration_number"), possession_date=(project or {}).get("possession_date"),
        booking_amount_pct=settings.estate360_booking_amount_pct, kind=doc.get("kind"),
    )
    await db.quotations.update_one({"_id": doc["_id"]}, {"$set": {"pdf": pdf}})
    return pdf


async def quotation_kind(db: AsyncIOMotorDatabase, deal: dict) -> str:
    """"final" once a site visit has been completed for this deal, otherwise "estimate". The estimate is the first
    quotation, sent before the visit; the final one is re-issued after it."""
    if deal.get("stage") == LeadStage.SITE_VISIT_COMPLETED.value:
        return "final"
    done = await db.site_visits.find_one({"deal_id": deal["_id"], "evaluation": {"$exists": True}})
    return "final" if done else "estimate"


async def draft_quotation(
    db: AsyncIOMotorDatabase, lead_id: str, deal: dict, unit_id: str, discount_pct: float, *,
    note: str | None = None, change_note: str | None = None, kind: str | None = None, now: datetime | None = None,
) -> dict:
    """Create a held draft (never sent), render its PDF, and ask a person to confirm it.

    `kind` is "estimate" or "final" (worked out from whether the visit has happened when not given)."""
    now = now or datetime.now(timezone.utc)
    kind = kind or await quotation_kind(db, deal)
    unit, _ = await _unit_project(db, unit_id)
    if not unit:
        raise UnitNotFoundError(f"Unit {unit_id!r} does not exist")
    base = float(unit["base_price"])
    out = await create_quotation(
        db,
        QuotationCreate(
            deal_id=str(deal["_id"]), lead_id=lead_id, unit_id=str(unit_id), base_price=base,
            charges=charges_for(base, discount_pct), discount_pct=discount_pct, proposed_by=AGENT,
        ),
        hold_for_confirmation=True,
        extra={"agent_generated": True, "note": note, "change_note": change_note, "kind": kind},
    )
    doc = await db.quotations.find_one({"_id": ObjectId(out.id)})
    await render_pdf(db, doc)
    # The deal's value is the quotation total — which is what makes the ₹1 Cr rule apply.
    await update_deal_value(db, str(deal["_id"]), doc["total_amount"])
    await ask_confirmation(db, doc, now)
    return await db.quotations.find_one({"_id": doc["_id"]})


async def ask_confirmation(db: AsyncIOMotorDatabase, doc: dict, now: datetime) -> None:
    lead = await get_lead(db, str(doc["lead_id"]))
    name = lead["name"] if lead else "the lead"
    needs_mgr = doc["human_approval_required"] and not doc["approved"]
    bits = [f"Total {rs(doc['total_amount'])}"]
    if doc["discount_pct"]:
        bits.append(f"{doc['discount_pct']:g}% discount")
    if needs_mgr:
        bits.append("the discount is above what the system may offer on its own, so confirming also approves it")
    if doc.get("change_note"):
        bits.append(f"the lead asked: {doc['change_note']}")
    await raise_escalation(
        db, type="quotation_confirm",
        title=f"Confirm {({'estimate': 'negotiable'}.get(doc.get('kind'), doc.get('kind')) or '')} quotation v{doc['version']} for {name}".replace("  ", " "),
        reason=("Review the PDF; once you confirm it is sent to the lead on WhatsApp and email. " + " · ".join(bits) + "."),
        options=[
            DecisionOption(key="confirm", label="Approve discount & send" if needs_mgr else "Confirm & send", style="primary"),
            DecisionOption(key="cancel", label="Cancel — I'll handle it", style="danger"),
        ],
        dedupe_key=f"quotation_confirm:{doc['_id']}", lead_id=str(doc["lead_id"]),
        ref_type="quotation", ref_id=str(doc["_id"]), now=now,
    )


async def _carry_quotation_forward(db: AsyncIOMotorDatabase, deal: dict, quotes: list[dict]) -> str | None:
    """A visit that follows a quotation: put the deal back on the quotation's track so the buyer's approval
    and the chasing carry on. Returns None when there is no quotation yet (the classic visit-then-quote path)."""
    from app.services.deal.schemas import DealStageUpdate
    from app.services.deal.service import InvalidDealStageTransitionError, update_deal_stage

    accepted = any(q["status"] == QuotationStatus.ACCEPTED.value for q in quotes)
    sent = any(q["status"] == QuotationStatus.SENT.value for q in quotes)
    if not (accepted or sent):
        return None
    target = LeadStage.QUOTATION_APPROVED if accepted else LeadStage.QUOTATION_SENT
    try:
        await update_deal_stage(db, str(deal["_id"]), DealStageUpdate(stage=target, actor=AGENT), bypass_high_value_gate=True)
    except InvalidDealStageTransitionError:
        return "skipped:cannot_resume"
    return "resumed"


async def prepare_now(
    db: AsyncIOMotorDatabase, lead_id: str, *, unit_id: str | None = None, discount_pct: float = 0.0,
    send_now: bool = True, actor: str = "Manual", now: datetime | None = None,
) -> dict:
    """A person asks for the quotation themselves — the manual twin of the agent's draft. Works after any
    visit outcome (the agent itself only drafts after a positive one). With `send_now` the person's
    click is the confirmation: the PDF goes to the lead straight away. Without it a held draft is left
    for review. Raises QuotationAgentError with a plain reason."""
    from app.services.inbox.service import resolve
    from app.services.quotation_agent import resolvers  # noqa: F401  (registers the decisions)

    now = now or datetime.now(timezone.utc)
    lead = await get_lead(db, lead_id)
    if not lead:
        raise QuotationAgentError("Lead not found.")
    stage = LeadStage(lead["customer_state"]["stage"])
    late = stage in (LeadStage.QUOTATION_APPROVED, LeadStage.BOOKED)      # only for the final quotation, below
    if not late and stage not in (LeadStage.QUALIFIED, LeadStage.SITE_VISIT_COMPLETED, LeadStage.QUOTATION_SENT):
        raise QuotationAgentError("A quotation is prepared once the lead has chosen a home, or once the site visit is completed.")
    deal = await open_deal(db, lead["_id"])
    if not deal:
        raise QuotationAgentError("This lead has no open deal.")
    if late and (await quotation_kind(db, deal) != "final" or any(
        q.get("kind") == "final" and q["status"] in (QuotationStatus.SENT.value, QuotationStatus.ACCEPTED.value) for q in await deal_quotations(db, deal["_id"])
    )):
        raise QuotationAgentError("A final quotation is made once, after the site visit has been concluded.")
    if any(q.get("awaiting_confirmation") for q in await deal_quotations(db, deal["_id"])):
        raise QuotationAgentError("A quotation is already waiting for confirmation — confirm or cancel it first.")
    if not 0 <= discount_pct <= 100:
        raise QuotationAgentError("The discount must be between 0 and 100%.")
    unit_id = unit_id or await confirmed_unit(db, deal) or next(iter(deal.get("units_of_interest") or []), None)
    if not unit_id:
        raise QuotationAgentError("Choose which unit the quotation is for — this deal has none yet.")
    if send_now and not deliverable_channels(lead):
        raise QuotationAgentError("The lead hasn't agreed to WhatsApp or email (or has no address), so it can't be sent. Save it as a draft instead.")

    await db.deals.update_one({"_id": deal["_id"]}, {"$unset": {"quotation_paused": ""}})
    try:
        doc = await draft_quotation(db, lead_id, deal, str(unit_id), discount_pct, now=now)
    except UnitNotFoundError as e:
        raise QuotationAgentError(str(e)) from e
    out = {"quotation_id": str(doc["_id"]), "total": doc["total_amount"], "result": "drafted"}
    if not send_now:
        return out
    esc = await db.escalations.find_one({"type": "quotation_confirm", "ref_id": str(doc["_id"]), "status": "open"})
    if esc:  # close the Inbox item through its own decision so the two never disagree
        await resolve(db, str(esc["_id"]), "confirm", actor=actor)
        refreshed = await db.quotations.find_one({"_id": doc["_id"]})
        held = bool(refreshed and refreshed["status"] == QuotationStatus.DRAFT.value and not refreshed.get("awaiting_confirmation"))
        out["result"] = "held" if held else ("delivered" if refreshed and refreshed.get("delivered_at") else "undelivered")
    else:
        out["result"] = await release(db, str(doc["_id"]), actor, now=now)
    return out


# ---- confirming and forwarding -----------------------------------------------------------------------

async def release(db: AsyncIOMotorDatabase, quotation_id: str, confirmer: str, *, now: datetime | None = None) -> str:
    """A person confirmed the PDF. Mark it sent (moving the deal), then forward it to the lead.
    Returns "delivered", "held" (a >₹1 Cr deal waits for a manager) or "undelivered"."""
    now = now or datetime.now(timezone.utc)
    doc = await db.quotations.find_one({"_id": ObjectId(quotation_id)})
    if not doc:
        raise QuotationAgentError("Quotation not found.")
    if not doc.get("awaiting_confirmation"):
        raise QuotationAgentError("This quotation isn't waiting for confirmation.")

    if doc["human_approval_required"] and not doc["approved"]:
        await approve_quotation(db, quotation_id, confirmer)  # the confirmation is the manager's discount approval
    else:
        await dispatch_quotation(db, quotation_id)
    await db.quotations.update_one(
        {"_id": doc["_id"]}, {"$set": {"awaiting_confirmation": False, "confirmed_by": confirmer, "confirmed_at": now}}
    )

    deal = await db.deals.find_one({"_id": doc["deal_id"]})
    if deal and deal["stage"] in (LeadStage.SITE_VISIT_COMPLETED.value, LeadStage.QUALIFIED.value):
        # The >₹1 Cr gate held the stage — a manager must approve before the lead is contacted.
        # dispatch marked it Sent before the gate was known to hold, so take that back: it is
        # still a Draft until the manager approves (approve_held_high_value marks it Sent).
        await db.quotations.update_one(
            {"_id": doc["_id"]}, {"$set": {"status": QuotationStatus.DRAFT.value, "sent_at": None, "updated_at": now}}
        )
        lead = await get_lead(db, str(doc["lead_id"]))
        await raise_escalation(
            db, type="quotation_high_value",
            title=f"High-value deal: approve sending {lead['name'] if lead else 'the'} quotation",
            reason=f"The quotation total is {rs(doc['total_amount'])}, above the ₹1 Cr manager-review threshold. It has not been sent to the lead.",
            options=[DecisionOption(key="approve", label="Approve & send", style="primary"), DecisionOption(key="hold", label="Hold")],
            dedupe_key=f"quotation_high_value:{doc['_id']}", lead_id=str(doc["lead_id"]),
            ref_type="quotation", ref_id=quotation_id, now=now,
        )
        return "held"

    await _supersede_earlier(db, doc, now)
    return "delivered" if await deliver(db, quotation_id, now=now) else "undelivered"


async def _supersede_earlier(db: AsyncIOMotorDatabase, doc: dict, now: datetime) -> None:
    """Once a revision goes out, the version the lead asked to change is retired."""
    await db.quotations.update_many(
        {"deal_id": doc["deal_id"], "_id": {"$ne": doc["_id"]}, "status": QuotationStatus.SENT.value},
        {"$set": {"status": QuotationStatus.EXPIRED.value, "superseded_by": str(doc["_id"]), "updated_at": now}},
    )


async def cancel_draft(db: AsyncIOMotorDatabase, quotation_id: str, *, now: datetime | None = None) -> None:
    """Cancel an unconfirmed draft and pause the agent for this deal (a person takes over)."""
    now = now or datetime.now(timezone.utc)
    doc = await db.quotations.find_one({"_id": ObjectId(quotation_id)})
    if not doc or not doc.get("awaiting_confirmation"):
        raise QuotationAgentError("This quotation isn't waiting for confirmation.")
    await db.quotations.update_one(
        {"_id": doc["_id"]},
        {"$set": {"status": QuotationStatus.EXPIRED.value, "awaiting_confirmation": False, "cancelled": True, "updated_at": now}},
    )
    await db.deals.update_one({"_id": doc["deal_id"]}, {"$set": {"quotation_paused": True}})


async def approve_held_high_value(db: AsyncIOMotorDatabase, quotation_id: str, approver: str, *, now: datetime | None = None) -> bool:
    """A manager approved a >₹1 Cr deal: move the stage past the gate, then forward the quotation."""
    from app.services.deal.schemas import DealStageUpdate
    from app.services.deal.service import update_deal_stage

    now = now or datetime.now(timezone.utc)
    doc = await db.quotations.find_one({"_id": ObjectId(quotation_id)})
    if not doc:
        raise QuotationAgentError("Quotation not found.")
    await update_deal_stage(
        db, str(doc["deal_id"]), DealStageUpdate(stage=LeadStage.QUOTATION_SENT, actor=approver), bypass_high_value_gate=True
    )
    await db.quotations.update_one(
        {"_id": doc["_id"]}, {"$set": {"status": QuotationStatus.SENT.value, "sent_at": now, "updated_at": now}}
    )
    await _supersede_earlier(db, doc, now)
    return await deliver(db, quotation_id, now=now)


def _summary_lines(doc: dict) -> str:
    return f"Total {rs(doc['total_amount'])}" + (f" (after {doc['discount_pct']:g}% discount)" if doc["discount_pct"] else "")


async def _send_one(
    db, lead_id: str, channel: MessageChannel, subject: str, body: str, template: str, pdf: bytes | None, qid: str, now,
    html: str | None = None,
) -> bool:
    try:
        await send_message(
            db, lead_id, channel, subject=subject if channel == MessageChannel.EMAIL else None, body=body,
            html=html if channel == MessageChannel.EMAIL else None,
            attachments=[Attachment(filename="Quotation.pdf", content_type="application/pdf", data=pdf)] if (pdf and channel == MessageChannel.EMAIL) else None,
            template_id=template if channel == MessageChannel.WHATSAPP else None,
            related={"type": "quotation", "id": qid}, now=now,
        )
        return True
    except (ChannelBlockedError, ChannelSendError):
        return False


async def deliver(db: AsyncIOMotorDatabase, quotation_id: str, *, now: datetime | None = None) -> bool:
    """Forward a sent quotation to the lead on every channel they allow, with a
    secure link to review it, download the PDF and answer. True if at least one went out."""
    from app.services.portal import purposes  # noqa: F401
    from app.services.portal.service import create_link
    from app.services.quotation_agent import purposes as quotation_purposes  # noqa: F401

    now = now or datetime.now(timezone.utc)
    doc = await db.quotations.find_one({"_id": ObjectId(quotation_id)})
    lead = await get_lead(db, str(doc["lead_id"])) if doc else None
    if not doc or not lead:
        return False
    channels = deliverable_channels(lead)
    if not channels:
        await raise_escalation(
            db, type="quotation_undeliverable", title=f"Can't send {lead['name']} the quotation",
            reason="The lead has no consented channel with an address (WhatsApp or email). Send the PDF yourself.",
            options=[DecisionOption(key="handled", label="I'll send it myself", style="primary")],
            dedupe_key=f"quotation_undeliverable:{doc['_id']}", lead_id=str(doc["lead_id"]),
            ref_type="quotation", ref_id=quotation_id, now=now,
        )
        return False

    link = await create_link(db, str(doc["lead_id"]), "quotation_response", ref_id=quotation_id,
                             ttl_days=settings.estate360_quotation_validity_days, now=now)
    project = (await _unit_project(db, doc["unit_id"]))[1] or {}
    first = (lead["name"] or "there").split()[0]
    revised = doc["version"] > 1
    intro = "your updated quotation" if revised else "your quotation"
    body = (
        f"Hi {first}, {intro} from Vastu Realty{' for ' + project['name'] if project.get('name') else ''} is ready. "
        f"{_summary_lines(doc)}. Review it, download the PDF, or tell us what you'd like changed: {link.url}"
    )
    unit = (await _unit_project(db, doc["unit_id"]))[0]
    issued = _aware(doc["created_at"])
    subject, text, html = build_quotation_email(
        lead_name=lead["name"], quotation_no=quote_no(doc), version=doc["version"],
        valid_until=issued + timedelta(days=settings.estate360_quotation_validity_days), project=project, unit=unit,
        base_price=doc["base_price"], discount_pct=doc["discount_pct"], total=doc["total_amount"], respond_url=link.url,
        kind=doc.get("kind"),
    )
    pdf = doc.get("pdf") or await render_pdf(db, doc)  # a quotation made by hand has none yet — build it now
    sent_on = []
    for ch in channels:
        email = ch == MessageChannel.EMAIL
        if await _send_one(db, str(doc["lead_id"]), ch, subject if email else "Your quotation from Vastu Realty", text if email else body,
                           T_UPDATE if revised else T_SENT, pdf, quotation_id, now, html=html if email else None):
            sent_on.append(ch.value)
    if not sent_on:
        return False
    await db.quotations.update_one(
        {"_id": doc["_id"]},
        {"$set": {"delivered_at": now, "delivery_channels": sent_on, "chase_sends": 0, "last_chase_at": None, "updated_at": now}},
    )
    return True


# ---- the lead's response ---------------------------------------------------------------------------------------

async def handle_response(db: AsyncIOMotorDatabase, quotation_id: str, answers: dict, *, now: datetime | None = None) -> str:
    from app.services.lead.stage_actions import change_lead_stage

    now = now or datetime.now(timezone.utc)
    doc = await db.quotations.find_one({"_id": ObjectId(quotation_id)})
    if not doc or doc["status"] not in (QuotationStatus.SENT.value, QuotationStatus.ACCEPTED.value):
        raise QuotationAgentError("This quotation is no longer open.")
    choice = answers["choice"]
    if choice != "approve" and doc["status"] != QuotationStatus.SENT.value:
        raise QuotationAgentError("This quotation has already been approved.")

    if choice == "approve":
        await accept_quotation(db, quotation_id, actor="Lead")
        return "Thank you! Your approval is recorded. Our team will send your booking details shortly."

    if choice == "decline":
        await db.quotations.update_one(
            {"_id": doc["_id"]}, {"$set": {"status": QuotationStatus.EXPIRED.value, "buyer_response": "declined", "updated_at": now}}
        )
        try:
            await change_lead_stage(db, str(doc["lead_id"]), LeadStage.NURTURING, actor=AGENT)
        except ValueError:
            pass
        return "Understood — thank you for letting us know. We'll stay in touch."

    ctype = answers.get("change_type")
    if not ctype:
        raise QuotationAgentError("Please tell us what you'd like changed.")
    comments = (answers.get("comments") or "").strip() or None
    desired = answers.get("desired_discount")
    unit_choice = answers.get("unit")

    deal = await db.deals.find_one({"_id": doc["deal_id"]})
    lead = await get_lead(db, str(doc["lead_id"]))
    change_note = {"price": "a better price", "flat": "a different flat", "other": "other changes"}[ctype]
    if desired:
        change_note += f" (asked for {float(desired):g}%)"
    if comments:
        change_note += f" — “{comments[:200]}”"
    await db.quotations.update_one(
        {"_id": doc["_id"]},
        {"$set": {"buyer_response": "changes_requested", "change_note": change_note, "updated_at": now,
                  "pending_request": {"type": ctype, "requested_pct": float(desired) if desired else None, "unit_id": unit_choice, "comments": comments}}},
    )

    revisions = await db.quotations.count_documents({"deal_id": doc["deal_id"]}) - 1
    if revisions >= MAX_REVISIONS:
        await _escalate_needs_human(db, doc, f"{revisions} revisions have been sent already. The lead now wants {change_note}.", now)
        return "Thank you — our team will get in touch with you personally."

    if ctype == "price":
        return await _revise_price(db, lead, deal, doc, float(desired) if desired else None, change_note, now)
    if ctype == "flat":
        if not unit_choice or unit_choice not in (deal.get("units_of_interest") or []):
            raise QuotationAgentError("Please choose which flat you'd like instead.")
        await draft_quotation(db, str(doc["lead_id"]), deal, unit_choice, doc["discount_pct"],
                              note="Revised for the flat you asked about.", change_note=change_note, now=now)
        return "Thanks — we're preparing an updated quotation for that flat and will send it shortly."
    await _escalate_needs_human(db, doc, f"The lead asked for: {change_note}.", now)
    return "Thank you — our team will get in touch with you personally."


async def _revise_price(db, lead, deal, doc: dict, requested: float | None, change_note: str, now) -> str:
    step = settings.estate360_quotation_discount_step_pct
    cap = settings.estate360_quotation_max_auto_discount_pct
    current = doc["discount_pct"]
    target = requested if requested and requested > current else current + step
    if target > cap:
        await raise_escalation(
            db, type="quotation_discount_request",
            title=f"{lead['name']} wants a bigger discount than the system may offer",
            reason=f"They asked for {target:g}%; the system may offer up to {cap:g}% (currently {current:g}%). {change_note}.",
            options=[
                DecisionOption(key="offer_max", label=f"Offer {cap:g}%"),
                DecisionOption(key="offer_requested", label=f"Offer {target:g}% (manager approval)", style="primary"),
                DecisionOption(key="decline", label="Keep the current price", style="danger"),
            ],
            dedupe_key=f"quotation_discount_request:{doc['_id']}", lead_id=str(doc["lead_id"]),
            ref_type="quotation", ref_id=str(doc["_id"]), now=now,
        )
        await db.quotations.update_one({"_id": doc["_id"]}, {"$set": {"pending_request.target_pct": target}})
        return "Thank you — we're reviewing your request and will get back to you shortly."
    await draft_quotation(db, str(doc["lead_id"]), deal, str(doc["unit_id"]), target,
                          note=f"Revised at your request — discount now {target:g}%.", change_note=change_note, now=now)
    return "Thanks — we're preparing an updated quotation and will send it shortly."


async def _escalate_needs_human(db, doc: dict, reason: str, now) -> None:
    lead = await get_lead(db, str(doc["lead_id"]))
    await raise_escalation(
        db, type="quotation_needs_human", title=f"{lead['name'] if lead else 'A lead'} needs a personal follow-up on the quotation",
        reason=reason,
        options=[
            DecisionOption(key="handle", label="I'll handle it", style="primary"),
            DecisionOption(key="nurture", label="Move to Nurturing"),
            DecisionOption(key="lost", label="Mark as Lost", style="danger"),
        ],
        dedupe_key=f"quotation_needs_human:{doc['_id']}", lead_id=str(doc["lead_id"]),
        ref_type="quotation", ref_id=str(doc["_id"]), now=now,
    )


# ---- autonomous operation ---------------------------------------------------------------------------------------------

async def run_autonomous(db: AsyncIOMotorDatabase, llm, lead_id: str, *, now: datetime | None = None) -> str:
    """One autonomous step for a lead in Site Visit Completed / Quotation Sent.
    Returns "drafted", "unit_requested", "delivered", "chased", "escalated" or "skipped:<why>"."""
    now = now or datetime.now(timezone.utc)
    lead = await get_lead(db, lead_id)
    if not lead:
        return "skipped:no_lead"
    stage = LeadStage(lead["customer_state"]["stage"])
    deal = await open_deal(db, lead["_id"])
    if not deal:
        return "skipped:no_deal"
    if deal.get("quotation_paused"):
        return "skipped:paused"
    quotes = await deal_quotations(db, deal["_id"])

    if stage == LeadStage.QUALIFIED:
        # Quotation-first: the lead chose a home from the shortlist email, so quote it before any visit.
        unit_id = deal.get("confirmed_unit_id")
        if not unit_id:
            return "skipped:no_home_chosen"
        if any(q.get("awaiting_confirmation") or q["status"] in (QuotationStatus.SENT.value, QuotationStatus.ACCEPTED.value) for q in quotes):
            return "skipped:has_quotation"
        if not deliverable_channels(lead):
            return "skipped:no_channel"
        if await db.escalations.find_one({"lead_id": lead["_id"], "type": "quotation_needs_human", "status": "open"}):
            return "skipped:awaiting_decision"
        try:
            await draft_quotation(db, lead_id, deal, str(unit_id), 0.0, now=now)
        except UnitNotFoundError:
            return "skipped:unit_missing"
        return "drafted"

    if stage == LeadStage.SITE_VISIT_COMPLETED:
        has_final = any(q.get("kind") == "final" and q["status"] in (QuotationStatus.SENT.value, QuotationStatus.ACCEPTED.value) for q in quotes)
        awaiting = any(q.get("awaiting_confirmation") for q in quotes)
        if quotes and not has_final and not awaiting and lead["customer_state"].get("visit_outcome") == "positive":
            # The visit is done and the lead already holds an ESTIMATE: re-issue it as a FINAL quotation (a person
            # confirms it, then it goes out and supersedes the estimate).
            unit_id = await confirmed_unit(db, deal)
            if unit_id and deliverable_channels(lead) and not await db.escalations.find_one(
                {"lead_id": lead["_id"], "type": "quotation_needs_human", "status": "open"}
            ):
                try:
                    final = await draft_quotation(db, lead_id, deal, unit_id, 0.0, kind="final", now=now)
                except UnitNotFoundError:
                    return "skipped:unit_missing"
                if settings.estate360_final_quotation_auto_send and not final.get("human_approval_required"):
                    await release(db, str(final["_id"]), "Auto (after the visit)", now=now)   # the final quotation goes out by itself
                    return "delivered"
                return "drafted"
        carried = await _carry_quotation_forward(db, deal, quotes)
        if carried:
            return carried
        if lead["customer_state"].get("visit_outcome") != "positive":
            return "skipped:visit_not_positive"
        if any(q.get("awaiting_confirmation") or q["status"] in (QuotationStatus.SENT.value, QuotationStatus.ACCEPTED.value) for q in quotes):
            return "skipped:has_quotation"
        if not deliverable_channels(lead):
            return "skipped:no_channel"
        # A person was asked about this lead (e.g. none of the flats suited them) — wait for them.
        if await db.escalations.find_one({"lead_id": lead["_id"], "type": "quotation_needs_human", "status": "open"}):
            return "skipped:awaiting_decision"
        unit_id = await confirmed_unit(db, deal)
        if not unit_id:
            return await _request_unit(db, lead, deal, now)
        try:
            await draft_quotation(db, lead_id, deal, unit_id, 0.0, now=now)
        except UnitNotFoundError:
            return "skipped:unit_missing"
        return "drafted"

    if stage == LeadStage.QUOTATION_SENT:
        if any(q.get("awaiting_confirmation") for q in quotes):
            return "skipped:awaiting_confirmation"
        sent = next((q for q in quotes if q["status"] == QuotationStatus.SENT.value), None)
        if not sent:
            return "skipped:no_open_quotation"
        if not sent.get("delivered_at"):
            if sent.get("sent_at") and _aware(sent["sent_at"]) >= now - timedelta(days=AUTO_DELIVER_WINDOW_DAYS):
                return "delivered" if await deliver(db, str(sent["_id"]), now=now) else "skipped:not_delivered"
            return "skipped:old_undelivered"
        if sent.get("buyer_response") == "changes_requested":
            return "skipped:revising"
        return await _chase(db, lead, sent, now)
    return "skipped:wrong_stage"


async def _chase(db, lead: dict, sent: dict, now: datetime) -> str:
    from app.services.portal import purposes  # noqa: F401
    from app.services.portal.service import create_link
    from app.services.quotation_agent import purposes as quotation_purposes  # noqa: F401

    last = _aware(sent.get("last_chase_at") or sent["delivered_at"])
    if now < last + timedelta(days=CHASE_AFTER_DAYS):
        return "skipped:waiting"
    if sent.get("chase_sends", 0) >= MAX_CHASES:
        await db.quotations.update_one({"_id": sent["_id"]}, {"$set": {"chase_closed": True}})
        _, created = await raise_escalation(
            db, type="quotation_no_response", title=f"{lead['name']} hasn't answered the quotation",
            reason=f"The quotation was sent and followed up {MAX_CHASES} times without a reply.",
            options=[
                DecisionOption(key="resend", label="Remind them again", style="primary"),
                DecisionOption(key="nurture", label="Move to Nurturing"),
                DecisionOption(key="lost", label="Mark as Lost", style="danger"),
            ],
            dedupe_key=f"quotation_no_response:{sent['_id']}:{sent.get('resend_round', 0)}", lead_id=str(lead["_id"]),
            ref_type="quotation", ref_id=str(sent["_id"]), now=now,
        )
        return "escalated" if created else "skipped:already_escalated"
    if sent.get("chase_closed"):
        return "skipped:awaiting_decision"
    link = await create_link(db, str(lead["_id"]), "quotation_response", ref_id=str(sent["_id"]),
                             ttl_days=settings.estate360_quotation_validity_days, now=now)
    first = (lead["name"] or "there").split()[0]
    body = f"Hi {first}, just checking in on your quotation — {_summary_lines(sent)}. You can review it and respond here: {link.url}"
    ok = False
    for ch in deliverable_channels(lead):
        ok = await _send_one(db, str(lead["_id"]), ch, "Your quotation from Vastu Realty", body, T_UPDATE, None, str(sent["_id"]), now) or ok
    await db.quotations.update_one({"_id": sent["_id"]}, {"$set": {"last_chase_at": now}, "$inc": {"chase_sends": 1}})
    return "chased" if ok else "skipped:chase_not_sent"


async def _request_unit(db, lead: dict, deal: dict, now: datetime) -> str:
    """The flat isn't clear (several candidates, or the site head and lead picked different ones): ask the lead."""
    from app.services.portal import purposes  # noqa: F401
    from app.services.portal.service import create_link
    from app.services.quotation_agent import purposes as quotation_purposes  # noqa: F401

    req = await db.quotation_unit_requests.find_one({"deal_id": deal["_id"], "status": "pending"})
    if req:
        if req.get("last_sent_at") and now < _aware(req["last_sent_at"]) + timedelta(days=UNIT_REQUEST_RESEND_DAYS):
            return "skipped:waiting_for_unit"
        if req["sends"] >= MAX_UNIT_REQUESTS:
            await db.quotation_unit_requests.update_one({"_id": req["_id"]}, {"$set": {"status": "closed"}})
            _, created = await raise_escalation(
                db, type="quotation_needs_human", title=f"{lead['name']} hasn't confirmed which flat they want",
                reason=f"They were asked {MAX_UNIT_REQUESTS} times. Pick the flat yourself or take over.",
                options=[DecisionOption(key="handle", label="I'll handle it", style="primary"),
                         DecisionOption(key="nurture", label="Move to Nurturing"), DecisionOption(key="lost", label="Mark as Lost", style="danger")],
                dedupe_key=f"quotation_unit_unconfirmed:{req['_id']}", lead_id=str(lead["_id"]), ref_type="lead", ref_id=str(lead["_id"]), now=now,
            )
            return "escalated" if created else "skipped:already_escalated"
    else:
        req = {"deal_id": deal["_id"], "lead_id": lead["_id"], "status": "pending", "sends": 0, "created_at": now}
        req["_id"] = (await db.quotation_unit_requests.insert_one(req)).inserted_id

    link = await create_link(db, str(lead["_id"]), "quotation_unit_confirm", ref_id=str(req["_id"]), ttl_days=7, now=now)
    first = (lead["name"] or "there").split()[0]
    body = f"Hi {first}, to prepare your quotation we'd like to confirm which home you have in mind. Please choose here: {link.url}"
    ok = False
    for ch in deliverable_channels(lead):
        ok = await _send_one(db, str(lead["_id"]), ch, "Which home would you like a quotation for?", body, T_UPDATE, None, str(req["_id"]), now) or ok
    if not ok:
        return "skipped:unit_request_not_sent"
    await db.quotation_unit_requests.update_one({"_id": req["_id"]}, {"$set": {"last_sent_at": now}, "$inc": {"sends": 1}})
    return "unit_requested"
