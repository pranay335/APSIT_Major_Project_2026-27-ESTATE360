"""Portal purposes for quotations: the lead reviews and answers a quotation, and
(when the flat is unclear) tells us which one they want."""
from bson import ObjectId

from app.services.lead.service import get_lead
from app.services.portal.registry import Purpose, register_purpose
from app.services.portal.schemas import Detail, FieldOption, FormField, PortalForm
from app.services.quotation.pdf import rs
from app.services.quotation.schemas import QuotationStatus
from app.services.quotation_agent import service as agent

NONE = "__none__"


async def _first_name(db, link: dict) -> str:
    lead = await get_lead(db, str(link["lead_id"]))
    return ((lead or {}).get("name") or "there").split()[0]


async def _unit_label(db, unit_id) -> str:
    try:
        unit, project = await agent._unit_project(db, unit_id)
    except Exception:
        return "Unit"
    if not unit:
        return "Unit"
    return f"{(project or {}).get('name', 'Unit')} · {unit['tower'] + ' ' if unit.get('tower') else ''}{unit['unit_number']} · {unit['configuration']}"


# ---- respond to a quotation ------------------------------------------------------------

async def _response_form(db, link: dict) -> PortalForm:
    q = await db.quotations.find_one({"_id": ObjectId(link["ref_id"])})
    if not q or q["status"] not in (QuotationStatus.SENT.value, QuotationStatus.ACCEPTED.value):
        raise ValueError("This quotation is no longer open — you may have been sent an updated one.")
    deal = await db.deals.find_one({"_id": q["deal_id"]}) or {}
    other_units = [u for u in (deal.get("units_of_interest") or []) if u != str(q["unit_id"])]
    details = [Detail(label="Home", value=await _unit_label(db, q["unit_id"])), Detail(label="Base price", value=rs(q["base_price"]))]
    if q["discount_pct"]:
        details.append(Detail(label=f"Discount ({q['discount_pct']:g}%)", value="- " + rs(q["discount_applied_amount"])))
    for key, label in (("gst", "GST (estimate)"), ("registration", "Registration (estimate)"), ("parking", "Parking"), ("amenity", "Amenities")):
        if q["charges"].get(key):
            details.append(Detail(label=label, value=rs(q["charges"][key])))
    details.append(Detail(label="Total", value=rs(q["total_amount"]), emphasis=True))
    fields = [
        FormField(name="choice", label="What would you like to do?", type="radio", options=[
            FieldOption(value="approve", label="Approve this quotation"),
            FieldOption(value="change", label="I'd like something changed"),
            FieldOption(value="decline", label="Not for me"),
        ]),
        FormField(name="change_type", label="If you'd like a change — what?", type="select", required=False, options=[
            FieldOption(value="price", label="A better price"), FieldOption(value="flat", label="A different flat"),
            FieldOption(value="other", label="Something else"),
        ]),
    ]
    if other_units:
        opts = []
        for u in other_units:
            opts.append(FieldOption(value=u, label=await _unit_label(db, u)))
        fields.append(FormField(name="unit", label="Which flat instead?", type="select", required=False, options=opts))
    fields += [
        FormField(name="desired_discount", label="Discount you have in mind (%, optional)", type="number", required=False, min=0, max=30),
        FormField(name="comments", label="Anything else we should know?", type="textarea", required=False),
    ]
    return PortalForm(
        purpose="quotation_response", title="Your quotation", description="Review the details, download the PDF, then let us know.",
        lead_first_name=await _first_name(db, link), fields=fields, details=details, file_label="Download the quotation (PDF)",
        submit_label="Send my response",
    )


async def _response_submit(db, link: dict, answers: dict) -> str:
    try:
        return await agent.handle_response(db, link["ref_id"], answers)
    except agent.QuotationAgentError as e:
        raise ValueError(str(e)) from e


async def _response_file(db, link: dict) -> tuple[bytes, str, str]:
    q = await db.quotations.find_one({"_id": ObjectId(link["ref_id"])})
    pdf = (q or {}).get("pdf")
    if not pdf:
        raise ValueError("No PDF available.")
    return bytes(pdf), f"Quotation-{agent.quote_no(q)}.pdf", "application/pdf"


# Not single-use: the lead may open it, ask a question of themselves, and come back — but a
# decision (approve / decline / change) closes the quotation, so a second answer is refused.
register_purpose(Purpose(
    key="quotation_response", build_form=_response_form, handle_submit=_response_submit,
    single_use=False, ttl_days=14, build_file=_response_file,
))


# ---- confirm which flat -----------------------------------------------------------------

async def _unit_form(db, link: dict) -> PortalForm:
    req = await db.quotation_unit_requests.find_one({"_id": ObjectId(link["ref_id"])})
    if not req or req["status"] != "pending":
        raise ValueError("Thanks — this has already been answered.")
    deal = await db.deals.find_one({"_id": req["deal_id"]}) or {}
    options = [FieldOption(value=u, label=await _unit_label(db, u)) for u in deal.get("units_of_interest") or []]
    options.append(FieldOption(value=NONE, label="None of these"))
    return PortalForm(
        purpose="quotation_unit_confirm", title="Which home would you like a quotation for?",
        description="So we prepare the right one.", lead_first_name=await _first_name(db, link),
        fields=[FormField(name="unit", label="Your choice", type="radio", options=options)], submit_label="Confirm",
    )


async def _unit_submit(db, link: dict, answers: dict) -> str:
    req = await db.quotation_unit_requests.find_one({"_id": ObjectId(link["ref_id"])})
    if not req or req["status"] != "pending":
        raise ValueError("This has already been answered.")
    await db.quotation_unit_requests.update_one({"_id": req["_id"]}, {"$set": {"status": "answered"}})
    if answers["unit"] == NONE:
        lead = await get_lead(db, str(req["lead_id"]))
        from app.services.inbox.schemas import DecisionOption
        from app.services.inbox.service import raise_escalation

        await raise_escalation(
            db, type="quotation_needs_human", title=f"{(lead or {}).get('name', 'A lead')} wants a different home",
            reason="None of the shortlisted flats suited them. They need a personal follow-up.",
            options=[DecisionOption(key="handle", label="I'll handle it", style="primary"),
                     DecisionOption(key="nurture", label="Move to Nurturing"), DecisionOption(key="lost", label="Mark as Lost", style="danger")],
            dedupe_key=f"quotation_unit_none:{req['_id']}", lead_id=str(req["lead_id"]), ref_type="lead", ref_id=str(req["lead_id"]),
        )
        return "Thanks — our team will get in touch to find the right home for you."
    await db.deals.update_one({"_id": req["deal_id"]}, {"$set": {"confirmed_unit_id": answers["unit"]}})
    return "Thank you! We're preparing your quotation."


register_purpose(Purpose(key="quotation_unit_confirm", build_form=_unit_form, handle_submit=_unit_submit, ttl_days=7))
