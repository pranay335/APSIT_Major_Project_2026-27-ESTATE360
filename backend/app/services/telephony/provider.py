"""Telephony Transfer Provider interface and implementations.
Phase 14 — Telephony transfer abstraction (Mock and Twilio boundary).
"""
import logging
from typing import Any, Protocol, runtime_checkable
import uuid

from app.core.config import settings
from app.services.telephony.models import (
    TelephonyTransferRequest,
    TelephonyTransferResult,
    TransferStatus,
)
from app.services.voice.observability import log_voice_event

logger = logging.getLogger(__name__)


@runtime_checkable
class TelephonyTransferProvider(Protocol):
    """Protocol for telephony transfer operations (Twilio, Exotel, Plivo, etc.)."""

    async def transfer(self, request: TelephonyTransferRequest) -> TelephonyTransferResult:
        """Initiates a warm/cold transfer to a human specialist or operator desk."""
        ...


class MockTelephonyTransferProvider:
    """Mock telephony transfer provider for deterministic test verification.
    Allows configuring success, failure, and recording simulated transfers.
    """

    def __init__(self, provider_name: str = "mock_telephony"):
        self.provider_name = provider_name
        self.should_succeed: bool = True
        self.should_pend: bool = False
        self.failure_reason: str = "Simulated telephony trunk unavailable"
        self.transfers: list[dict[str, Any]] = []

    async def transfer(self, request: TelephonyTransferRequest) -> TelephonyTransferResult:
        log_voice_event("telephony_transfer_requested", {
            "provider": self.provider_name,
            "target": request.target_destination,
            "call_sid": request.call_sid,
            "lead_id": request.lead_id,
        })

        if not self.should_succeed:
            log_voice_event("telephony_transfer_failed", {
                "provider": self.provider_name,
                "error": self.failure_reason,
                "call_sid": request.call_sid,
            })
            res = TelephonyTransferResult(
                success=False,
                status=TransferStatus.TRANSFER_FAILED,
                provider=self.provider_name,
                error=self.failure_reason,
                message=f"Telephony transfer failed: {self.failure_reason}",
                destination_routed=request.target_destination,
            )
            self.transfers.append({"request": request.model_dump(), "result": res.model_dump()})
            return res

        if self.should_pend:
            transfer_id = f"trf_{uuid.uuid4().hex[:10]}"
            res = TelephonyTransferResult(
                success=True,
                status=TransferStatus.PENDING_OPERATOR,
                provider=self.provider_name,
                transfer_id=transfer_id,
                message="Transfer enqueued; waiting for available operator.",
                destination_routed=request.target_destination,
            )
            self.transfers.append({"request": request.model_dump(), "result": res.model_dump()})
            return res

        transfer_id = f"trf_{uuid.uuid4().hex[:10]}"
        log_voice_event("telephony_transfer_succeeded", {
            "provider": self.provider_name,
            "transfer_id": transfer_id,
            "target": request.target_destination,
            "call_sid": request.call_sid,
        })
        res = TelephonyTransferResult(
            success=True,
            status=TransferStatus.TRANSFERRED,
            provider=self.provider_name,
            transfer_id=transfer_id,
            message="Caller successfully connected to specialist.",
            destination_routed=request.target_destination,
        )
        self.transfers.append({"request": request.model_dump(), "result": res.model_dump()})
        return res


class TwilioTransferProvider:
    """Production Twilio transfer provider using existing repository configuration.
    Initiates live call redirection / transfer via Twilio Voice API when configured,
    with strict validation, idempotency, and safe failure handling.
    """

    def __init__(
        self,
        account_sid: str | None = None,
        auth_token: str | None = None,
        operator_number: str | None = None,
        http_client: Any | None = None,
    ):
        self.provider_name = "twilio"
        self.account_sid = account_sid or settings.estate360_telephony_account_sid
        self.auth_token = auth_token or settings.estate360_telephony_auth_token
        self.operator_number = operator_number or settings.estate360_operator_destination_number
        self._http_client = http_client
        self._transferred_call_sids: set[str] = set()

    def is_configured(self) -> bool:
        return bool(self.account_sid and self.auth_token)

    async def transfer(self, request: TelephonyTransferRequest) -> TelephonyTransferResult:
        log_voice_event("telephony_transfer_requested", {
            "provider": self.provider_name,
            "target": request.target_destination,
            "call_sid": request.call_sid,
            "lead_id": request.lead_id,
        })

        if not self.is_configured():
            log_voice_event("telephony_transfer_failed", {
                "provider": self.provider_name,
                "error": "Twilio telephony credentials not configured in environment",
            })
            return TelephonyTransferResult(
                success=False,
                status=TransferStatus.TRANSFER_FAILED,
                provider=self.provider_name,
                error="Twilio telephony credentials not configured",
                message="Cannot initiate live Twilio transfer: telephony configuration missing.",
                destination_routed=request.target_destination,
            )

        if not request.call_sid:
            log_voice_event("telephony_transfer_failed", {
                "provider": self.provider_name,
                "error": "CallSid required for Twilio transfer",
            })
            return TelephonyTransferResult(
                success=False,
                status=TransferStatus.TRANSFER_FAILED,
                provider=self.provider_name,
                error="CallSid required for Twilio transfer",
                message="Cannot transfer without an active CallSid.",
                destination_routed=request.target_destination,
            )

        # Duplicate transfer prevention
        if request.call_sid in self._transferred_call_sids:
            log_voice_event("telephony_transfer_failed", {
                "provider": self.provider_name,
                "error": "Duplicate transfer attempt for call",
                "call_sid": request.call_sid,
            })
            return TelephonyTransferResult(
                success=False,
                status=TransferStatus.TRANSFER_FAILED,
                provider=self.provider_name,
                error="Call transfer already in progress or completed",
                message="Transfer already requested for this active call.",
                destination_routed=request.target_destination,
            )

        destination = self.operator_number or request.metadata.get("operator_number")
        if not destination:
            log_voice_event("telephony_transfer_failed", {
                "provider": self.provider_name,
                "error": "Live operator destination number not provisioned",
            })
            return TelephonyTransferResult(
                success=False,
                status=TransferStatus.TRANSFER_FAILED,
                provider=self.provider_name,
                error="Live operator destination not provisioned",
                message="Live specialist line currently unavailable.",
                destination_routed=request.target_destination,
            )

        # Support dry-run mode (Step 10)
        from app.core.config import settings
        if getattr(settings, "estate360_voice_dry_run", False):
            self._transferred_call_sids.add(request.call_sid)
            transfer_id = f"dryrun_twtrf_{uuid.uuid4().hex[:10]}"
            log_voice_event("telephony_transfer_dry_run_simulated", {
                "provider": self.provider_name,
                "call_sid": request.call_sid,
                "transfer_id": transfer_id,
                "destination": destination,
            })
            return TelephonyTransferResult(
                success=True,
                status=TransferStatus.TRANSFERRED,
                provider=self.provider_name,
                transfer_id=transfer_id,
                message="[DRY-RUN] Call transfer simulated to specialist without live dialing.",
                destination_routed=destination,
                metadata={"dry_run": True},
            )

        # Execute Twilio call modification via REST API
        import httpx
        url = f"https://api.twilio.com/2010-04-01/Accounts/{self.account_sid}/Calls/{request.call_sid}.json"
        twiml_redirect = f"<Response><Dial>{destination}</Dial></Response>"
        data = {"Twiml": twiml_redirect}

        try:
            client = self._http_client or httpx.AsyncClient(timeout=6.0)
            close_client = self._http_client is None
            try:
                resp = await client.post(url, auth=(self.account_sid, self.auth_token), data=data)
                if resp.status_code in (200, 202):
                    self._transferred_call_sids.add(request.call_sid)
                    transfer_id = f"twtrf_{uuid.uuid4().hex[:10]}"
                    log_voice_event("telephony_transfer_succeeded", {
                        "provider": self.provider_name,
                        "call_sid": request.call_sid,
                        "transfer_id": transfer_id,
                    })
                    return TelephonyTransferResult(
                        success=True,
                        status=TransferStatus.TRANSFERRED,
                        provider=self.provider_name,
                        transfer_id=transfer_id,
                        message="Call successfully transferred to specialist.",
                        destination_routed=destination,
                    )
                else:
                    log_voice_event("telephony_transfer_failed", {
                        "provider": self.provider_name,
                        "http_status": resp.status_code,
                    })
                    return TelephonyTransferResult(
                        success=False,
                        status=TransferStatus.TRANSFER_FAILED,
                        provider=self.provider_name,
                        error=f"Twilio API returned HTTP {resp.status_code}",
                        message="Specialist line could not be connected via Twilio.",
                        destination_routed=destination,
                    )
            finally:
                if close_client:
                    await client.aclose()
        except Exception as e:
            logger.error("Twilio transfer exception: %s", type(e).__name__)
            return TelephonyTransferResult(
                success=False,
                status=TransferStatus.TRANSFER_FAILED,
                provider=self.provider_name,
                error="Twilio API network/timeout error",
                message="Telephony network timeout during transfer.",
                destination_routed=destination,
            )


def create_telephony_transfer_provider(provider_type: str | None = None) -> TelephonyTransferProvider:
    """Factory creating configured TelephonyTransferProvider instance.
    Supports: 'mock', 'twilio'. Defaults to settings.estate360_telephony_transfer_provider or 'mock'.
    """
    from app.core.config import settings
    selected = (provider_type or settings.estate360_telephony_transfer_provider or "mock").lower().strip()

    if selected == "mock":
        return MockTelephonyTransferProvider()
    elif selected == "twilio":
        return TwilioTransferProvider()
    else:
        logger.warning("Unsupported telephony transfer provider '%s', falling back to MockTelephonyTransferProvider", selected)
        return MockTelephonyTransferProvider()

