"""Built-in portal purposes. Each later phase registers its own the same way
(visit feedback, quotation response, booking form …)."""
from bson import ObjectId

from app.services.followup.schemas import ResponseOutcome
from app.services.followup.service import FollowUpError, record_response
from app.services.lead.service import get_lead
from app.services.portal.registry import Purpose, register_purpose
from app.services.portal.schemas import FieldOption, FormField, PortalForm


async def _first_name(db, link: dict) -> str:
    lead = await get_lead(db, str(link["lead_id"]))
    return ((lead or {}).get("name") or "there").split()[0]


# ---- follow-up response ---------------------------------------------------

_FOLLOWUP_CHOICES = {
    "interested": (ResponseOutcome.INTERESTED, "Yes, I'm still interested — please get in touch"),
    "not_now": (ResponseOutcome.NOT_INTERESTED, "Not right now"),
    "stop": (ResponseOutcome.OPT_OUT, "Please stop contacting me"),
}
_FOLLOWUP_REPLY = {
    "interested": "Thank you! Our team will be in touch shortly.",
    "not_now": "No problem — thanks for letting us know. We'll check back later.",
    "stop": "Understood. We won't contact you again.",
}


async def _followup_form(db, link: dict) -> PortalForm:
    return PortalForm(
        purpose="followup_response",
        title="Still looking for a home?",
        description="Let us know where you are — it takes one tap.",
        lead_first_name=await _first_name(db, link),
        fields=[FormField(
            name="choice", label="How would you like to proceed?", type="radio",
            options=[FieldOption(value=k, label=label) for k, (_, label) in _FOLLOWUP_CHOICES.items()],
        )],
        submit_label="Send my answer",
    )


async def _followup_submit(db, link: dict, answers: dict) -> str:
    choice = answers["choice"]
    outcome = _FOLLOWUP_CHOICES[choice][0]
    try:
        await record_response(db, link["ref_id"], outcome)
    except FollowUpError as e:
        # e.g. already answered — surface as "not applicable" rather than a server error
        raise ValueError(str(e)) from e
    return _FOLLOWUP_REPLY[choice]


register_purpose(Purpose(key="followup_response", build_form=_followup_form, handle_submit=_followup_submit, ttl_days=30))


# ---- matched-property selection ------------------------------------------
# Imported here so the same portal registry is used by both API startup and
# the email link flow. The public page renders this form without custom UI.
from app.services.portal import property_selection as _property_selection  # noqa: E402,F401
