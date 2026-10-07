"""CLI runner to initialize database indexes and seed reproducible development property inventory.
Phase 20 — Safe to run repeatedly (idempotent).
"""
import asyncio
import os
import sys

# Ensure backend root is on sys.path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.core.config import settings
from app.db.init_db import seed_inventory
from app.db.mongo import close_client, get_db


async def main():
    print("=" * 60)
    print("Estate360 — Development Property Inventory Seeder (Phase 20)")
    print("=" * 60)
    print(f"Connecting to MongoDB at: {settings.estate360_mongo_uri}")
    print(f"Database: {settings.estate360_mongo_db_name}")

    db = get_db()
    # Test ping first
    try:
        await db.command("ping")
        print("Connected successfully to MongoDB.")
    except Exception as e:
        print(f"ERROR: Could not connect to MongoDB: {e}")
        sys.exit(1)

    stats = await seed_inventory(db)
    print("\nSeed Summary:")
    print(f"  - Projects: {stats['inserted_projects']} inserted, {stats['existing_projects']} already existing (Total: {stats['total_projects']})")
    print(f"  - Units:    {stats['inserted_units']} inserted, {stats['existing_units']} already existing (Total: {stats['total_units']})")
    print("=" * 60)
    print("Property inventory initialization completed successfully.")
    close_client()


if __name__ == "__main__":
    asyncio.run(main())
