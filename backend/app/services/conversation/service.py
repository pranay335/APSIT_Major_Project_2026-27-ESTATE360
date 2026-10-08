"""Conversation Brain — the LLM-driven Qualification dialogue.

Division of labour (the point of this module):
  * The LLM only does language work: say the next sentence, and report what the
    lead said (preferences, interest, whether they asked to stop).
  * Code makes every decision that changes state: the governance gate before
    the call, the AI/recording disclosure, the "stop calling" override, which
    lifecycle stage the lead moves to, consent revocation, Deal creation.
  * Everything the model returns is validated against a schema first; if the
    model is down or returns junk, the turn fails cleanly without changing the
    lead — the one exception is an explicit "stop calling", which is honoured
    without the model at all.
"""
import re
from datetime import datetime, timezone

from bson import ObjectId
from motor.motor_asyncio import AsyncIOMotorDatabase
from pydantic import ValidationError

from app.services.agent_runtime.matching import find_matching_units
from app.services.agent_runtime.service import LeadNotQualifiableError, decide_next_best_action
from app.services.agent_runtime.schemas import NBAAction
from app.services.conversation.prompts import opening_message, system_prompt
from app.services.conversation.schemas import (
    ConversationOut,
    ConversationOutcome,
    ConversationStatus,
    ExtractedPreferences,
    Interest,
    Turn,
    TurnAnalysis,
    TurnOut,
)
from app.services.deal.service import get_or_create_deal
from app.services.governance.schemas import ActionType, Decision, GovernanceCheckRequest
from app.services.governance.service import evaluate
from app.services.lead.lifecycle import can_transition, set_lead_stage
from app.services.lead.schemas import ConsentChannelName, ConsentUpdate, LeadStage, PreferencesUpdate
from app.services.lead.service import LeadNotFoundError, get_lead, recompute_scores, update_consent, update_preferences
from app.services.llm.client import LLMClient, LLMError

AGENT_ACTOR = "ConversationBrain"
MAX_LEAD_TURNS = 12  # a qualification call that hasn't concluded by now ends itself

_STOP_PHRASES = re.compile(
    r"\b(stop (calling|contacting|messaging|texting)|do ?n[o']?t (call|contact|message)|"
    r"don'?t (call|contact|message)|never (call|contact)|remove (my )?(number|name)|"
    r"take me off|unsubscribe)\b",
    re.IGNORECASE,
)
# "don't call me now, try tomorrow" is a call-back request, not a refusal —
# leave those to the model rather than revoking consent on a guess.
_CALLBACK_WORDS = re.compile(r"\b(later|tomorrow|evening|morning|afternoon|after|next|busy|now)\b", re.IGNORECASE)

STOP_REPLY = "I'm sorry to have bothered you. I've noted that you don't want to be contacted, and we won't call again. Take care."
FALLBACK_LLM_ERROR = "The conversation model is unavailable right now."


class ConversationNotFoundError(ValueError):
    pass


class ConversationClosedError(ValueError):
    pass


class ConversationActiveError(ValueError):
    """The lead already has a live conversation."""


class GovernanceBlockedError(ValueError):
    def __init__(self, decision: str, reasons: str):
        super().__init__(f"Governance {decision.lower()} the call: {reasons}")
        self.decision = decision


class LLMUnavailableError(RuntimeError):
    pass


def _is_stop_request(text: str) -> bool:
    return bool(_STOP_PHRASES.search(text)) and not _CALLBACK_WORDS.search(text)


def _first_name(name: str) -> str:
    return (name or "there").strip().split()[0] or "there"


async def _campaign_name(db: AsyncIOMotorDatabase, campaign_id: str | None) -> str | None:
    if not campaign_id:
        return None
    try:
        doc = await db.campaigns.find_one({"_id": ObjectId(campaign_id)}, {"name": 1})
    except Exception:
        return None
    return doc.get("name") if doc else None


def _known_preferences(lead_doc: dict, extracted: dict) -> dict:
    state = lead_doc.get("customer_state", {})
    known = {
        "budget_min": state.get("budget_min"),
        "budget_max": state.get("budget_max"),
        "configuration": state.get("configuration_preference"),
        "location": state.get("location_preference"),
    }
    # Whatever was already said earlier in this same conversation counts too.
    known.update({
        "budget_min": extracted.get("budget_min") or known["budget_min"],
        "budget_max": extracted.get("budget_max") or known["budget_max"],
        "configuration": extracted.get("configuration_preference") or known["configuration"],
        "location": extracted.get("location_preference") or known["location"],
        "timeline": extracted.get("timeline"),
    })
    return known


def _to_out(doc: dict) -> ConversationOut:
    return ConversationOut(
        id=str(doc["_id"]),
        lead_id=str(doc["lead_id"]),
        channel=doc["channel"],
        status=ConversationStatus(doc["status"]),
        turns=[Turn(**t) for t in doc["turns"]],
        extracted=ExtractedPreferences(**doc.get("extracted", {})),
        interest=Interest(doc.get("interest", Interest.UNKNOWN.value)),
        summary=doc.get("summary", ""),
        outcome=ConversationOutcome(doc["outcome"]) if doc.get("outcome") else None,
        stage_before=doc.get("stage_before"),
        stage_after=doc.get("stage_after"),
        governance_decision=doc["governance_decision"],
        started_at=doc["started_at"],
        ended_at=doc.get("ended_at"),
    )


async def _get_conversation_doc(db: AsyncIOMotorDatabase, conversation_id: str) -> dict:
    try:
        doc = await db.conversations.find_one({"_id": ObjectId(conversation_id)})
    except Exception:
        doc = None
    if not doc:
        raise ConversationNotFoundError(f"Conversation {conversation_id!r} does not exist")
    return doc


async def start_conversation(db: AsyncIOMotorDatabase, lead_id: str, channel: str = "chat") -> ConversationOut:
    lead_doc = await get_lead(db, lead_id)
    if not lead_doc:
        raise LeadNotFoundError(f"Lead {lead_id!r} does not exist")

    if decide_next_best_action(lead_doc) != NBAAction.QUALIFY:
        raise LeadNotQualifiableError(
            f"Lead is in stage {lead_doc['customer_state']['stage']!r}; not eligible for the Qualification conversation"
        )
    if await db.conversations.find_one({"lead_id": ObjectId(lead_id), "status": ConversationStatus.ACTIVE.value}):
        raise ConversationActiveError("This lead already has an active conversation")

    started_at = datetime.now(timezone.utc)

    # Mandatory governance checkpoint — DNC, calling hours, consent — before a
    # single word is generated. Same engine, same rules as every other agent.
    decision = await evaluate(
        db,
        GovernanceCheckRequest(
            action_type=ActionType.OUTBOUND_CALL,
            proposed_by="QualificationAgent",
            lead_id=lead_id,
            phone=lead_doc.get("phone"),
            channel="call",
            scheduled_at=started_at,
        ),
        consent=lead_doc.get("consent", {}),
    )
    if decision.decision != Decision.ALLOWED:
        failed = [f"{r.rule}: {r.reason}" for r in decision.rules_checked if not r.result]
        raise GovernanceBlockedError(decision.decision.value, "; ".join(failed) or "see audit log")

    campaign = await _campaign_name(db, lead_doc.get("latest_campaign_id") or lead_doc.get("campaign_id"))
    doc = {
        "lead_id": ObjectId(lead_id),
        "channel": channel,
        "status": ConversationStatus.ACTIVE.value,
        "turns": [{"role": "agent", "text": opening_message(_first_name(lead_doc["name"]), campaign), "at": started_at}],
        "extracted": {},
        "interest": Interest.UNKNOWN.value,
        "summary": "",
        "outcome": None,
        "stage_before": lead_doc["customer_state"]["stage"],
        "stage_after": None,
        "governance_decision": decision.decision.value,
        "started_at": started_at,
        "ended_at": None,
    }
    result = await db.conversations.insert_one(doc)
    doc["_id"] = result.inserted_id
    return _to_out(doc)


async def _analyse_turn(llm: LLMClient, messages: list[dict]) -> TurnAnalysis:
    """One model call, validated; one retry if the JSON doesn't fit the schema."""
    last_error: Exception | None = None
    for _ in range(2):
        try:
            return TurnAnalysis.model_validate(await llm.complete_json(messages))
        except (ValidationError, LLMError) as e:
            last_error = e
    raise LLMUnavailableError(f"{FALLBACK_LLM_ERROR} ({type(last_error).__name__})")


def _merge_extracted(stored: dict, new: ExtractedPreferences) -> dict:
    merged = dict(stored)
    for key, value in new.model_dump(mode="json").items():
        if value is not None:
            merged[key] = value
    lo, hi = merged.get("budget_min"), merged.get("budget_max")
    if lo is not None and hi is not None and lo > hi:
        merged["budget_min"], merged["budget_max"] = hi, lo
    return merged


from langsmith import traceable

@traceable(name="Sandbox Agent Turn", run_type="chain")
async def take_turn(db: AsyncIOMotorDatabase, llm: LLMClient | None, conversation_id: str, text: str) -> TurnOut:
    doc = await _get_conversation_doc(db, conversation_id)
    if doc["status"] != ConversationStatus.ACTIVE.value:
        raise ConversationClosedError("This conversation has already ended")

    lead_doc = await get_lead(db, str(doc["lead_id"]))
    if not lead_doc:
        raise LeadNotFoundError("Lead no longer exists")

    now = datetime.now(timezone.utc)
    text = text.strip()
    lead_turn = {"role": "lead", "text": text, "at": now}

    # Deterministic opt-out: honoured even if the model is down or misreads it.
    if _is_stop_request(text):
        doc["turns"] += [lead_turn, {"role": "agent", "text": STOP_REPLY, "at": now}]
        doc["summary"] = doc.get("summary") or "Lead asked not to be contacted."
        return await _finalise(db, doc, lead_doc, wants_stop=True)

    if llm is None:
        raise LLMUnavailableError("No LLM provider is configured (set ESTATE360_GROQ_API_KEY or ESTATE360_OPENROUTER_API_KEY)")

    campaign = await _campaign_name(db, lead_doc.get("latest_campaign_id") or lead_doc.get("campaign_id"))
    messages = [
        {
            "role": "system",
            "content": system_prompt(
                lead_name=lead_doc["name"],
                stage=lead_doc.get("customer_state", {}).get("stage", LeadStage.NEW.value),
                campaign_name=campaign,
                raw_inquiry=None,
                known=_known_preferences(lead_doc, doc.get("extracted", {})),
            ),
        }
    ]
    for t in doc["turns"]:
        messages.append({"role": "assistant" if t["role"] == "agent" else "user", "content": t["text"]})
    messages.append({"role": "user", "content": text})

    analysis = await _analyse_turn(llm, messages)

    doc["turns"] += [lead_turn, {"role": "agent", "text": analysis.reply.strip(), "at": datetime.now(timezone.utc)}]
    doc["extracted"] = _merge_extracted(doc.get("extracted", {}), analysis.extracted)
    doc["interest"] = analysis.interest.value
    if analysis.summary:
        doc["summary"] = analysis.summary

    lead_turns = sum(1 for t in doc["turns"] if t["role"] == "lead")
    done = analysis.conversation_complete or analysis.wants_stop or lead_turns >= MAX_LEAD_TURNS
    if done:
        return await _finalise(db, doc, lead_doc, wants_stop=analysis.wants_stop)

    await db.conversations.update_one(
        {"_id": doc["_id"]},
        {"$set": {"turns": doc["turns"], "extracted": doc["extracted"], "interest": doc["interest"], "summary": doc.get("summary", "")}},
    )
    return TurnOut(reply=analysis.reply.strip(), ended=False, conversation=_to_out(doc))


async def end_conversation(db: AsyncIOMotorDatabase, conversation_id: str) -> ConversationOut:
    """Hang up. Finalises with whatever was captured; no model call needed."""
    doc = await _get_conversation_doc(db, conversation_id)
    if doc["status"] == ConversationStatus.COMPLETED.value:
        return _to_out(doc)
    lead_doc = await get_lead(db, str(doc["lead_id"]))
    if not lead_doc:
        raise LeadNotFoundError("Lead no longer exists")
    return (await _finalise(db, doc, lead_doc, wants_stop=False)).conversation


def _decide_outcome(doc: dict, wants_stop: bool) -> ConversationOutcome:
    lead_turns = sum(1 for t in doc["turns"] if t["role"] == "lead")
    extracted = doc.get("extracted", {})
    has_preference = any(
        extracted.get(k) not in (None, "") for k in ("budget_min", "budget_max", "configuration_preference", "location_preference")
    )
    interest = Interest(doc.get("interest", Interest.UNKNOWN.value))
    if wants_stop:
        return ConversationOutcome.DO_NOT_CONTACT
    if lead_turns == 0:
        return ConversationOutcome.NO_RESPONSE
    if interest == Interest.NOT_INTERESTED:
        return ConversationOutcome.NOT_INTERESTED
    if interest == Interest.INTERESTED and has_preference:
        return ConversationOutcome.QUALIFIED
    # Models often leave `interest` as "unknown" even when the lead has just
    # given a configuration plus a budget or location — that is itself clear
    # interest. An explicit "not interested" or "call back" still wins.
    has_core = bool(extracted.get("configuration_preference")) and any(
        extracted.get(k) not in (None, "") for k in ("budget_min", "budget_max", "location_preference")
    )
    if interest == Interest.UNKNOWN and has_core:
        return ConversationOutcome.QUALIFIED
    return ConversationOutcome.ENGAGED


# Stage moves per outcome, tried in order; each is applied only if the
# lifecycle allows it from wherever the lead currently is.
_OUTCOME_STAGE_PATH = {
    ConversationOutcome.DO_NOT_CONTACT: [LeadStage.LOST],
    ConversationOutcome.NOT_INTERESTED: [LeadStage.NURTURING],
    ConversationOutcome.NO_RESPONSE: [LeadStage.CONTACT_ATTEMPTED],
    ConversationOutcome.ENGAGED: [LeadStage.CONTACTED],
    ConversationOutcome.QUALIFIED: [LeadStage.CONTACTED, LeadStage.QUALIFIED],
}
_QUALIFIABLE_START = {LeadStage.NEW, LeadStage.CONTACT_ATTEMPTED, LeadStage.CONTACTED, LeadStage.NURTURING}


async def _finalise(db: AsyncIOMotorDatabase, doc: dict, lead_doc: dict, *, wants_stop: bool) -> TurnOut:
    now = datetime.now(timezone.utc)
    lead_id = str(doc["lead_id"])
    outcome = _decide_outcome(doc, wants_stop)
    extracted = ExtractedPreferences(**doc.get("extracted", {}))

    # 1. Preferences → the lead (feeds property matching and scoring).
    prefs = {
        k: v for k, v in extracted.model_dump().items()
        if k in ("budget_min", "budget_max", "configuration_preference", "location_preference") and v is not None
    }
    if prefs and outcome != ConversationOutcome.NO_RESPONSE:
        await update_preferences(db, lead_id, PreferencesUpdate(**prefs))

    # 2. An opt-out revokes call consent for real, not just in the transcript.
    if outcome == ConversationOutcome.DO_NOT_CONTACT:
        await update_consent(db, lead_id, ConsentUpdate(channel=ConsentChannelName.CALL, granted=False, method="revoked_in_conversation"))

    # 3. Lifecycle — only for leads still at a pre-qualified stage.
    current = LeadStage(lead_doc["customer_state"]["stage"])
    
    if current == LeadStage.QUALIFIED and extracted.site_visit_date and extracted.site_visit_time:
        if can_transition(current, LeadStage.SITE_VISIT_SCHEDULED):
            await set_lead_stage(
                db, lead_id, LeadStage.SITE_VISIT_SCHEDULED, reason="Site visit scheduled by sandbox agent", actor=AGENT_ACTOR, now=now
            )
            try:
                from app.services.site_visit.schemas import SiteVisitCreate
                from app.services.site_visit.service import create_site_visit
                from datetime import timedelta
                
                await create_site_visit(
                    db,
                    SiteVisitCreate(
                        lead_id=lead_id,
                        deal_id=None,
                        property_id="sandbox-demo",
                        scheduled_at=now + timedelta(days=1),
                        created_by=AGENT_ACTOR,
                    )
                )
            except Exception:
                pass
            
    elif current in _QUALIFIABLE_START:
        for target in _OUTCOME_STAGE_PATH.get(outcome, []):
            if current != target and can_transition(current, target):
                await set_lead_stage(
                    db, lead_id, target, reason=f"Conversation outcome: {outcome.value}", actor=AGENT_ACTOR, now=now
                )
                current = target

    fresh = await get_lead(db, lead_id)
    stage_after = fresh["customer_state"]["stage"]

    # 4. A newly Qualified lead gets its Deal, seeded with whatever inventory fits.
    if outcome == ConversationOutcome.QUALIFIED and stage_after == LeadStage.QUALIFIED.value:
        matches = await find_matching_units(db, fresh)
        await get_or_create_deal(db, lead_id, unit_ids=[m.unit_id for m in matches])
        
        # Send property match email automatically
        if matches and fresh.get("email"):
            try:
                from app.services.channels.service import send_message
                from app.services.channels.schemas import MessageChannel
                import logging
                log = logging.getLogger(__name__)

                body = f"Hello {fresh.get('name', '')},\n\nBased on your preferences, we found some excellent properties for you:\n\n"
                for m in matches:
                    body += f"• {m.project_name} ({m.project_location})\n"
                    body += f"  Configuration: {m.configuration}\n"
                    body += f"  Base Price: ₹{m.base_price:,.0f}\n"
                    body += f"  Why it fits: {', '.join(m.match_reasons)}\n\n"
                body += "We will reach out to schedule a site visit soon!\n\nBest Regards,\nVastu Realty"

                await send_message(
                    db,
                    lead_id,
                    MessageChannel.EMAIL,
                    subject="Your Matched Properties - Vastu Realty",
                    body=body,
                )
                log.info(f"Sent property match email from sandbox to lead {lead_id}")
            except Exception as e:
                log = logging.getLogger(__name__)
                log.error(f"Failed to send property match email from sandbox for lead {lead_id}: {e}")

    # 5. Remember what we learned on the lead itself.
    state_updates = {"customer_state.last_interaction_at": now, "updated_at": now}
    if doc.get("interest") and doc["interest"] != Interest.UNKNOWN.value:
        state_updates["customer_state.intent"] = doc["interest"]
    if doc.get("summary"):
        state_updates["customer_state.memory_summary"] = doc["summary"]
    await db.leads.update_one({"_id": ObjectId(lead_id)}, {"$set": state_updates})
    await recompute_scores(db, lead_id)

    doc.update({"status": ConversationStatus.COMPLETED.value, "outcome": outcome.value, "stage_after": stage_after, "ended_at": now})
    await db.conversations.update_one(
        {"_id": doc["_id"]},
        {"$set": {k: doc[k] for k in ("turns", "extracted", "interest", "summary", "status", "outcome", "stage_after", "ended_at")}},
    )
    last_agent = next((t["text"] for t in reversed(doc["turns"]) if t["role"] == "agent"), "")
    return TurnOut(reply=last_agent, ended=True, conversation=_to_out(doc))


async def get_conversation(db: AsyncIOMotorDatabase, conversation_id: str) -> ConversationOut:
    return _to_out(await _get_conversation_doc(db, conversation_id))


async def list_conversations(db: AsyncIOMotorDatabase, lead_id: str) -> list[ConversationOut]:
    cursor = db.conversations.find({"lead_id": ObjectId(lead_id)}).sort("started_at", -1)
    return [_to_out(d) async for d in cursor]
