import asyncio
from motor.motor_asyncio import AsyncIOMotorClient
from app.services.channels.service import send_message
from app.services.channels.schemas import MessageChannel
from app.services.agent_runtime.matching import find_matching_units
from bson import ObjectId

async def run():
    client = AsyncIOMotorClient('mongodb+srv://umeshpofficial_db_user:F1MNSjL4L3qyrNb7@cluster0.bss2ywu.mongodb.net/?appName=Cluster0')
    db = client.nexus
    
    lead_id = '6ac7d8cd289de49e1610ee1f'
    fresh = await db.leads.find_one({'_id': ObjectId(lead_id)})
    
    matches = await find_matching_units(db, fresh)
    
    body = f"Hello {fresh.get('name', '')},\n\nBased on your preferences, we found some excellent properties for you:\n\n"
    for m in matches:
        body += f"- {m.project_name} ({m.project_location})\n"
        body += f"  Configuration: {m.configuration}\n"
        body += f"  Base Price: Rs{m.base_price:,.0f}\n"
        body += f"  Why it fits: {', '.join(m.match_reasons)}\n\n"
    body += "We will reach out to schedule a site visit soon!\n\nBest Regards,\nVastu Realty"

    out = await send_message(
        db,
        lead_id,
        MessageChannel.EMAIL,
        subject="Your Matched Properties - Vastu Realty",
        body=body,
    )
    print("Sent message, Outbox ID:", out.id)

asyncio.run(run())
