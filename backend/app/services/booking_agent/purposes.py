"""Portal purposes for bookings: the booking form and a payment report."""
from bson import ObjectId

from app.services.booking_agent import service as agent
from app.services.booking_agent.plans import PLAN_LABELS
from app.services.lead.service import get_lead
from app.services.portal.registry import Purpose, register_purpose
from app.services.portal.schemas import Detail, FieldOption, FormField, PortalForm
from app.services.quotation.pdf import rs
from app.core.config import settings


async def _first_name(db, link: dict) -> str:
    lead = await get_lead(db, str(link["lead_id"]))
    return ((lead or {}).get("name") or "there").split()[0]


# ---- booking form -----------------------------------------------------------------

async def _booking_form(db, link: dict) -> PortalForm:
    req = await db.booking_requests.find_one({"_id": ObjectId(link["ref_id"])})
    if not req or req["status"] != "pending":
        raise ValueError("This booking form has already been completed.")
    quote = await db.quotations.find_one({"_id": req["quotation_id"]}) or {}
    unit = await db.property_units.find_one({"_id": quote.get("unit_id")}) if quote else None
    project = await db.property_projects.find_one({"_id": unit["project_id"]}) if unit else None
    total = quote.get("total_amount", 0)
    booking_amount = round(total * settings.estate360_booking_amount_pct / 100, 2)
    return PortalForm(
        purpose="booking_form", title="Book your home",
        description="Choose how you'd like to pay and tell us the reference of your booking-amount payment.",
        lead_first_name=await _first_name(db, link),
        details=[
            Detail(label="Home", value=f"{(project or {}).get('name', 'Unit')} · {unit['unit_number'] if unit else ''} · {unit['configuration'] if unit else ''}"),
            Detail(label="Total (as quoted)", value=rs(total)),
            Detail(label=f"Booking amount ({settings.estate360_booking_amount_pct:g}%)", value=rs(booking_amount), emphasis=True),
        ],
        fields=[
            FormField(name="plan", label="Payment plan for the balance", type="radio",
                      options=[FieldOption(value=k, label=v) for k, v in PLAN_LABELS.items()]),
            FormField(name="payment_ref", label="Reference of your booking-amount payment", type="text", placeholder="Transaction / receipt reference"),
            FormField(name="acknowledge", label="I confirm the details above and want to book this home.", type="checkbox"),
        ],
        submit_label="Submit booking",
    )


async def _booking_submit(db, link: dict, answers: dict) -> str:
    try:
        return await agent.submit_form(db, link["ref_id"], answers)
    except agent.BookingAgentError as e:
        raise ValueError(str(e)) from e


register_purpose(Purpose(key="booking_form", build_form=_booking_form, handle_submit=_booking_submit, single_use=True, ttl_days=7))


# ---- report a payment ----------------------------------------------------------------

async def _payment_form(db, link: dict) -> PortalForm:
    inst = await db.payment_installments.find_one({"_id": ObjectId(link["ref_id"])})
    if not inst or inst["status"] == "Paid":
        raise ValueError("This payment has already been recorded. Thank you!")
    return PortalForm(
        purpose="payment_report", title="Report your payment", description="Tell us about the payment you made so we can confirm it.",
        lead_first_name=await _first_name(db, link),
        details=[Detail(label=inst.get("trigger_event") or "Instalment", value=f"{rs(inst['amount_due'])} · due {inst['due_date']}", emphasis=True)],
        fields=[
            FormField(name="amount", label="Amount you paid (Rs.)", type="number", min=1),
            FormField(name="reference", label="Transaction / receipt reference", type="text"),
        ],
        submit_label="Send",
    )


async def _payment_submit(db, link: dict, answers: dict) -> str:
    try:
        return await agent.report_payment(db, link["ref_id"], float(answers["amount"]), answers["reference"])
    except agent.BookingAgentError as e:
        raise ValueError(str(e)) from e


register_purpose(Purpose(key="payment_report", build_form=_payment_form, handle_submit=_payment_submit, single_use=True, ttl_days=30))
