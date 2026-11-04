"""Escalation inbox service.

  * `raise_escalation` is idempotent per `dedupe_key` — across ALL statuses, so
    an item a person already resolved is never raised again for the same cause.
  * Resolving runs the resolver registered for the item's `type`; the decision
    is validated against the item's own options first.
"""
from datetime import datetime, timezone
from typing import Awaitable, Callable

from bson import ObjectId
from motor.motor_asyncio import AsyncIOMotorDatabase

from app.services.inbox.schemas import DecisionOption, EscalationOut, EscalationStatus

# (db, escalation_doc, decision_key, actor) -> short human-readable result
Resolver = Callable[..., Awaitable[str]]
_RESOLVERS: dict[str, Resolver] = {}


def register_resolver(type_: str, fn: Resolver) -> None:
    _RESOLVERS[type_] = fn


class EscalationNotFoundError(ValueError):
    pass


class EscalationClosedError(ValueError):
    pass


class InvalidDecisionError(ValueError):
    pass


async def _to_out(db: AsyncIOMotorDatabase, doc: dict) -> EscalationOut:
    lead_name = None
    if doc.get("lead_id"):
        lead = await db.leads.find_one({"_id": doc["lead_id"]}, {"name": 1})
        lead_name = lead.get("name") if lead else None
    return EscalationOut(
        id=str(doc["_id"]), type=doc["type"], title=doc["title"], reason=doc["reason"],
        lead_id=str(doc["lead_id"]) if doc.get("lead_id") else None, lead_name=lead_name,
        ref_type=doc.get("ref_type"), ref_id=doc.get("ref_id"), status=EscalationStatus(doc["status"]),
        options=[DecisionOption(**o) for o in doc.get("options", [])],
        created_at=doc["created_at"], resolved_at=doc.get("resolved_at"),
        resolution=doc.get("resolution"), resolved_by=doc.get("resolved_by"),
        resolution_note=doc.get("resolution_note"),
    )


async def raise_escalation(
    db: AsyncIOMotorDatabase,
    *,
    type: str,
    title: str,
    reason: str,
    options: list[DecisionOption],
    dedupe_key: str,
    lead_id: str | None = None,
    ref_type: str | None = None,
    ref_id: str | None = None,
    now: datetime | None = None,
) -> tuple[EscalationOut, bool]:
    """Returns (item, created). `created` is False if one with this key already exists."""
    existing = await db.escalations.find_one({"dedupe_key": dedupe_key})
    if existing:
        return await _to_out(db, existing), False
    doc = {
        "type": type, "title": title, "reason": reason, "dedupe_key": dedupe_key,
        "lead_id": ObjectId(lead_id) if lead_id else None, "ref_type": ref_type, "ref_id": ref_id,
        "status": EscalationStatus.OPEN.value, "options": [o.model_dump() for o in options],
        "created_at": now or datetime.now(timezone.utc), "resolved_at": None, "resolution": None, "resolved_by": None,
    }
    doc["_id"] = (await db.escalations.insert_one(doc)).inserted_id
    return await _to_out(db, doc), True


async def list_escalations(
    db: AsyncIOMotorDatabase, status: str = "open", limit: int = 100, lead_id: str | None = None
) -> list[EscalationOut]:
    # Only inbox-shaped documents: the same collection can hold records written by other
    # components (e.g. a voice transfer record) that have no type/title/options.
    query: dict = {"type": {"$exists": True}}
    if status != "all":
        query["status"] = status
    if lead_id:
        if not ObjectId.is_valid(lead_id):
            return []
        query["lead_id"] = ObjectId(lead_id)
    cursor = db.escalations.find(query).sort("created_at", -1).limit(limit)
    return [await _to_out(db, d) async for d in cursor]


async def count_open(db: AsyncIOMotorDatabase) -> int:
    return await db.escalations.count_documents(
        {"type": {"$exists": True}, "status": EscalationStatus.OPEN.value}
    )


async def _get_doc(db: AsyncIOMotorDatabase, escalation_id: str) -> dict:
    try:
        doc = await db.escalations.find_one({"_id": ObjectId(escalation_id)})
    except Exception:
        doc = None
    if not doc:
        raise EscalationNotFoundError(f"Escalation {escalation_id!r} does not exist")
    return doc


async def resolve(
    db: AsyncIOMotorDatabase, escalation_id: str, decision: str, *, actor: str = "Manual",
    note: str | None = None, now: datetime | None = None,
) -> EscalationOut:
    doc = await _get_doc(db, escalation_id)
    if doc["status"] != EscalationStatus.OPEN.value:
        raise EscalationClosedError("This item has already been handled.")
    if decision not in {o["key"] for o in doc.get("options", [])}:
        raise InvalidDecisionError(f"{decision!r} is not one of this item's options.")

    resolver = _RESOLVERS.get(doc["type"])
    # Claim it first so two people (or a double click) can't both act on it.
    now = now or datetime.now(timezone.utc)
    claimed = await db.escalations.update_one(
        {"_id": doc["_id"], "status": EscalationStatus.OPEN.value},
        {"$set": {
            "status": EscalationStatus.RESOLVED.value, "resolved_at": now, "resolved_by": actor,
            "resolution": decision, "resolution_note": (note or "").strip() or None,
        }},
    )
    if claimed.modified_count == 0:
        raise EscalationClosedError("This item has already been handled.")
    try:
        result = await resolver(db, doc, decision, actor) if resolver else "Recorded."
    except Exception:
        # The action failed — put it back so it isn't lost.
        await db.escalations.update_one(
            {"_id": doc["_id"]},
            {"$set": {"status": EscalationStatus.OPEN.value, "resolved_at": None, "resolved_by": None, "resolution": None, "resolution_note": None}},
        )
        raise
    await db.escalations.update_one({"_id": doc["_id"]}, {"$set": {"resolution": f"{decision}: {result}"}})
    return await _to_out(db, await _get_doc(db, escalation_id))


async def dismiss(db: AsyncIOMotorDatabase, escalation_id: str, *, actor: str = "Manual") -> EscalationOut:
    doc = await _get_doc(db, escalation_id)
    if doc["status"] != EscalationStatus.OPEN.value:
        raise EscalationClosedError("This item has already been handled.")
    await db.escalations.update_one(
        {"_id": doc["_id"]},
        {"$set": {"status": EscalationStatus.DISMISSED.value, "resolved_at": datetime.now(timezone.utc), "resolved_by": actor}},
    )
    return await _to_out(db, await _get_doc(db, escalation_id))
