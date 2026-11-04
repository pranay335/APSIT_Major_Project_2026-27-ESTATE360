"""What is wrong with this lead, and what can a person press to fix it?

The lead page's "Fix it" panel is drawn from this. It is read-only: it looks at what the system already stores (the
journey, the Inbox, the outbox, the call record, consent, contact details) and returns a short list of problems, most
urgent first, each with the buttons that fix it.

Every fix points at an action that already exists and keeps its own guards (consent, Do-Not-Call, calling hours,
RERA, once-per-deal dedupe), or at an anchor on the page. Nothing here offers a new way to send a message or dial a
phone, and nothing offers a one-click "grant consent": consent is the lead's to give, so that fix is only a pointer
to the Consent panel.

A fix is {key, label, kind, method, route, body, confirm, confirm_text, anchor}:
  kind "action"  the page calls `method route body` (route is relative to /api/v1)
  kind "dialog"  the page opens a form it owns (key says which: "edit_contact")
  kind "anchor"  scroll to a panel on the page
  kind "link"    go to another page
  confirm        true when it sends something or places a call: the page asks first, showing `confirm_text`
"""
from datetime import datetime, timedelta, timezone

from bson import ObjectId
from motor.motor_asyncio import AsyncIOMotorDatabase

from app.services.deal.schemas import TERMINAL_DEAL_STAGES
from app.services.journey.service import get_journey

CALL_STALLED_AFTER = timedelta(minutes=45)   # a call record still "calling" this long after the call was placed
CHOICE_OVERDUE_AFTER = timedelta(days=1)     # the lead has had the shortlist this long without choosing a home
UNQUALIFIED_IDLE_AFTER = timedelta(days=2)   # an early-stage lead nobody has reached in this long
_SEVERITY = {"danger": 0, "warning": 1, "info": 2}
_SENDABLE_STAGES = ("Qualified", "QuotationSent", "SiteVisitScheduled", "SiteVisitCompleted", "QuotationApproved")


def _aware(dt: datetime | None) -> datetime | None:
    return dt if dt is None or dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _fix(key: str, label: str, kind: str, *, method: str | None = None, route: str | None = None, body: dict | None = None,
         confirm: bool = False, confirm_text: str | None = None, anchor: str | None = None) -> dict:
    return {"key": key, "label": label, "kind": kind, "method": method, "route": route, "body": body or {},
            "confirm": confirm, "confirm_text": confirm_text, "anchor": anchor}


def _problem(code: str, severity: str, title: str, detail: str, fixes: list[dict]) -> dict:
    return {"code": code, "severity": severity, "title": title, "detail": detail, "fixes": fixes}


async def get_recovery(db: AsyncIOMotorDatabase, lead_id: str, *, now: datetime | None = None) -> dict | None:
    """The problems with one lead, most urgent first. None when the lead does not exist."""
    if not ObjectId.is_valid(lead_id or ""):
        return None
    lead = await db.leads.find_one({"_id": ObjectId(lead_id)})
    if not lead:
        return None
    now = now or datetime.now(timezone.utc)
    stage = lead["customer_state"]["stage"]
    live = stage not in ("Lost", "Won")
    problems: list[dict] = []
    if not live:
        return {"lead_id": lead_id, "healthy": True, "problems": []}

    deal = await db.deals.find_one({"lead_id": lead["_id"], "stage": {"$nin": [s.value for s in TERMINAL_DEAL_STAGES]}})
    journey = await get_journey(db, lead_id) or {"steps": []}
    step = {s["key"]: s for s in journey["steps"]}
    name = lead.get("name") or "the lead"
    email = lead.get("email")
    edit_contact = _fix("edit_contact", "Fix the email / phone", "dialog")

    # ── contact details ─────────────────────────────────────────────────────────────────────────
    if not email and stage in _SENDABLE_STAGES:
        problems.append(_problem(
            "no_email", "danger", "No email address",
            f"{name} is {stage}, but there is no email to send the shortlist, quotation or visit details to.", [edit_contact],
        ))

    # ── messages that were refused or failed, and not delivered since ──────────────────────────────
    latest: dict = {}
    async for row in db.outbox.find({"lead_id": lead["_id"]}).sort("created_at", -1).limit(100):
        rel = row.get("related") or {}
        key = (row.get("channel"), rel.get("purpose") or rel.get("type") or row.get("subject"))
        latest.setdefault(key, row)  # newest first, so the first one seen is the latest for that kind of message
    seen: set = set()
    for (channel, _), row in latest.items():
        if row.get("status") not in ("blocked", "failed"):
            continue
        reason = (row.get("error") or "").strip()
        low = reason.lower()
        if "consent" in low:
            code, title = f"consent_missing_{channel}", f"No {channel} consent"
            fixes = [_fix("open_consent", "Open the Consent panel", "anchor", anchor="#consent")]
            detail = f"A {channel} message was blocked: {reason} Switch consent on only if the lead agreed to it."
        elif "rera" in low:
            code, title = "rera_missing", "A message was blocked: a project has no RERA number"
            fixes = [_fix("open_inventory", "Open Inventory", "link", route="/properties")]
            detail = reason
        else:
            code, title = f"message_failed_{channel}", f"A {channel} message did not go out"
            fixes = [edit_contact] if channel == "email" else []
            detail = reason or "The provider reported a failure."
        if code in seen:
            continue
        seen.add(code)
        problems.append(_problem(code, "warning", title, detail, fixes))

    # ── a lead that went quiet before it was ever qualified ────────────────────────────────────────
    if stage in ("New", "ContactAttempted", "Contacted"):
        last = _aware(lead["customer_state"].get("last_interaction_at")) or _aware(lead.get("created_at"))
        if last and now - last > UNQUALIFIED_IDLE_AFTER:
            days = (now - last).days
            problems.append(_problem(
                "not_qualified", "info", "Not qualified yet",
                f"No contact for {days} day{'s' if days != 1 else ''} and the lead is still {stage}.",
                [
                    _fix("call_again", "Call again", "action", method="POST", route=f"/voice/leads/{lead_id}/call", confirm=True,
                         confirm_text=f"This places a phone call to {name} now."),
                    _fix("qualify_manually", "Qualify them myself", "action", method="POST", route=f"/agent-runtime/leads/{lead_id}/qualify-manually",
                         confirm=True, confirm_text=f"This marks {name} Qualified and emails them matched homes. Use it only if you have already confirmed what they want."),
                ],
            ))

    # ── the shortlist ──────────────────────────────────────────────────────────────────────────────
    if stage == "Qualified" and deal:
        run_next = _fix(
            "run_next_action", "Run the next step now", "action", method="POST", route=f"/orchestrator/leads/{lead_id}/run",
            confirm=True, confirm_text="This runs whatever the system would do next for this lead, which may send an email or place a call.",
        )
        if not (deal.get("units_of_interest") or []):
            problems.append(_problem(
                "no_matches", "warning", "No homes matched yet",
                "Nothing in inventory fits what they asked for. Widen their preferences, or add inventory.",
                [_fix("edit_preferences", "Edit their preferences", "anchor", anchor="#preferences")],
            ))
        elif step.get("shortlist", {}).get("status") in ("waiting", "failed"):
            problems.append(_problem(
                "shortlist_not_sent", "warning", "The shortlist email has not gone out",
                step["shortlist"].get("detail") or "Homes are matched but the email was not delivered.",
                ([edit_contact] if not email else []) + [run_next],
            ))

    # ── the confirmation call ─────────────────────────────────────────────────────────────────────
    call = step.get("call", {})
    pc = await db.property_calls.find_one({"lead_id": lead["_id"]}, sort=[("created_at", -1)])
    ring = _fix(
        "ring_now", "Ring them again", "action", method="POST", route=f"/voice/leads/{lead_id}/confirmation-call", confirm=True,
        confirm_text=f"This places a phone call to {name} now, to ask which home they want.",
    )
    stalled_call = bool(
        pc and pc.get("status") == "calling" and not pc.get("outcome")
        and _aware(pc.get("last_call_at")) and now - _aware(pc["last_call_at"]) > CALL_STALLED_AFTER
    )
    if stage == "Qualified" and not (deal or {}).get("confirmed_unit_id"):
        if call.get("status") == "failed":
            problems.append(_problem("call_failed", "warning", "The confirmation call gave up", call.get("detail") or "", [ring]))
        elif stalled_call:
            problems.append(_problem(
                "call_stalled", "warning", "The call never reported back",
                "A call was placed but no result came in. The lead may not have been reached.", [ring],
            ))

    # ── the lead has not chosen a home ────────────────────────────────────────────────────────────
    if stage == "Qualified" and deal and deal.get("units_of_interest") and not deal.get("confirmed_unit_id"):
        sent_at = _aware(step.get("shortlist", {}).get("at"))
        if step.get("shortlist", {}).get("status") == "done" and sent_at and now - sent_at > CHOICE_OVERDUE_AFTER:
            top = (deal.get("units_of_interest") or [None])[0]
            fixes = []
            if top:
                fixes.append(_fix(
                    "confirm_top_home", "Confirm the top match for them", "action", method="POST", route=f"/deals/{deal['_id']}/confirm-unit",
                    body={"unit_id": str(top)}, confirm=True,
                    confirm_text=f"This saves the best-matching home as {name}'s choice and emails them to say so.",
                ))
            fixes.append(ring)
            problems.append(_problem(
                "choice_overdue", "info", "Still waiting for them to choose a home",
                f"The shortlist went out {sent_at:%d %b}; nothing has come back by email link or call.", fixes,
            ))

    # ── the quotation ─────────────────────────────────────────────────────────────────────────────
    quote = step.get("quotation", {})
    final = step.get("final", {})
    if final.get("status") == "waiting" and final.get("quotation_id"):
        problems.append(_problem(
            "final_quotation_awaiting_confirmation", "warning", "The final quotation is waiting for you",
            "The visit is done. It is drafted and ready; the lead gets nothing until a person confirms it.",
            [_fix("confirm_final_quotation", "Confirm & send the final quotation", "action", method="POST",
                  route=f"/quotations/{final['quotation_id']}/confirm", body={"actor": "Manual"}, confirm=True,
                  confirm_text=f"This sends the final quotation PDF to {name} by email and WhatsApp.")],
        ))
    if quote.get("status") == "waiting" and quote.get("quotation_id"):
        if "manager" in (quote.get("detail") or ""):
            problems.append(_problem(
                "quotation_held", "warning", "The quotation is held for a manager", quote["detail"],
                [_fix("open_inbox", "Open the Inbox", "link", route="/inbox")],
            ))
        else:
            problems.append(_problem(
                "quotation_awaiting_confirmation", "warning", "A quotation is waiting for you",
                "It is drafted and ready; the lead gets nothing until a person confirms it.",
                [_fix("confirm_quotation", "Confirm & send", "action", method="POST", route=f"/quotations/{quote['quotation_id']}/confirm",
                      body={"actor": "Manual"}, confirm=True, confirm_text=f"This sends the quotation PDF to {name} by email and WhatsApp.")],
            ))

    # ── the visit ────────────────────────────────────────────────────────────────────────────────
    visit = step.get("visit", {})
    quote_sent_at = _aware(quote.get("at"))
    if (stage == "QuotationSent" and quote.get("status") == "done" and visit.get("status") == "pending"
            and quote_sent_at and now - quote_sent_at > CHOICE_OVERDUE_AFTER):
        problems.append(_problem(
            "visit_not_offered", "info", "No visit has been offered yet",
            "The quotation went out more than a day ago and the lead has not been offered visit times.",
            [_fix("send_visit_options", "Send time options", "action", method="POST", route="/site-visits/invitations",
                  body={"lead_id": lead_id}, confirm=True, confirm_text=f"This sends {name} three visit times to choose from.")],
        ))

    # ── a person's decision is open in the Inbox ──────────────────────────────────────────────────
    open_items = [e async for e in db.escalations.find({"lead_id": lead["_id"], "status": "open", "type": {"$exists": True}}).sort("created_at", -1)]
    if open_items:
        titles = "; ".join(e.get("title", e["type"]) for e in open_items[:3])
        problems.append(_problem(
            "open_inbox", "warning", f"{len(open_items)} open Inbox item{'s' if len(open_items) != 1 else ''} for this lead", titles,
            [_fix("open_inbox", "Open the Inbox", "link", route="/inbox")],
        ))
    if deal and deal.get("stalled_since"):
        problems.append(_problem(
            "deal_stalled", "info", "This deal has gone quiet",
            f"No activity since {_aware(deal['stalled_since']):%d %b}. Decide whether to follow up, park it or close it.",
            [_fix("open_stage_actions", "Move to nurturing / lost", "anchor", anchor="#journey")],
        ))

    problems.sort(key=lambda p: _SEVERITY[p["severity"]])
    return {"lead_id": lead_id, "healthy": not problems, "problems": problems}
