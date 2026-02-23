"""One-time migration: fix trial stores that have incorrect (too-low) limits in settings."""
import asyncio
from motor.motor_asyncio import AsyncIOMotorClient
import os

MONGO_URL = os.environ.get('MONGO_URL', '')
DB_NAME = os.environ.get('DB_NAME', 'skiflow_production')

TRIAL_MAX_USERS = 999
TRIAL_MAX_ITEMS = 999999
TRIAL_MAX_CUSTOMERS = 999999

async def fix_trial_stores():
    client = AsyncIOMotorClient(MONGO_URL)
    db = client[DB_NAME]

    # Find all trial stores (check both plan and plan_type fields)
    trial_stores = await db.stores.find(
        {"$or": [{"plan_type": "trial"}, {"plan": "trial"}]},
        {"_id": 0, "store_id": 1, "name": 1, "plan": 1, "plan_type": 1, "settings": 1}
    ).to_list(1000)

    print(f"Found {len(trial_stores)} trial stores")
    fixed = 0
    for store in trial_stores:
        settings = store.get("settings", {})
        max_u = settings.get("max_users", TRIAL_MAX_USERS)
        max_i = settings.get("max_items", TRIAL_MAX_ITEMS)
        max_c = settings.get("max_customers", TRIAL_MAX_CUSTOMERS)

        if max_u < TRIAL_MAX_USERS or max_i < TRIAL_MAX_ITEMS or max_c < TRIAL_MAX_CUSTOMERS:
            print(f"  FIXING store {store['store_id']} ({store.get('name')}) - was: users={max_u}, items={max_i}, customers={max_c}")
            await db.stores.update_one(
                {"store_id": store["store_id"]},
                {"$set": {
                    "settings.max_users": TRIAL_MAX_USERS,
                    "settings.max_items": TRIAL_MAX_ITEMS,
                    "settings.max_customers": TRIAL_MAX_CUSTOMERS
                }}
            )
            fixed += 1
        else:
            print(f"  OK store {store['store_id']} ({store.get('name')}) - users={max_u}, items={max_i}, customers={max_c}")

    print(f"\nDone. Fixed {fixed} of {len(trial_stores)} trial stores.")
    client.close()

asyncio.run(fix_trial_stores())
