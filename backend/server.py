from fastapi import FastAPI
from starlette.middleware.cors import CORSMiddleware
from database import db, client
import stripe_billing
import email_service
from helpers import auto_close_stale_sessions
import logging
import asyncio
import os
from datetime import datetime, timezone, timedelta

# Import route modules
from routes import (
    auth, customers, inventory, rentals,
    maintenance, reports, dashboard, sources,
    cash, settings, billing, superadmin, support_chat, support_tickets,
    external_bookings
)

app = FastAPI(title="AlpineFlow API")

# Include all routers
app.include_router(auth.router)
app.include_router(customers.router)
app.include_router(inventory.router)
app.include_router(rentals.router)
app.include_router(maintenance.router)
app.include_router(reports.router)
app.include_router(dashboard.router)
app.include_router(sources.router)
app.include_router(cash.router)
app.include_router(settings.router)
app.include_router(billing.router)
app.include_router(superadmin.router)
app.include_router(support_chat.router)
app.include_router(support_tickets.router)
app.include_router(external_bookings.router)

app.add_middleware(
    CORSMiddleware,
    allow_credentials=True,
    allow_origins=os.environ.get('CORS_ORIGINS', '*').split(','),
    allow_methods=["*"],
    allow_headers=["*"],
)

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


@app.on_event("startup")
async def startup_db_indexes():
    try:
        await stripe_billing.sync_products_and_prices(db)
        logger.info("Stripe products synced on startup")
    except Exception as e:
        logger.warning(f"Stripe sync skipped: {e}")

    try:
        await email_service.seed_default_templates(db)
        logger.info("Email templates seeded")
    except Exception as e:
        logger.warning(f"Email template seeding skipped: {e}")

    try:
        await db.customers.create_index([("store_id", 1), ("dni", 1)])
        await db.customers.create_index("name")
        await db.customers.create_index("phone")
        await db.customers.create_index("created_at")
        await db.customers.create_index("source")
        await db.rentals.create_index("status")
        await db.rentals.create_index("customer_id")
        await db.rentals.create_index("customer_dni")
        await db.rentals.create_index("start_date")
        await db.rentals.create_index("end_date")
        await db.items.create_index([("store_id", 1), ("internal_code", 1)])
        await db.items.create_index([("store_id", 1), ("barcode", 1)])
        await db.items.create_index([("store_id", 1), ("barcode_2", 1)])
        await db.items.create_index([("store_id", 1), ("serial_number", 1)])
        await db.items.create_index([("store_id", 1), ("status", 1)])
        await db.items.create_index([("store_id", 1), ("item_type", 1)])
        await db.items.create_index([
            ("internal_code", "text"),
            ("barcode", "text"),
            ("brand", "text"),
            ("model", "text")
        ], default_language="spanish")
        logger.info("Database indexes created successfully")
        # Online bookings + API keys indexes
        await db.online_bookings.create_index([("store_id", 1), ("status", 1)])
        await db.online_bookings.create_index([("store_id", 1), ("localizador", 1)], unique=True)
        await db.online_bookings.create_index("created_at")
        await db.api_keys.create_index([("key_hash", 1)], unique=True)
        await db.api_keys.create_index([("store_id", 1), ("active", 1)])
    except Exception as e:
        logger.warning(f"Index creation error (may already exist): {e}")

    await validate_multitenant_isolation()


async def validate_multitenant_isolation():
    try:
        stores = await db.stores.distinct("store_id")
        valid_store_ids = set(stores)
        orphan_items = await db.items.count_documents({
            "$or": [
                {"store_id": {"$exists": False}},
                {"store_id": None},
                {"store_id": {"$nin": list(valid_store_ids)}}
            ]
        })
        if orphan_items > 0:
            logger.error(f"SECURITY ALERT: {orphan_items} items without valid store_id!")
        orphan_customers = await db.customers.count_documents({
            "$or": [{"store_id": {"$exists": False}}, {"store_id": None}]
        })
        if orphan_customers > 0:
            logger.error(f"SECURITY ALERT: {orphan_customers} customers without store_id!")
        orphan_rentals = await db.rentals.count_documents({
            "$or": [{"store_id": {"$exists": False}}, {"store_id": None}]
        })
        if orphan_rentals > 0:
            logger.error(f"SECURITY ALERT: {orphan_rentals} rentals without store_id!")
        total_orphans = orphan_items + orphan_customers + orphan_rentals
        if total_orphans == 0:
            logger.info("Multi-tenant isolation: ALL DATA PROPERLY ISOLATED")
        else:
            logger.error(f"MULTI-TENANT VIOLATION: {total_orphans} records without proper store_id!")
    except Exception as e:
        logger.error(f"Error validating multi-tenant isolation: {e}")

    asyncio.create_task(_daily_trial_reminder_cron())
    asyncio.create_task(_data_retention_cron())

    try:
        closed = await auto_close_stale_sessions()
        if closed > 0:
            logger.info(f"Startup: Auto-closed {closed} stale cash sessions")
    except Exception as e:
        logger.error(f"Startup auto-close error: {e}")

    try:
        orphan_closings = await db.cash_closings.find(
            {"store_id": {"$exists": False}}, {"_id": 0, "id": 1, "session_id": 1}
        ).to_list(500)
        if orphan_closings:
            migrated = 0
            for oc in orphan_closings:
                session = await db.cash_sessions.find_one({"id": oc.get("session_id")}, {"_id": 0, "store_id": 1})
                if session and session.get("store_id"):
                    await db.cash_closings.update_one(
                        {"id": oc["id"]},
                        {"$set": {"store_id": session["store_id"]}}
                    )
                    migrated += 1
            if migrated > 0:
                logger.info(f"Migrated store_id to {migrated} cash closings")
    except Exception as e:
        logger.error(f"Closing store_id migration error: {e}")

    asyncio.create_task(_midnight_auto_close_cron())


async def _daily_trial_reminder_cron():
    await asyncio.sleep(60)   # short delay after startup
    while True:
        try:
            logger.info("Running daily trial reminder check...")
            result = await email_service.check_and_send_trial_reminders(db)
            logger.info(f"Trial reminder cron result: {result}")
        except Exception as e:
            logger.error(f"Trial reminder cron error: {e}")
        await asyncio.sleep(86400)  # 24h


async def _data_retention_cron():
    """
    Daily cron that runs at 03:00 UTC.
    Enforces 60-day data-retention policy for expired stores:
      - Day 30 → warning email (30 days left)
      - Day 53 → last-chance email (7 days left)
      - Day 60 → cascade delete + audit log
    """
    # First run: wait until next 03:00 UTC
    now = datetime.now(timezone.utc)
    target = now.replace(hour=3, minute=0, second=0, microsecond=0)
    if now >= target:
        target += timedelta(days=1)
    initial_delay = (target - now).total_seconds()
    logger.info(f"Data retention cron: first run in {initial_delay:.0f}s (at 03:00 UTC)")
    await asyncio.sleep(initial_delay)

    while True:
        try:
            logger.info("Running data retention cron...")
            # 1. Expire manual subscriptions that have passed their end date
            result0 = await email_service.expire_manual_subscriptions(db)
            logger.info(f"Manual subscription expiry result: {result0}")
            # 2. Data retention policy (warnings + deletion for expired stores)
            result = await email_service.run_data_retention_cron(db)
            logger.info(f"Data retention cron result: {result}")
            result2 = await email_service.check_and_send_ending_soon_reminders(db)
            logger.info(f"Ending-soon reminders result: {result2}")
        except Exception as e:
            logger.error(f"Data retention cron error: {e}")
        await asyncio.sleep(86400)  # 24h


async def _midnight_auto_close_cron():
    now = datetime.now(timezone.utc)
    tomorrow = (now + timedelta(days=1)).replace(hour=0, minute=0, second=10, microsecond=0)
    initial_delay = (tomorrow - now).total_seconds()
    logger.info(f"Midnight auto-close cron: first run in {initial_delay:.0f}s")
    await asyncio.sleep(initial_delay)
    while True:
        try:
            logger.info("Running midnight auto-close of stale cash sessions...")
            closed = await auto_close_stale_sessions()
            logger.info(f"Midnight auto-close: {closed} sessions closed")
        except Exception as e:
            logger.error(f"Midnight auto-close cron error: {e}")
        await asyncio.sleep(86400)


@app.on_event("shutdown")
async def shutdown_db_client():
    client.close()
