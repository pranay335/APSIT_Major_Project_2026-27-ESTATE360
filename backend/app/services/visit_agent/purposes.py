"""Portal purposes for the site-visit flow: the lead picks a slot, and later
gives feedback on the visit."""
from bson import ObjectId

from app.services.lead.service import get_lead
from app.services.portal.registry import Purpose, register_purpose
from app.services.portal.schemas import FieldOption, FormField, PortalForm
from app.services.visit_agent import service as visit
from app.services.visit_agent.slots import label

NONE_WORK = "__none__"


async def _first_name(db, link: dict) -> str:
    lead = await get_lead(db, str(link["lead_id"]))
    return ((lead or {}).get("name") or "there").split()[0]


# ---- pick a slot ------------------------------------------------------------------

async def _slot_form(db, link: dict) -> PortalForm:
    inv = await db.visit_invitations.find_one({"_id": ObjectId(link["ref_id"])})
    if not inv or inv["status"] != "pending":
        raise ValueError("This invitation is no longer open.")
    options = [FieldOption(value=visit._aware(s).isoformat(), label=label(s)) for s in inv["slots"]]
    options.append(FieldOption(value=NONE_WORK, label="None of these work for me"))
    return PortalForm(
        purpose="visit_slot_pick",
        title="Choose a time for your site visit",
        description="Pick the time that suits you best. The visit takes about an hour.",
        lead_first_name=await _first_name(db, link),
        fields=[FormField(name="slot", label="Available times", type="radio", options=options)],
        submit_label="Confirm my visit",
    )


async def _slot_submit(db, link: dict, answers: dict) -> str:
    try:
        if answers["slot"] == NONE_WORK:
            return await visit.decline_invitation(db, link["ref_id"])
        return await visit.book_from_invitation(db, link["ref_id"], answers["slot"])
    except visit.VisitAgentError as e:
        raise ValueError(str(e)) from e


register_purpose(Purpose(key="visit_slot_pick", build_form=_slot_form, handle_submit=_slot_submit, ttl_days=7))


# ---- reschedule from the visit email -------------------------------------------------------------

async def _reschedule_form(db, link: dict) -> PortalForm:
    from datetime import datetime, timezone

    doc = await db.site_visits.find_one({"_id": ObjectId(link["ref_id"])})
    if not doc or doc.get("evaluation") or doc.get("attended") is not None:
        raise ValueError("This visit can no longer be moved. Please call us.")
    slots = (await visit.free_slots(db, datetime.now(timezone.utc), exclude_visit_id=doc["_id"]))[:8]
    if not slots:
        raise ValueError("There are no free times to move to right now. Please call us and we will arrange one.")
    options = [FieldOption(value=visit._aware(s).isoformat(), label=label(s)) for s in slots]
    return PortalForm(
        purpose="visit_reschedule",
        title="Reschedule your site visit",
        description=f"Your visit is now on {label(visit._aware(doc['scheduled_at']))}. Pick the new time that suits you.",
        lead_first_name=await _first_name(db, link),
        fields=[FormField(name="slot", label="Available times", type="radio", options=options)],
        submit_label="Move my visit",
    )


async def _reschedule_submit(db, link: dict, answers: dict) -> str:
    try:
        return await visit.reschedule_from_link(db, link["ref_id"], answers["slot"])
    except visit.VisitAgentError as e:
        raise ValueError(str(e)) from e


register_purpose(Purpose(key="visit_reschedule", build_form=_reschedule_form, handle_submit=_reschedule_submit, ttl_days=30))


# ---- feedback after the visit -----------------------------------------------------------

async def _feedback_form(db, link: dict) -> PortalForm:
    doc = await db.site_visits.find_one({"_id": ObjectId(link["ref_id"])})
    if not doc:
        raise ValueError("This visit could not be found.")
    deal = await db.deals.find_one({"_id": doc["deal_id"]}) or {}
    options = []
    for uid in deal.get("units_of_interest") or []:
        try:
            unit = await db.property_units.find_one({"_id": ObjectId(uid)})
            project = await db.property_projects.find_one({"_id": unit["project_id"]}) if unit else None
        except Exception:
            continue
        if unit:
            where = f"{(project or {}).get('name', 'Unit')} · {unit.get('tower') + ' ' if unit.get('tower') else ''}{unit['unit_number']} · {unit['configuration']}"
            options.append(FieldOption(value=uid, label=where))
    options.append(FieldOption(value=NONE_WORK, label="None of them"))
    return PortalForm(
        purpose="visit_feedback",
        title="How was your site visit?",
        description="Your feedback helps us show you the right home.",
        lead_first_name=await _first_name(db, link),
        fields=[
            FormField(name="rating", label="Overall, how was the visit?", type="rating", min=1, max=5),
            FormField(name="liked_unit", label="Which home did you like most?", type="radio", options=options, required=False),
            FormField(
                name="intent", label="Are you likely to move forward?", type="radio",
                options=[FieldOption(value="yes", label="Yes, I'm interested"), FieldOption(value="maybe", label="Maybe — I need to think"),
                         FieldOption(value="no", label="Not for me")],
            ),
            FormField(name="comments", label="Anything else you'd like to tell us?", type="textarea", required=False),
        ],
        submit_label="Send feedback",
    )


async def _feedback_submit(db, link: dict, answers: dict) -> str:
    liked = answers.get("liked_unit")
    try:
        return await visit.record_lead_feedback(
            db, None, link["ref_id"], rating=int(answers["rating"]), liked_unit_id=None if liked in (None, "", NONE_WORK) else liked,
            intent=answers["intent"], comments=answers.get("comments"),
        )
    except visit.VisitAgentError as e:
        raise ValueError(str(e)) from e


register_purpose(Purpose(key="visit_feedback", build_form=_feedback_form, handle_submit=_feedback_submit, ttl_days=7))
