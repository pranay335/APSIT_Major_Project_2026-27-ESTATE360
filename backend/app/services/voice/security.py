"""Voice Pipeline Security, Input Validation, and Rate Limiting.
Phase 8 — Hardened authentication, signature verification, authorization checks,
and resource protection for Estate360 Voice AI.
"""
import base64
import hashlib
import hmac
import logging
import re
import time
from typing import Any

from bson import ObjectId
from motor.motor_asyncio import AsyncIOMotorDatabase

from app.core.config import settings
from app.services.lead.dedup import normalize_phone

logger = logging.getLogger("app.services.voice.security")


def compute_twilio_signature(url: str, params: dict[str, Any], auth_token: str) -> str:
    """Computes the standard Twilio HMAC-SHA1 signature.

    Algorithm:
      1. Start with the full request URL.
      2. Sort POST parameter keys alphabetically.
      3. Append each key and its value to the URL string.
      4. Sign with HMAC-SHA1 using the auth token as secret.
      5. Base64-encode the digest.
    """
    signature_data = url
    for key in sorted(params.keys()):
        signature_data += f"{key}{params[key]}"

    mac = hmac.new(
        auth_token.encode("utf-8"),
        signature_data.encode("utf-8"),
        hashlib.sha1,
    )
    return base64.b64encode(mac.digest()).decode("ascii")


def reconstruct_public_webhook_url(
    raw_url: str,
    headers: dict[str, str] | None = None,
    enforce_https: bool = False,
) -> str:
    """Reconstructs the external public URL for Twilio signature validation behind reverse proxies.

    Handles X-Forwarded-Proto, X-Forwarded-Host, and Host headers without allowing signature bypass.
    Enforces HTTPS scheme in production mode.
    """
    from urllib.parse import urlparse, urlunparse

    parsed = urlparse(raw_url)
    scheme = parsed.scheme or "http"
    netloc = parsed.netloc

    if headers:
        norm_headers = {k.lower(): v for k, v in headers.items()}
        fwd_proto = norm_headers.get("x-forwarded-proto")
        if fwd_proto:
            scheme = fwd_proto.split(",")[0].strip().lower()

        fwd_host = norm_headers.get("x-forwarded-host")
        if fwd_host:
            netloc = fwd_host.split(",")[0].strip()
        elif "host" in norm_headers:
            netloc = norm_headers["host"].strip()

    if enforce_https or settings.estate360_app_env in ("prod", "production"):
        scheme = "https"

    return urlunparse((scheme, netloc, parsed.path, parsed.params, parsed.query, parsed.fragment))


def validate_twilio_signature(
    url: str,
    params: dict[str, Any],
    signature: str | None,
    auth_token: str | None = None,
    headers: dict[str, str] | None = None,
) -> bool:
    """Validates the X-Twilio-Signature header on incoming webhooks.

    If auth_token is not configured and app_env is not 'prod', allows requests
    to ensure seamless local testing and development.
    Supports reverse-proxy forwarded headers for URL reconstruction.
    """
    token = auth_token if auth_token is not None else settings.estate360_telephony_auth_token

    # In dev/test when no auth token is configured, allow for local testing
    if not token:
        if settings.estate360_app_env in ("dev", "test", "local"):
            return True
        logger.warning("[Security] Telephony auth token not configured in production environment!")
        return False

    if not signature:
        logger.warning("[Security] Missing X-Twilio-Signature header on webhook request.")
        return False

    # Check direct URL first
    expected_sig = compute_twilio_signature(url, params, token)
    if hmac.compare_digest(expected_sig, signature):
        return True

    # Check reconstructed URL if headers provided
    if headers:
        reconstructed_url = reconstruct_public_webhook_url(url, headers=headers)
        recon_sig = compute_twilio_signature(reconstructed_url, params, token)
        if hmac.compare_digest(recon_sig, signature):
            return True

    logger.warning("[Security] Invalid Twilio signature received.")
    return False


def validate_lead_id(lead_id: str | None) -> str | None:
    """Validates that a lead_id is a syntactically valid BSON ObjectId."""
    if not lead_id or not str(lead_id).strip():
        return None
    val = str(lead_id).strip()
    if ObjectId.is_valid(val):
        return val
    logger.warning(f"[Security] Malformed lead_id rejected: {val!r}")
    return None


async def verify_caller_authorization(
    db: AsyncIOMotorDatabase,
    lead_id: str | None,
    caller_phone: str | None,
) -> bool:
    """Verifies that the caller's phone number owns the specified lead_id.

    Prevents a malicious caller from supplying an arbitrary lead_id to access
    or overwrite another customer's stored qualification state or memory.
    """
    if not lead_id:
        return True

    validated_id = validate_lead_id(lead_id)
    if not validated_id:
        return False

    if not caller_phone:
        logger.warning(f"[Security] Caller provided lead_id {lead_id} without caller phone number.")
        return False

    try:
        norm_caller = normalize_phone(caller_phone)
        lead_doc = await db.leads.find_one({"_id": ObjectId(validated_id)})
        if not lead_doc:
            logger.warning(f"[Security] lead_id {validated_id} not found in database.")
            return False

        lead_phone = lead_doc.get("phone", "")
        if lead_phone and lead_phone != norm_caller:
            logger.warning(
                f"[Security] Authorization mismatch: caller {norm_caller[-4:]} does not match "
                f"lead phone {lead_phone[-4:]} for lead {validated_id}."
            )
            return False

        return True
    except Exception as e:
        logger.error(f"[Security] Error during caller authorization check: {e}")
        return False


class VoiceCallLimiter:
    """In-memory concurrency limiter protecting voice resources against exhaustion."""

    def __init__(self, max_concurrent_calls: int = 50):
        self.max_concurrent_calls = max_concurrent_calls
        self._active_sessions: set[str] = set()

    @property
    def active_count(self) -> int:
        return len(self._active_sessions)

    def try_acquire(self, session_id: str) -> bool:
        """Attempts to register an active session. Returns False if capacity reached."""
        if len(self._active_sessions) >= self.max_concurrent_calls:
            logger.warning(
                f"[ResourceProtection] Concurrency limit ({self.max_concurrent_calls}) "
                f"reached. Rejecting session {session_id}."
            )
            return False
        self._active_sessions.add(session_id)
        return True

    def release(self, session_id: str) -> None:
        """Releases the session registration."""
        self._active_sessions.discard(session_id)


class WebhookRateLimiter:
    """In-memory sliding-window rate limiter for voice webhook requests."""

    def __init__(self, max_requests: int = 60, window_seconds: float = 60.0):
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._requests: dict[str, list[float]] = {}

    def is_allowed(self, client_id: str) -> bool:
        """Evaluates whether client_id has exceeded rate limits."""
        now = time.time()
        timestamps = self._requests.get(client_id, [])

        # Filter out expired timestamps
        valid_ts = [t for t in timestamps if now - t < self.window_seconds]
        if len(valid_ts) >= self.max_requests:
            logger.warning(f"[RateLimit] Rate limit exceeded for client {client_id}")
            self._requests[client_id] = valid_ts
            return False

        valid_ts.append(now)
        self._requests[client_id] = valid_ts
        return True


# Global process singletons for rate and concurrency limiting
voice_call_limiter = VoiceCallLimiter(max_concurrent_calls=50)
webhook_rate_limiter = WebhookRateLimiter(max_requests=60, window_seconds=60.0)
