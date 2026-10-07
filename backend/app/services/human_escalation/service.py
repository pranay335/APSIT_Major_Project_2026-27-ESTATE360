"""Human Escalation Service.
Phase 12 — Framework-agnostic human handoff and escalation management service.
"""
from datetime import datetime, timedelta, timezone
import logging
from typing import Any
import uuid

from bson import ObjectId
from motor.motor_asyncio import AsyncIOMotorDatabase

from app.services.human_escalation.models import (
    EscalationPriority,
    EscalationReason,
    HumanEscalationRequest,
    HumanEscalationResult,
)

logger = logging.getLogger(__name__)


class HumanEscalationService:
    """Service that manages controlled human escalation and handoff requests.
    Preserves lead and qualification context, enforces idempotency, avoids faking human presence,
    and integrates with TelephonyTransferProvider.
    """

    def __init__(
        self,
        db: AsyncIOMotorDatabase | None = None,
        telephony_provider: Any | None = None,
    ):
        self._db = db
        self._telephony_provider = telephony_provider

    def _get_db(self) -> AsyncIOMotorDatabase | None:
        return self._db

    def get_telephony_provider(self) -> Any | None:
        return self._telephony_provider

    def _resolve_priority(self, reason: EscalationReason, current_priority: EscalationPriority) -> EscalationPriority:
        """Determines effective escalation priority based on reason and existing priority."""
        if current_priority == EscalationPriority.URGENT:
            return EscalationPriority.URGENT

        if reason == EscalationReason.SYSTEM_FAILURE:
            return EscalationPriority.URGENT
        elif reason in (EscalationReason.HIGH_VALUE_LEAD, EscalationReason.CUSTOMER_FRUSTRATION):
            return EscalationPriority.HIGH

        return current_priority

    def _resolve_target_team(self, reason: EscalationReason) -> str:
        """Determines target routing desk for the escalation."""
        if reason == EscalationReason.NEGOTIATION_REQUEST:
            return "sales_negotiation_desk"
        elif reason == EscalationReason.COMPLEX_QUERY:
            return "legal_and_advisory_desk"
        elif reason == EscalationReason.HIGH_VALUE_LEAD:
            return "premium_relationship_desk"
        elif reason == EscalationReason.CUSTOMER_FRUSTRATION:
            return "customer_success_supervisor"
        return "property_specialist"

    async def request_escalation(self, req: HumanEscalationRequest) -> HumanEscalationResult:
        """Registers a structured human escalation request.
        Idempotent over identical recent requests within the same call/session.
        Integrates with TelephonyTransferProvider when available.
        """
        priority = self._resolve_priority(req.reason, req.priority)
        target_team = self._resolve_target_team(req.reason)

        preserved_context: dict[str, Any] = {
            "selected_property_id": req.selected_property_id,
            "qualification": req.qualification,
            "user_utterance": req.user_utterance,
            "notes": req.notes,
            **req.context,
        }

        # Phase 14: Telephony transfer provider check
        transfer_status = "transfer_requested"
        transfer_meta: dict[str, Any] = {}
        if self._telephony_provider is not None:
            from app.services.telephony.models import TelephonyTransferRequest as TelReq
            tel_req = TelReq(
                session_id=req.session_id,
                call_sid=req.call_id,
                target_destination=target_team,
                caller_phone=req.context.get("phone"),
                caller_name=req.context.get("name"),
                lead_id=req.lead_id,
                reason=req.reason.value,
                context=preserved_context,
            )
            tel_res = await self._telephony_provider.transfer(tel_req)
            transfer_status = tel_res.status.value
            transfer_meta["telephony_provider"] = tel_res.provider
            transfer_meta["telephony_transfer_id"] = tel_res.transfer_id
            transfer_meta["telephony_success"] = tel_res.success
            transfer_meta["telephony_error"] = tel_res.error
            if not tel_res.success:
                message = f"Telephony transfer could not be established: {tel_res.error or 'Operator busy'}. Escalation ticket logged."
            else:
                message = tel_res.message or f"Human escalation routed to {target_team}."

            # Phase 16: Asynchronous transfer follow-up dispatch
            try:
                from app.services.jobs.dispatcher import get_job_dispatcher
                from app.services.jobs.models import JobRequest, JobType
                dispatcher = get_job_dispatcher()
                followup_key = f"transfer_followup:{req.session_id or req.call_id or req.lead_id}:{req.reason.value}"
                followup_req = JobRequest(
                    job_type=JobType.TRANSFER_FOLLOWUP,
                    payload={
                        "session_id": req.session_id,
                        "call_sid": req.call_id,
                        "lead_id": req.lead_id,
                        "reason": req.reason.value,
                        "status": transfer_status,
                        "destination": getattr(self._telephony_provider, "operator_number", "operator"),
                    },
                    idempotency_key=followup_key,
                    max_retries=3,
                )
                await dispatcher.dispatch(followup_req, execute_inline=False)
            except Exception as disp_err:
                pass
        else:
            message = f"Human escalation request recorded. Routed to {target_team}."

        db = self._get_db()
        if db is not None:
            now = datetime.now(timezone.utc)
            # Idempotency check: look for recent escalation for same session or lead with same reason
            filter_query: dict[str, Any] = {
                "reason": req.reason.value,
                "created_at": {"$gte": now - timedelta(minutes=10)},
            }
            if req.session_id:
                filter_query["session_id"] = req.session_id
            elif req.lead_id and ObjectId.is_valid(req.lead_id):
                filter_query["lead_id"] = ObjectId(req.lead_id)

            if len(filter_query) > 2:
                existing = await db.escalations.find_one(filter_query)
                if existing:
                    return HumanEscalationResult(
                        escalation_id=str(existing["_id"]),
                        success=True,
                        reason=req.reason,
                        priority=priority,
                        lead_id=req.lead_id,
                        status=existing.get("status", transfer_status),
                        message="Active escalation request retrieved (idempotent).",
                        target_team=existing.get("target_team", target_team),
                        context=existing.get("context", preserved_context),
                        metadata={"idempotent": True, "created_at": existing.get("created_at"), **transfer_meta},
                    )

            doc = {
                "session_id": req.session_id,
                "call_id": req.call_id,
                "lead_id": ObjectId(req.lead_id) if (req.lead_id and ObjectId.is_valid(req.lead_id)) else req.lead_id,
                "reason": req.reason.value,
                "priority": priority.value,
                "target_team": target_team,
                "status": transfer_status,
                "context": preserved_context,
                "created_at": now,
                "metadata": transfer_meta,
            }
            res = await db.escalations.insert_one(doc)
            escalation_id = str(res.inserted_id)

            return HumanEscalationResult(
                escalation_id=escalation_id,
                success=True,
                reason=req.reason,
                priority=priority,
                lead_id=req.lead_id,
                status=transfer_status,
                message=message,
                target_team=target_team,
                context=preserved_context,
                metadata={"idempotent": False, "created_at": now.isoformat(), **transfer_meta},
            )
        else:
            escalation_id = f"esc_{uuid.uuid4().hex[:12]}"
            return HumanEscalationResult(
                escalation_id=escalation_id,
                success=True,
                reason=req.reason,
                priority=priority,
                lead_id=req.lead_id,
                status=transfer_status,
                message=message if self._telephony_provider else f"Human escalation request recorded (in-memory). Routed to {target_team}.",
                target_team=target_team,
                context=preserved_context,
                metadata={"in_memory": True, **transfer_meta},
            )

