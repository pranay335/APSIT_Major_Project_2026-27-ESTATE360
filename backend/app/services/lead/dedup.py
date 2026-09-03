"""Lead de-duplication — FR-LEAD-001/002.

Primary key: normalized phone number, exact match.
Secondary: email, exact match.
Fuzzy name+phone matching (similarity >= 0.85, per FR-LEAD-002) is a stretch
goal beyond exact-match dedup; exact match on phone/email is implemented
first since it covers the dominant real-world case (VD's own worked
example: same phone number contacting via two channels) and unblocks the
rest of the Lead ingestion pipeline.
"""
import re

from motor.motor_asyncio import AsyncIOMotorDatabase


def normalize_phone(phone: str) -> str:
    """Normalize to E.164-ish digits-only form for comparison."""
    digits = re.sub(r"\D", "", phone)
    if len(digits) == 10:
        digits = "91" + digits  # assume Indian number missing country code
    return "+" + digits


async def find_existing_lead(db: AsyncIOMotorDatabase, phone: str, email: str | None) -> dict | None:
    normalized = normalize_phone(phone)
    query = {"$or": [{"phone": normalized}]}
    if email:
        query["$or"].append({"email": email})
    return await db.leads.find_one(query)
