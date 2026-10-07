"""Portal links: creating them, opening them, and accepting a submission.

Tokens are random and unguessable; only a hash is stored, so the database alone
cannot be used to forge a link. A bad token is indistinguishable from one that
never existed (no information leak); an expired or already-used link says so.
"""
import hashlib
import secrets
from datetime import datetime, timedelta, timezone

from bson import ObjectId
from motor.motor_asyncio import AsyncIOMotorDatabase

from app.core.config import settings
from app.services.lead.service import LeadNotFoundError, get_lead
from app.services.portal.registry import get_purpose
from app.services.portal.schemas import FormField, PortalForm, PortalLink


class PortalLinkInvalidError(Exception):
    """No such link."""


class PortalLinkExpiredError(Exception):
    pass


class PortalLinkUsedError(Exception):
    pass


class PortalValidationError(Exception):
    def __init__(self, errors: dict[str, str]):
        super().__init__("Some answers need attention")
        self.errors = errors


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


async def create_link(
    db: AsyncIOMotorDatabase,
    lead_id: str,
    purpose: str,
    *,
    ref_id: str | None = None,
    payload: dict | None = None,
    ttl_days: int | None = None,
    now: datetime | None = None,
) -> PortalLink:
    p = get_purpose(purpose)
    if not p:
        raise ValueError(f"Unknown portal purpose {purpose!r}")
    if not await get_lead(db, lead_id):
        raise LeadNotFoundError(f"Lead {lead_id!r} does not exist")
    now = now or datetime.now(timezone.utc)
    token = secrets.token_urlsafe(32)
    expires = now + timedelta(days=ttl_days or p.ttl_days)
    await db.portal_links.insert_one(
        {
            "token_hash": _hash(token), "lead_id": ObjectId(lead_id), "purpose": purpose, "ref_id": ref_id,
            "payload": payload or {}, "created_at": now, "expires_at": expires, "used_at": None,
        }
    )
    return PortalLink(token=token, url=f"{settings.estate360_public_base_url.rstrip('/')}/p/{token}", expires_at=expires)


async def _load(db: AsyncIOMotorDatabase, token: str, now: datetime) -> tuple[dict, object]:
    doc = await db.portal_links.find_one({"token_hash": _hash(token)}) if token else None
    purpose = get_purpose(doc["purpose"]) if doc else None
    if not doc or not purpose:
        raise PortalLinkInvalidError()
    if _aware(doc["expires_at"]) < now:
        raise PortalLinkExpiredError()
    if purpose.single_use and doc.get("used_at"):
        raise PortalLinkUsedError()
    return doc, purpose


async def open_form(db: AsyncIOMotorDatabase, token: str, *, now: datetime | None = None) -> PortalForm:
    now = now or datetime.now(timezone.utc)
    doc, purpose = await _load(db, token, now)
    return await purpose.build_form(db, doc)


async def open_file(db: AsyncIOMotorDatabase, token: str, *, now: datetime | None = None) -> tuple[bytes, str, str]:
    """The file behind a link (e.g. the quotation PDF). Downloading does not use up
    a single-use link — the lead may still need to answer it."""
    now = now or datetime.now(timezone.utc)
    doc = await db.portal_links.find_one({"token_hash": _hash(token)}) if token else None
    purpose = get_purpose(doc["purpose"]) if doc else None
    if not doc or not purpose or not purpose.build_file:
        raise PortalLinkInvalidError()
    if _aware(doc["expires_at"]) < now:
        raise PortalLinkExpiredError()
    return await purpose.build_file(db, doc)


def _validate(fields: list[FormField], answers: dict) -> dict:
    """Check answers against the form definition; returns the cleaned answers."""
    errors: dict[str, str] = {}
    clean: dict = {}
    for f in fields:
        raw = answers.get(f.name)
        empty = raw is None or (isinstance(raw, str) and not raw.strip()) or raw is False and f.type != "checkbox"
        if empty:
            if f.required:
                errors[f.name] = "Please tick this to continue." if f.type == "checkbox" else "This is required."
            elif f.type == "checkbox":
                clean[f.name] = False
            continue
        if f.type in ("radio", "select"):
            if str(raw) not in {o.value for o in f.options}:
                errors[f.name] = "Please choose one of the options."
                continue
            clean[f.name] = str(raw)
        elif f.type in ("number", "rating"):
            try:
                n = float(raw)
            except (TypeError, ValueError):
                errors[f.name] = "Enter a number."
                continue
            if (f.min is not None and n < f.min) or (f.max is not None and n > f.max):
                errors[f.name] = f"Enter a value between {f.min:g} and {f.max:g}." if f.min is not None and f.max is not None else "Value out of range."
                continue
            clean[f.name] = n
        elif f.type == "checkbox":
            clean[f.name] = bool(raw)
            if f.required and not clean[f.name]:
                errors[f.name] = "Please tick this to continue."
        else:  # text / textarea / date
            text = str(raw).strip()
            if len(text) > 2000:
                errors[f.name] = "That's too long."
                continue
            clean[f.name] = text
    if errors:
        raise PortalValidationError(errors)
    return clean


async def submit(db: AsyncIOMotorDatabase, token: str, answers: dict, *, now: datetime | None = None) -> str:
    now = now or datetime.now(timezone.utc)
    doc, purpose = await _load(db, token, now)
    form = await purpose.build_form(db, doc)
    clean = _validate(form.fields, answers)
    # Claim a single-use link BEFORE acting, so a double-click can't act twice.
    if purpose.single_use:
        claimed = await db.portal_links.update_one({"_id": doc["_id"], "used_at": None}, {"$set": {"used_at": now}})
        if claimed.modified_count == 0:
            raise PortalLinkUsedError()
    try:
        return await purpose.handle_submit(db, doc, clean)
    except Exception:
        if purpose.single_use:  # nothing happened — let the lead try again
            await db.portal_links.update_one({"_id": doc["_id"]}, {"$set": {"used_at": None}})
        raise
