"""Knowledge Base Ingestion Script.
Imports:
1. MongoDB Projects & Inventory
2. Estate360 Grandeur Thane Brochure Knowledge
3. Real Estate Sales & FAQ Knowledge Base
into Qdrant Vector Database.
"""
import asyncio
import logging
from typing import Any
from bson import ObjectId

from app.db.mongo import get_db
from app.services.knowledge.rag_service import (
    COLLECTION_NAME,
    ensure_collection,
    format_project_chunk,
    format_unit_chunk,
    upsert_knowledge_points,
)

logger = logging.getLogger(__name__)

# Curated Estate360 Grandeur Thane Brochure and FAQ knowledge chunks
BROCHURE_AND_FAQ_CHUNKS = [
    {
        "id": "faq-estate360-grandeur-overview",
        "category": "brochure",
        "text": (
            "Estate360 Grandeur Thane is a premier luxury residential project located at Thane West, "
            "Maharashtra (near Majiwada and Ghodbunder Road). Developed by Estate360 Group, the project "
            "features premium 1 BHK, 2 BHK, and 3 BHK luxury residences with modern lifestyle amenities. "
            "MahaRERA Registration Number: DEMO-RERA-001. Expected possession date: December 2026."
        ),
        "metadata": {
            "project": "Estate360 Grandeur Thane",
            "location": "Thane West",
            "topic": "overview",
            "rera": "DEMO-RERA-001",
        },
    },
    {
        "id": "faq-grandeur-amenities",
        "category": "amenities",
        "text": (
            "Amenities at Estate360 Grandeur Thane include: Grand Clubhouse, Rooftop Infinity Swimming Pool, "
            "State-of-the-Art Gymnasium, Landscaped Podium Garden, Jogging Track, Indoor Games Arena (Table Tennis, Billiards), "
            "Children's Play Area, Senior Citizen Sitting Zone, Multi-Tier 24/7 Security with CCTV Surveillance, "
            "100% DG Power Backup for common areas, Covered Multilevel Car Parking, High-Speed Elevators, and EV Charging Stations."
        ),
        "metadata": {
            "project": "Estate360 Grandeur Thane",
            "topic": "amenities",
        },
    },
    {
        "id": "faq-grandeur-pricing-configurations",
        "category": "pricing",
        "text": (
            "Estate360 Grandeur Thane Configurations and Pricing: "
            "1 BHK residences with 480 sq.ft carpet area starting from ₹52 Lakhs base price. "
            "2 BHK luxury residences with 720 sq.ft carpet area starting from ₹80 Lakhs to ₹82 Lakhs base price. "
            "3 BHK premium residences with 1,050 sq.ft carpet area starting from ₹1.25 Crore base price. "
            "Government taxes include 5% GST and standard Stamp Duty & Registration charges."
        ),
        "metadata": {
            "project": "Estate360 Grandeur Thane",
            "topic": "pricing_and_configurations",
        },
    },
    {
        "id": "faq-grandeur-connectivity",
        "category": "location",
        "text": (
            "Location & Connectivity for Estate360 Grandeur Thane: "
            "Situated in Thane West with seamless access to Eastern Express Highway and Ghodbunder Road. "
            "Approx. 10 minutes from Thane Railway Station, 5 minutes from Viviana Mall and Korum Mall, "
            "5 minutes from Jupiter Hospital and Bethany Hospital, and close to top schools including Singhania School and CP Goenka."
        ),
        "metadata": {
            "project": "Estate360 Grandeur Thane",
            "topic": "connectivity",
        },
    },
    {
        "id": "faq-booking-and-payment-plan",
        "category": "sales_policy",
        "text": (
            "Booking & Payment Plan Policy: "
            "Booking amount is typically 10% of the agreement value. "
            "Payments follow a Construction-Linked Payment Plan (CLP) approved by leading financial institutions "
            "including SBI, HDFC Bank, ICICI Bank, and Axis Bank for hassle-free home loan sanctions. "
            "Official quotations include itemized breakdowns of base price, GST, registration, and parking."
        ),
        "metadata": {
            "topic": "booking_and_payment",
        },
    },
    {
        "id": "faq-site-visit-policy",
        "category": "site_visit",
        "text": (
            "Site Visit Booking Policy: "
            "Site visits to Estate360 projects can be scheduled 7 days a week between 10:00 AM and 6:00 PM IST. "
            "Complimentary pickup/drop and guided tour of show apartments are provided by senior property specialists. "
            "Visits require a confirmed time slot with at least 4 hours advance notice."
        ),
        "metadata": {
            "topic": "site_visit",
        },
    },
    {
        "id": "faq-rera-compliance",
        "category": "governance",
        "text": (
            "RERA Compliance & Governance: "
            "All Estate360 projects are strictly registered with MahaRERA. "
            "Estate360 Grandeur Thane is registered under MahaRERA DEMO-RERA-001. "
            "Clear title, bank approvals, and approved architectural plans are available for customer verification. "
            "No unverified promises or hidden charges are made."
        ),
        "metadata": {
            "topic": "rera_compliance",
        },
    },
]


async def sync_all_mongo_inventory_to_qdrant() -> dict[str, int]:
    """Syncs all projects and units from MongoDB plus brochure FAQs into Qdrant."""
    db = get_db()
    ensure_collection()

    points_to_upsert: list[dict[str, Any]] = []

    # 1. Brochure & FAQ points
    for item in BROCHURE_AND_FAQ_CHUNKS:
        points_to_upsert.append(item)

    # 2. MongoDB Projects
    project_map: dict[str, dict[str, Any]] = {}
    async for proj in db.property_projects.find({}):
        p_id = str(proj["_id"])
        project_map[p_id] = proj
        text_chunk = format_project_chunk(proj)
        points_to_upsert.append({
            "id": f"proj-{p_id}",
            "category": "project",
            "text": text_chunk,
            "metadata": {
                "project_id": p_id,
                "project_name": proj.get("name"),
                "location": proj.get("location"),
                "rera": proj.get("rera_registration_number"),
            },
        })

    # 3. MongoDB Units
    async for unit in db.property_units.find({}):
        u_id = str(unit["_id"])
        p_id = str(unit.get("project_id", ""))
        proj = project_map.get(p_id, {})
        p_name = proj.get("name", "Residential Project")
        p_loc = proj.get("location", "Mumbai Region")

        text_chunk = format_unit_chunk(unit, p_name, p_loc)
        points_to_upsert.append({
            "id": f"unit-{u_id}",
            "category": "unit_inventory",
            "text": text_chunk,
            "metadata": {
                "unit_id": u_id,
                "project_id": p_id,
                "project_name": p_name,
                "configuration": unit.get("configuration"),
                "price": unit.get("base_price"),
                "status": unit.get("availability_status"),
                "location": p_loc,
            },
        })

    total_upserted = upsert_knowledge_points(points_to_upsert)
    summary = {
        "faqs": len(BROCHURE_AND_FAQ_CHUNKS),
        "projects": len(project_map),
        "total_points": total_upserted,
    }
    logger.info("Successfully ingested knowledge to Qdrant: %s", summary)
    return summary


if __name__ == "__main__":
    from dotenv import load_dotenv
    from pathlib import Path
    load_dotenv(Path(__file__).parent.parent.parent.parent / ".env")

    print("Starting Qdrant Vector Knowledge Ingestion...")
    res = asyncio.run(sync_all_mongo_inventory_to_qdrant())
    print(f"Ingestion Complete! Ingested {res['total_points']} knowledge vectors into Qdrant.")
