"""Voice Call Persistence Service.
Phase 6 — Durable MongoDB storage for voice call sessions, transcripts,
and lead qualification state synchronization.
"""
from datetime import datetime, timedelta, timezone
import logging
from typing import Any

from bson import ObjectId
from motor.motor_asyncio import AsyncIOMotorDatabase

from app.services.agent_runtime.schemas import CallOutcome
from app.services.lead.dedup import normalize_phone
from app.services.lead.schemas import LeadStage
from app.services.lead.service import recompute_scores
from app.services.voice.state import ConversationState, get_missing_slots

logger = logging.getLogger("app.services.voice.persistence")


class VoicePersistenceService:
    """Manages call record persistence and CRM lead state synchronization."""

    def __init__(self, db: AsyncIOMotorDatabase | None = None):
        self._db = db

    def _get_db(self) -> AsyncIOMotorDatabase:
        if self._db is not None:
            return self._db
        from app.db.mongo import get_db
        return get_db()

    async def start_call(
        self,
        call_id: str,
        stream_sid: str | None = None,
        call_sid: str | None = None,
        phone: str | None = None,
        lead_id: str | None = None,
        direction: str = "inbound",
        started_at: datetime | None = None,
    ) -> dict[str, Any]:
        """Initializes or upserts a CallRecord at the start of a voice stream."""
        try:
            db = self._get_db()
            call_start = started_at or datetime.now(timezone.utc)

            # Resolve lead by phone if not explicitly provided
            resolved_lead_id = lead_id
            if not resolved_lead_id and phone:
                try:
                    norm_phone = normalize_phone(phone)
                    lead_doc = await db.leads.find_one({"phone": norm_phone})
                    if lead_doc:
                        resolved_lead_id = str(lead_doc["_id"])
                except Exception as e:
                    logger.warning(f"[VoicePersistence] Lead resolution error for {phone}: {e}")

            lead_oid = ObjectId(resolved_lead_id) if resolved_lead_id and ObjectId.is_valid(resolved_lead_id) else None

            # Check if record already exists (idempotent init)
            query = {"$or": [{"call_id": call_id}]}
            if stream_sid:
                query["$or"].append({"stream_sid": stream_sid})

            existing = await db.call_records.find_one(query)
            if existing:
                return existing

            doc: dict[str, Any] = {
                "call_id": call_id,
                "stream_sid": stream_sid or call_id,
                "call_sid": call_sid,
                "phone": phone,
                "lead_id": lead_oid,
                "direction": direction,
                "started_at": call_start,
                "ended_at": None,
                "duration_seconds": None,
                "transcript": [],
                "qualification_state": None,
                "metrics": None,
                "outcome": None,
                "completed": False,
                "mocked": False,
                "disclosure_confirmed": False,
                "governance_decision": "allowed",
                "created_at": call_start,
            }

            result = await db.call_records.insert_one(doc)
            doc["_id"] = result.inserted_id
            return doc

        except Exception as e:
            logger.error(f"[VoicePersistence] start_call error for {call_id}: {e}")
            return {}

    async def append_turn(
        self,
        call_id: str,
        role: str,
        text: str,
        timestamp: datetime | None = None,
    ) -> bool:
        """Appends a single conversational turn to the call transcript.

        Never called per streaming token — only invoked on completed turns.
        """
        if not text or not text.strip():
            return False

        try:
            db = self._get_db()
            turn_entry = {
                "role": role,
                "text": text.strip(),
                "timestamp": (timestamp or datetime.now(timezone.utc)).isoformat(),
            }

            result = await db.call_records.update_one(
                {"$or": [{"call_id": call_id}, {"stream_sid": call_id}]},
                {"$push": {"transcript": turn_entry}},
            )
            return result.modified_count > 0

        except Exception as e:
            logger.error(f"[VoicePersistence] append_turn error for {call_id}: {e}")
            return False

    async def update_call_state(
        self,
        call_id: str,
        state: ConversationState,
    ) -> bool:
        """Synchronizes intermediate conversation state without completing the call."""
        try:
            db = self._get_db()
            state_dict = {
                "configuration": state.configuration,
                "location": state.location,
                "budget_min": state.budget_min,
                "budget_max": state.budget_max,
                "timeline": state.timeline,
                "stage": getattr(state.stage, "value", str(state.stage)),
                "goal": state.goal,
                "disclosure_confirmed": state.disclosure_confirmed,
                "uncertainty_detected": state.uncertainty_detected,
                "conversation_summary": state.conversation_summary,
                "selected_property_id": state.selected_property_id,
                "site_visit_status": state.site_visit_status,
                "site_visit_date": state.site_visit_date,
                "site_visit_time": state.site_visit_time,
            }

            result = await db.call_records.update_one(
                {"$or": [{"call_id": call_id}, {"stream_sid": call_id}]},
                {
                    "$set": {
                        "qualification_state": state_dict,
                        "disclosure_confirmed": state.disclosure_confirmed,
                    }
                },
            )
            return result.modified_count > 0

        except Exception as e:
            logger.error(f"[VoicePersistence] update_call_state error for {call_id}: {e}")
            return False

    async def complete_call(
        self,
        call_id: str,
        state: ConversationState,
        transcript: list[dict[str, Any]] | None = None,
        outcome: CallOutcome = CallOutcome.COMPLETED,
        ended_at: datetime | None = None,
        metrics: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Finalizes the call record and updates the associated Lead and Deal."""
        try:
            db = self._get_db()
            end_time = ended_at or datetime.now(timezone.utc)

            # Find existing call record
            query = {"$or": [{"call_id": call_id}, {"stream_sid": call_id}]}
            existing = await db.call_records.find_one(query)

            # Idempotency guard: if already finalized, return without duplicate persistence
            if existing and existing.get("completed", False):
                logger.info(f"[VoicePersistence] Call {call_id} is already completed. Skipping.")
                return existing

            start_time = existing.get("started_at") if existing else None
            duration_secs = 0.0
            if start_time:
                if start_time.tzinfo is None:
                    start_time = start_time.replace(tzinfo=timezone.utc)
                if end_time.tzinfo is None:
                    end_time = end_time.replace(tzinfo=timezone.utc)
                duration_secs = (end_time - start_time).total_seconds()

            # Structured qualification snapshot
            qual_state = {
                "configuration": state.configuration,
                "location": state.location,
                "budget_min": state.budget_min,
                "budget_max": state.budget_max,
                "timeline": state.timeline,
                "stage": getattr(state.stage, "value", str(state.stage)),
                "goal": state.goal,
                "disclosure_confirmed": state.disclosure_confirmed,
                "uncertainty_detected": state.uncertainty_detected,
                "turn_count": state.turn_count,
                "conversation_summary": state.conversation_summary,
                "selected_property_id": state.selected_property_id,
                "site_visit_status": state.site_visit_status,
                "site_visit_date": state.site_visit_date,
                "site_visit_time": state.site_visit_time,
                "question_ledger": {
                    slot: {
                        "asked": state.question_ledger.get_status(slot).asked,
                        "answered": state.question_ledger.get_status(slot).answered,
                        "attempts": state.question_ledger.get_status(slot).attempts,
                    }
                    for slot in ["configuration", "budget", "location", "timeline"]
                },
            }

            outcome_val = getattr(outcome, "value", str(outcome))

            update_doc: dict[str, Any] = {
                "ended_at": end_time,
                "duration_seconds": max(0.0, duration_secs),
                "outcome": outcome_val,
                "qualification_state": qual_state,
                "conversation_summary": state.conversation_summary,
                "disclosure_confirmed": state.disclosure_confirmed,
                "metrics": metrics or {},
                "completed": True,
                "updated_at": end_time,
            }

            if transcript is not None:
                update_doc["transcript"] = transcript

            result = await db.call_records.update_one(query, {"$set": update_doc})

            # Lead state synchronization
            resolved_lead_id = state.lead_id or (str(existing["lead_id"]) if existing and existing.get("lead_id") else None)
            if resolved_lead_id and ObjectId.is_valid(resolved_lead_id):
                lead_oid = ObjectId(resolved_lead_id)
                lead_updates: dict[str, Any] = {
                    "customer_state.last_interaction_at": end_time,
                    "updated_at": end_time,
                }

                if state.conversation_summary:
                    lead_updates["customer_state.memory_summary"] = state.conversation_summary
                if state.configuration:
                    lead_updates["customer_state.configuration_preference"] = state.configuration
                if state.location:
                    lead_updates["customer_state.location_preference"] = state.location
                if state.budget_min is not None:
                    lead_updates["customer_state.budget_min"] = state.budget_min
                if state.budget_max is not None:
                    lead_updates["customer_state.budget_max"] = state.budget_max

                # Stage progression
                missing = get_missing_slots(state)
                curr_stage = LeadStage.NEW.value
                
                lead_doc = await db.leads.find_one({"_id": lead_oid})
                if lead_doc:
                    curr_stage = lead_doc.get("customer_state", {}).get("stage", LeadStage.NEW.value)

                # From Qualified -> Site Visit Scheduled
                # Disinterest / Opt-out handling
                if getattr(state, "opt_out", False):
                    lead_updates["customer_state.stage"] = LeadStage.LOST.value
                    lead_updates["customer_state.disqualification_reason"] = "Customer opted out of calls"
                    lead_updates["consent.call.granted"] = False
                    lead_updates["consent.whatsapp.granted"] = False
                elif getattr(state, "not_interested", False):
                    lead_updates["customer_state.stage"] = LeadStage.LOST.value
                    lead_updates["customer_state.disqualification_reason"] = "Customer expressed no interest in real estate"
                elif (curr_stage == LeadStage.QUALIFIED.value or state.goal == "site_visit") and (state.site_visit_date or state.site_visit_status == "booked"):
                    lead_updates["customer_state.stage"] = LeadStage.SITE_VISIT_SCHEDULED.value
                    
                    # Store visit object in site_visits collection
                    try:
                        target_dt = datetime.now(timezone.utc) + timedelta(days=2) # Scheduled weekend slot
                        visit_doc = {
                            "lead_id": lead_oid,
                            "deal_id": existing.get("deal_id") if existing else None,
                            "property_id": state.selected_property_id or "Estate360 Sea Breeze",
                            "scheduled_at": target_dt,
                            "day_time_label": f"{state.site_visit_date or 'Saturday'} {state.site_visit_time or '11:00 AM'}",
                            "status": "scheduled",
                            "created_by": "NEXUS_SiteVisitAgent",
                            "created_at": end_time,
                            "updated_at": end_time,
                        }
                        await db.site_visits.insert_one(visit_doc)
                        logger.info(f"[VoicePersistence] Site visit scheduled for lead {resolved_lead_id}: {visit_doc['property_id']} on {visit_doc['day_time_label']}")
                    except Exception as e:
                        logger.error(f"[VoicePersistence] Error recording site visit: {e}")

                # From New/Contacted -> Qualified
                # Budget is optional — qualify if config + location + timeline all known
                elif outcome_val == CallOutcome.COMPLETED.value:
                    core_missing = [s for s in missing if s != "budget"]
                    if not core_missing and curr_stage in (LeadStage.NEW.value, LeadStage.CONTACT_ATTEMPTED.value, LeadStage.CONTACTED.value):
                        lead_updates["customer_state.stage"] = LeadStage.QUALIFIED.value
                else:
                    if curr_stage in (LeadStage.NEW.value, LeadStage.CONTACT_ATTEMPTED.value):
                        lead_updates["customer_state.stage"] = LeadStage.CONTACTED.value

                await db.leads.update_one({"_id": lead_oid}, {"$set": lead_updates})

                # Recompute scores per FR-LEAD-007
                try:
                    await recompute_scores(db, resolved_lead_id)
                except Exception as e:
                    logger.warning(f"[VoicePersistence] Error recomputing scores for {resolved_lead_id}: {e}")

                # If qualified, ensure Deal exists and schedule 5-min site visit callback
                if lead_updates.get("customer_state.stage") == LeadStage.QUALIFIED.value:
                    try:
                        from app.services.agent_runtime.matching import find_matching_units
                        from app.services.agent_runtime.qualified_email import send_qualified_email
                        from app.services.deal.service import get_or_create_deal
                        from app.services.lead.service import get_lead

                        matches = await find_matching_units(db, await get_lead(db, resolved_lead_id))
                        await get_or_create_deal(db, resolved_lead_id, unit_ids=[m.unit_id for m in matches])
                        email_res = await send_qualified_email(db, resolved_lead_id, matches=matches)
                        logger.info(f"[VoicePersistence] Sent matched properties email to lead {resolved_lead_id}: {email_res}")

                        # Schedule automated Site Visit outbound call after 5 minutes (300 seconds)
                        async def _schedule_site_visit_call(target_lead_id: str, delay_s: int = 300):
                            logger.info(f"[SiteVisitScheduler] Scheduled site visit callback for lead {target_lead_id} in {delay_s}s")
                            await asyncio.sleep(delay_s)
                            try:
                                from app.services.voice.outbound import place_ai_call
                                ld = await db.leads.find_one({"_id": ObjectId(target_lead_id)})
                                if ld and ld.get("customer_state", {}).get("stage") == LeadStage.QUALIFIED.value:
                                    logger.info(f"[SiteVisitScheduler] Placing automated site visit callback to lead {target_lead_id}...")
                                    await place_ai_call(db, target_lead_id, actor="SiteVisitScheduler", purpose="property_call")
                                else:
                                    logger.info(f"[SiteVisitScheduler] Lead {target_lead_id} no longer in QUALIFIED stage. Skipping callback.")
                            except Exception as ex:
                                logger.error(f"[SiteVisitScheduler] Error triggering site visit call: {ex}")

                        import asyncio
                        asyncio.create_task(_schedule_site_visit_call(resolved_lead_id, delay_s=300))
                    except Exception as e:
                        logger.warning(f"[VoicePersistence] Error creating deal, emailing, or scheduling callback for {resolved_lead_id}: {e}")

            updated_record = await db.call_records.find_one(query)
            return updated_record or {}

        except Exception as e:
            logger.error(f"[VoicePersistence] complete_call error for {call_id}: {e}")
            return {}

    async def get_call_record(self, call_id: str) -> dict[str, Any] | None:
        """Retrieves a call record by call_id or stream_sid."""
        try:
            db = self._get_db()
            return await db.call_records.find_one({"$or": [{"call_id": call_id}, {"stream_sid": call_id}]})
        except Exception as e:
            logger.error(f"[VoicePersistence] get_call_record error for {call_id}: {e}")
            return None


_persistence_singleton: VoicePersistenceService | None = None


def get_voice_persistence(db: AsyncIOMotorDatabase | None = None) -> VoicePersistenceService:
    """Returns a VoicePersistenceService instance."""
    global _persistence_singleton
    if db is not None:
        return VoicePersistenceService(db=db)
    if _persistence_singleton is None:
        _persistence_singleton = VoicePersistenceService()
    return _persistence_singleton
