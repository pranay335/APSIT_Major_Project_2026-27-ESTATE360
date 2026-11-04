"""Lead Service business logic — Database_Design_V1.md §4.2-4.3,
SRS FR-LEAD-001 through FR-LEAD-005.
"""
import re
from datetime import datetime, timezone

from bson import ObjectId
from motor.motor_asyncio import AsyncIOMotorDatabase

from app.core.config import settings
from app.services.campaign.service import _resolve_campaign_ids, campaign_exists
from app.services.lead.dedup import find_existing_lead, normalize_phone
from app.services.lead.schemas import (
    Consent,
    ConsentChannel,
    ConsentUpdate,
    CustomerState,
    Disposition,
    LeadCreate,
    LeadOut,
    LeadStage,
    PreferencesUpdate,
    PreLeadCreate,
    PreLeadOut,
    ScoreBreakdown,
    ScoreFactor,
)
from app.services.lead.scoring import (
    compute_lead_score,
    compute_win_probability,
    lead_score_factors,
    scores_unlocked,
    win_probability_factors,
)

_PREFERENCE_FIELDS = ("budget_min", "budget_max", "configuration_preference", "location_preference")

# Touchpoint-level attribution fields carried by both LeadCreate (first
# touchpoint) and PreLeadCreate (subsequent touchpoints) — spec §17: every
# Pre-Lead retains its OWN attribution regardless of which channel it came
# from, rather than only the Campaign-level defaults.
ATTRIBUTION_FIELDS = (
    "utm_source", "utm_medium", "utm_campaign", "utm_content", "utm_term",
    "portal_listing_id", "portal_campaign_id",
    "offline_location", "offline_reference", "event_name", "hoarding_code",
    "referrer_id", "referral_code", "referral_type",
)


class InvalidCampaignError(ValueError):
    """Raised when campaign_id does not reference an existing Child Campaign
    — FR-CAM-003: Lead/Pre-Lead creation must fail validation, not silently
    accept an unattributed source."""


class ContactConflictError(ValueError):
    """The corrected phone or email already belongs to another lead (named in the message)."""


class InvalidContactError(ValueError):
    """A corrected value is not a usable name, email or phone number."""


class LeadNotFoundError(ValueError):
    """Raised when a Pre-Lead is being logged against a lead_id that
    doesn't exist."""


def _extract_attribution(payload) -> dict:
    return {field: getattr(payload, field) for field in ATTRIBUTION_FIELDS}


async def _insert_pre_lead(
    db: AsyncIOMotorDatabase,
    *,
    lead_id,
    channel: str,
    campaign_id: str,
    raw_inquiry: str | None,
    disposition: str,
    contacted_at: datetime,
    attribution: dict | None = None,
) -> dict:
    """Shared insert path for Database_Design_V1.md §4.3 — used both by
    create_lead's automatic touchpoint logging and by the manual
    POST /leads/{leadId}/pre-leads endpoint, so the two never drift."""
    doc = {
        "lead_id": lead_id,
        "channel": channel,
        "campaign_id": campaign_id,
        "contacted_at": contacted_at,
        "raw_inquiry": raw_inquiry,
        "disposition": disposition,
        "created_at": contacted_at,
        **{field: None for field in ATTRIBUTION_FIELDS},
        **(attribution or {}),
    }
    result = await db.pre_leads.insert_one(doc)
    doc["_id"] = result.inserted_id
    return doc


DEFAULT_CONSENT_METHOD = "default_demo"


def _initial_consent(now: datetime) -> Consent:
    """A new lead's starting consent. With the demo default on, every channel is
    granted and labelled so it can be told apart from consent a person gave."""
    if not settings.estate360_demo_consent_default:
        return Consent()
    granted = lambda: ConsentChannel(granted=True, captured_at=now, method=DEFAULT_CONSENT_METHOD)  # noqa: E731
    return Consent(call=granted(), whatsapp=granted(), email=granted())


async def create_lead(db: AsyncIOMotorDatabase, payload: LeadCreate) -> LeadOut:
    if not await campaign_exists(db, payload.campaign_id):
        raise InvalidCampaignError(f"campaign_id {payload.campaign_id!r} does not reference an existing campaign")

    now = datetime.now(timezone.utc)
    existing = await find_existing_lead(db, payload.phone, payload.email)

    if existing:
        # FR-LEAD-002: known customer, new touchpoint -> Pre-Lead only, no new Lead.
        await _insert_pre_lead(
            db,
            lead_id=existing["_id"],
            channel=payload.channel,
            campaign_id=payload.campaign_id,
            raw_inquiry=payload.raw_inquiry,
            disposition=Disposition.REPEAT_CONTACT.value,
            contacted_at=now,
            attribution=_extract_attribution(payload),
        )
        # Latest-touch attribution updates on every new touchpoint; original
        # (first-touch) is never rewritten (spec §9/§32 Rule 3).
        await db.leads.update_one(
            {"_id": existing["_id"]},
            {"$set": {"latest_campaign_id": payload.campaign_id, "updated_at": now}},
        )
        await recompute_scores(db, str(existing["_id"]))  # FR-LEAD-006 — a new touchpoint is an interaction
        refreshed = await get_lead(db, str(existing["_id"]))
        return to_out(refreshed, deduplicated=True)

    # FR-LEAD-001/003: new Lead + initial Pre-Lead. FR-LEAD-006/007: initial
    # score/probability computed from the real facts already known at
    # creation (stage=New, no consent, no preferences, 1 touchpoint) rather
    # than a placeholder 0/null.
    lead_doc = {
        "name": payload.name,
        "phone": normalize_phone(payload.phone),
        "email": payload.email,
        "campaign_id": payload.campaign_id,
        "original_campaign_id": payload.campaign_id,
        "latest_campaign_id": payload.campaign_id,
        "customer_state": CustomerState(last_interaction_at=now).model_dump(),
        "consent": _initial_consent(now).model_dump(),
        "lead_score": compute_lead_score(
            LeadStage.NEW, has_any_consent=False, has_any_preference=False, pre_lead_count=1
        ),
        "win_probability": compute_win_probability(LeadStage.NEW),
        "created_at": now,
        "updated_at": now,
        "deleted_at": None,
    }
    result = await db.leads.insert_one(lead_doc)
    lead_doc["_id"] = result.inserted_id

    await _insert_pre_lead(
        db,
        lead_id=result.inserted_id,
        channel=payload.channel,
        campaign_id=payload.campaign_id,
        raw_inquiry=payload.raw_inquiry,
        disposition=Disposition.FIRST_CONTACT.value,
        contacted_at=now,
        attribution=_extract_attribution(payload),
    )

    # TODO (Sprint 3+, FR-LEAD-004): dispatch LLM extraction of budget/config/
    # location/timeline from raw_inquiry, and emit `lead.created` onto the
    # event bus (System_Architecture_V1.md §5) once the Agent Runtime and
    # Redis Streams wiring exist (Sprint 4-5 per Project_Plan_V1.md).

    return to_out(lead_doc, deduplicated=False)


async def get_lead(db: AsyncIOMotorDatabase, lead_id: str) -> dict | None:
    return await db.leads.find_one({"_id": ObjectId(lead_id)})


async def _score_inputs(db: AsyncIOMotorDatabase, doc: dict, feedback_interest_level: str | None = None) -> dict:
    """The facts both scores are computed from — one place, so what is shown
    to the user is exactly what was used."""
    consent = doc.get("consent", {})
    state = doc.get("customer_state", {})
    return {
        "stage": LeadStage(state["stage"]),
        # Consent switched on by default (demo) isn't evidence of intent, so it
        # doesn't count toward the score — only consent someone actually gave.
        "has_any_consent": any(
            isinstance(c, dict) and c.get("granted") and c.get("method") != DEFAULT_CONSENT_METHOD
            for c in consent.values()
        ),
        "has_any_preference": any(state.get(k) not in (None, "") for k in _PREFERENCE_FIELDS),
        "pre_lead_count": await db.pre_leads.count_documents({"lead_id": doc["_id"]}),
        "intent": state.get("intent"),
        # Remembered on the lead so later recomputes don't silently drop it.
        "interest_level": feedback_interest_level or doc.get("feedback_interest_level"),
    }


async def recompute_scores(
    db: AsyncIOMotorDatabase, lead_id: str, *, feedback_interest_level: str | None = None
) -> None:
    """FR-LEAD-006/007 — called after every logged interaction (a
    qualification call attempt, a new touchpoint, a site visit outcome).
    Silently no-ops for an unknown lead_id so callers never need a
    try/except just to keep a score fresh."""
    doc = await get_lead(db, lead_id)
    if not doc:
        return
    i = await _score_inputs(db, doc, feedback_interest_level)
    lead_score = compute_lead_score(
        i["stage"], has_any_consent=i["has_any_consent"], has_any_preference=i["has_any_preference"],
        pre_lead_count=i["pre_lead_count"], intent=i["intent"],
    )
    win_probability = compute_win_probability(i["stage"], i["interest_level"], i["intent"])
    updates = {"lead_score": lead_score, "win_probability": win_probability}
    if feedback_interest_level:
        updates["feedback_interest_level"] = feedback_interest_level
    await db.leads.update_one({"_id": ObjectId(lead_id)}, {"$set": updates})


async def get_score_breakdown(db: AsyncIOMotorDatabase, lead_id: str) -> ScoreBreakdown:
    """GET /leads/{id}/score-breakdown. Hidden (no numbers, no factors) until
    the lead has actually been contacted."""
    doc = await get_lead(db, lead_id)
    if not doc:
        raise LeadNotFoundError(f"Lead {lead_id!r} does not exist")
    i = await _score_inputs(db, doc)
    if not scores_unlocked(i["stage"]):
        return ScoreBreakdown(
            unlocked=False,
            hidden_reason="Scores appear after the first contact with this lead — nothing is known about them yet.",
        )
    lead_factors = lead_score_factors(
        i["stage"], has_any_consent=i["has_any_consent"], has_any_preference=i["has_any_preference"],
        pre_lead_count=i["pre_lead_count"], intent=i["intent"],
    )
    win_factors = win_probability_factors(i["stage"], i["interest_level"], i["intent"])
    return ScoreBreakdown(
        unlocked=True,
        lead_score=max(0, min(100, sum(f["points"] for f in lead_factors))),
        win_probability=max(0, min(100, sum(f["points"] for f in win_factors))),
        lead_factors=[ScoreFactor(**f) for f in lead_factors],
        win_factors=[ScoreFactor(**f) for f in win_factors],
    )


async def update_consent(db: AsyncIOMotorDatabase, lead_id: str, payload: ConsentUpdate) -> LeadOut:
    """PATCH /leads/{leadId}/consent — the real, non-simulated basis for the
    Governance Engine's consent_check (FR-GOV-005). Revoking sets
    captured_at back to None rather than leaving a stale grant timestamp."""
    if not await get_lead(db, lead_id):
        raise LeadNotFoundError(f"Lead {lead_id!r} does not exist")

    now = datetime.now(timezone.utc)
    channel = payload.channel.value
    await db.leads.update_one(
        {"_id": ObjectId(lead_id)},
        {
            "$set": {
                f"consent.{channel}.granted": payload.granted,
                f"consent.{channel}.captured_at": now if payload.granted else None,
                f"consent.{channel}.method": payload.method,
                "updated_at": now,
            }
        },
    )
    updated = await get_lead(db, lead_id)
    return to_out(updated)


async def update_preferences(db: AsyncIOMotorDatabase, lead_id: str, payload: PreferencesUpdate) -> LeadOut:
    """PATCH /leads/{leadId}/preferences — feeds the Property Matching
    Agent. Only fields explicitly present in the request are written
    (exclude_unset), so a partial update never resets an already-captured
    preference back to null."""
    if not await get_lead(db, lead_id):
        raise LeadNotFoundError(f"Lead {lead_id!r} does not exist")

    fields = payload.model_dump(exclude_unset=True)
    if not fields:
        return to_out(await get_lead(db, lead_id))

    now = datetime.now(timezone.utc)
    updates = {f"customer_state.{k}": (v.value if hasattr(v, "value") else v) for k, v in fields.items()}
    updates["updated_at"] = now
    await db.leads.update_one({"_id": ObjectId(lead_id)}, {"$set": updates})
    updated = await get_lead(db, lead_id)
    return to_out(updated)


_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


async def update_contact(
    db: AsyncIOMotorDatabase, lead_id: str, *, name: str | None = None, email: str | None = None,
    phone: str | None = None, actor: str = "Manual",
) -> tuple[LeadOut, dict]:
    """Correct a lead's name, email or phone. A wrong email or phone silently blocks the shortlist, quotation and
    calls, and nothing else could fix it. Returns the lead and what changed ({field: [old, new]}).

    A phone or email already on ANOTHER lead is refused (that would make two leads one person) and the other lead is
    named. The change is written to the lead's history, so it can be audited."""
    doc = await get_lead(db, lead_id)
    if not doc:
        raise LeadNotFoundError(f"Lead {lead_id!r} does not exist")

    new: dict = {}
    if name is not None:
        if not name.strip():
            raise InvalidContactError("The name can't be empty.")
        new["name"] = name.strip()
    if email is not None:
        if not _EMAIL.match(email.strip()):
            raise InvalidContactError("That doesn't look like an email address.")
        new["email"] = email.strip()
    if phone is not None:
        digits = re.sub(r"\D", "", phone)
        if len(digits) < 10:
            raise InvalidContactError("A phone number needs at least 10 digits.")
        new["phone"] = normalize_phone(phone)

    changes = {k: [doc.get(k), v] for k, v in new.items() if doc.get(k) != v}
    if not changes:
        return to_out(doc), {}

    for field, label in (("phone", "phone number"), ("email", "email")):
        if field in changes:
            other = await db.leads.find_one({"_id": {"$ne": doc["_id"]}, field: changes[field][1]})
            if other:
                raise ContactConflictError(f"That {label} already belongs to another lead ({other.get('name', 'unnamed')}).")

    now = datetime.now(timezone.utc)
    await db.leads.update_one({"_id": doc["_id"]}, {"$set": {**{k: v[1] for k, v in changes.items()}, "updated_at": now}})
    stage = doc["customer_state"]["stage"]
    summary = "; ".join(f"{k}: {old or '-'} -> {new_}" for k, (old, new_) in changes.items())
    await db.lead_stage_events.insert_one(
        {"lead_id": doc["_id"], "from_stage": stage, "to_stage": stage, "reason": f"Contact corrected ({summary})", "actor": actor, "at": now}
    )
    return to_out(await get_lead(db, lead_id)), changes


async def list_pre_leads(db: AsyncIOMotorDatabase, lead_id: str) -> list[dict]:
    """GET /leads/{leadId}/pre-leads — API_Specification_V1.md §4.
    Ordered by contacted_at desc, per Database_Design_V1.md §7 index."""
    cursor = db.pre_leads.find({"lead_id": ObjectId(lead_id)}).sort([("contacted_at", -1), ("_id", -1)])
    return [doc async for doc in cursor]


async def add_manual_pre_lead(db: AsyncIOMotorDatabase, lead_id: str, payload: PreLeadCreate) -> PreLeadOut:
    """POST /leads/{leadId}/pre-leads — manually log a touchpoint (e.g. a
    staff-logged walk-in) against an existing Lead."""
    if not await get_lead(db, lead_id):
        raise LeadNotFoundError(f"Lead {lead_id!r} does not exist")
    if not await campaign_exists(db, payload.campaign_id):
        raise InvalidCampaignError(f"campaign_id {payload.campaign_id!r} does not reference an existing campaign")

    now = datetime.now(timezone.utc)
    doc = await _insert_pre_lead(
        db,
        lead_id=ObjectId(lead_id),
        channel=payload.channel.value,
        campaign_id=payload.campaign_id,
        raw_inquiry=payload.raw_inquiry,
        disposition=payload.disposition.value,
        contacted_at=now,
        attribution=_extract_attribution(payload),
    )
    await db.leads.update_one(
        {"_id": ObjectId(lead_id)},
        {"$set": {"latest_campaign_id": payload.campaign_id, "updated_at": now}},
    )
    await recompute_scores(db, lead_id)  # FR-LEAD-006 — a new touchpoint is an interaction
    return pre_lead_to_out(doc)


async def list_leads(
    db: AsyncIOMotorDatabase, *, stage: str | None = None, campaign_id: str | None = None, limit: int = 50
) -> list[dict]:
    """GET /leads — API_Specification_V1.md §4. Filter by
    customerState.stage and/or campaign_id (matches a Lead's own
    campaign_id — the campaign it's currently attributed to; used by
    Campaign Detail's "View All Leads" link). campaign_id may be a Parent
    Campaign id — a Parent has no Leads of its own (they only ever
    attribute to a Child's campaign_id), so it's resolved to that Parent's
    children first, same as every other Parent rollup query."""
    query: dict = {}
    if stage:
        query["customer_state.stage"] = stage
    if campaign_id:
        campaign_ids, children = await _resolve_campaign_ids(db, campaign_id)
        query["campaign_id"] = {"$in": campaign_ids} if children else campaign_id
    cursor = db.leads.find(query).sort("created_at", -1).limit(limit)
    leads = [doc async for doc in cursor]

    if leads:
        lead_ids = [doc["_id"] for doc in leads]
        pipeline = [
            {"$match": {"lead_id": {"$in": lead_ids}}},
            {"$group": {"_id": "$lead_id", "count": {"$sum": 1}}},
        ]
        counts = {row["_id"]: row["count"] async for row in db.pre_leads.aggregate(pipeline)}
        for doc in leads:
            doc["pre_lead_count"] = counts.get(doc["_id"], 0)

    return leads


def to_out(doc: dict, deduplicated: bool = False) -> LeadOut:
    return LeadOut(
        id=str(doc["_id"]),
        name=doc["name"],
        phone=doc["phone"],
        email=doc.get("email"),
        campaign_id=doc["campaign_id"],
        original_campaign_id=doc.get("original_campaign_id", doc["campaign_id"]),
        latest_campaign_id=doc.get("latest_campaign_id", doc["campaign_id"]),
        customer_state=CustomerState(**doc["customer_state"]),
        consent=Consent(**doc["consent"]),
        lead_score=doc.get("lead_score", 0),
        win_probability=doc.get("win_probability"),
        scores_unlocked=scores_unlocked(LeadStage(doc["customer_state"]["stage"])),
        deduplicated=deduplicated,
        pre_lead_count=doc.get("pre_lead_count", 0),
        created_at=doc["created_at"],
        updated_at=doc["updated_at"],
    )


def pre_lead_to_out(doc: dict) -> PreLeadOut:
    return PreLeadOut(
        id=str(doc["_id"]),
        lead_id=str(doc["lead_id"]),
        channel=doc["channel"],
        campaign_id=doc["campaign_id"],
        contacted_at=doc["contacted_at"],
        raw_inquiry=doc.get("raw_inquiry"),
        disposition=doc["disposition"],
        created_at=doc["created_at"],
        **{field: doc.get(field) for field in ATTRIBUTION_FIELDS},
    )


# Everything keyed by the lead. Ids are stored as ObjectId in most collections and as a string in a few, so both are matched.
_LEAD_OWNED = (
    "deals", "conversations", "call_records", "site_visits", "visit_invitations", "quotations", "quotation_unit_requests",
    "bookings", "booking_requests", "follow_ups", "pre_leads", "outbox", "call_attempts", "escalations", "portal_links",
    "lead_stage_events",
)


async def delete_lead_and_data(db: AsyncIOMotorDatabase, lead_id: str) -> bool:
    """Permanently delete a lead and everything attached to it. False only if the lead doesn't exist; a database
    error is raised, not hidden. The governance audit log is kept (it is the compliance record)."""
    if not ObjectId.is_valid(lead_id):
        return False
    oid = ObjectId(lead_id)
    if not await db.leads.find_one({"_id": oid}, {"_id": 1}):
        return False
    both = [oid, str(oid)]
    booking_ids = [b["_id"] async for b in db.bookings.find({"lead_id": {"$in": both}}, {"_id": 1})]
    if booking_ids:
        await db.payment_installments.delete_many({"booking_id": {"$in": booking_ids + [str(b) for b in booking_ids]}})
    deal_ids = [d["_id"] async for d in db.deals.find({"lead_id": {"$in": both}}, {"_id": 1})]
    if deal_ids:
        await db.quotation_unit_requests.delete_many({"deal_id": {"$in": deal_ids}})
    for name in _LEAD_OWNED:
        await db[name].delete_many({"lead_id": {"$in": both}})
    return (await db.leads.delete_one({"_id": oid})).deleted_count > 0
