from fastapi import APIRouter, HTTPException, Depends, UploadFile, File, Query
import re
from database import db
from models import (
    PlatformFiscalDataUpdate, EmailTemplateUpdate, EmailTestRequest,
    PlanUpdate, ResetPasswordRequest,
    VideoTutorial, VideoTutorialCreate, FAQ, FAQCreate,
    UserCreate, UserResponse
)
from helpers import PLAN_LIMITS, get_plan_limits, hash_password, check_plan_limit, create_token, get_platform_fiscal_data, PLATFORM_FISCAL_DATA_DEFAULT
from store_models import StoreCreate, StoreResponse, StoreUpdate
from multitenant import get_current_user, CurrentUser, require_admin, require_super_admin
import stripe_billing
import email_service
import uuid
import os
import base64
import logging
from datetime import datetime, timezone, timedelta
from typing import List, Optional

import io

router = APIRouter(prefix="/api")
logger = logging.getLogger(__name__)

async def _sync_branding_to_stripe(fiscal_data: dict):
    """Sync branding settings (color, footer) to the Stripe platform account."""
    if not stripe_billing.init_stripe():
        return
    import stripe
    update_params = {}
    brand_color = fiscal_data.get("brand_color")
    if brand_color and brand_color.startswith("#"):
        update_params.setdefault("settings", {}).setdefault("branding", {})["primary_color"] = brand_color
    invoice_footer = fiscal_data.get("invoice_footer")
    if invoice_footer:
        update_params.setdefault("settings", {}).setdefault("invoices", {})["default_footer"] = invoice_footer
    invoice_logo_file_id = fiscal_data.get("invoice_logo_stripe_file_id")
    if invoice_logo_file_id:
        update_params.setdefault("settings", {}).setdefault("branding", {})["icon"] = invoice_logo_file_id
    if update_params:
        try:
            stripe.Account.modify(**update_params)
            logger.info(f"Stripe branding synced: {list(update_params.get('settings', {}).keys())}")
        except Exception as e:
            logger.error(f"Stripe Account.modify failed: {e}")
            raise

@router.delete("/admin/cleanup-store-data")
async def cleanup_store_data(current_user: CurrentUser = Depends(get_current_user)):
    """
    CRITICAL: Delete ALL items, customers, and packs for current store.
    Multi-tenant safe - only deletes data for current user's store_id.
    
    Packs are deleted because: No items → No types → No valid packs
    """
    store_filter = current_user.get_store_filter()
    
    # Count before deletion
    items_count = await db.items.count_documents(store_filter)
    customers_count = await db.customers.count_documents(store_filter)
    packs_count = await db.packs.count_documents(store_filter)
    
    logger.warning(f"🗑️  CLEANUP: Store {current_user.store_id} - Deleting {items_count} items, {customers_count} customers, {packs_count} packs")
    
    # Delete all items for this store
    items_result = await db.items.delete_many(store_filter)
    
    # Delete all customers for this store
    customers_result = await db.customers.delete_many(store_filter)
    
    # Delete all packs for this store (cascade: no items → no types → no packs)
    packs_result = await db.packs.delete_many(store_filter)
    
    logger.info(f"✅ CLEANUP COMPLETE: Store {current_user.store_id} - Deleted {items_result.deleted_count} items, {customers_result.deleted_count} customers, {packs_result.deleted_count} packs")
    
    return {
        "message": "Store data cleaned successfully",
        "store_id": current_user.store_id,
        "deleted": {
            "items": items_result.deleted_count,
            "customers": customers_result.deleted_count,
            "packs": packs_result.deleted_count
        },
        "before_count": {
            "items": items_count,
            "customers": customers_count,
            "packs": packs_count
        }
    }


@router.get("/admin/fiscal-data")
async def get_fiscal_data(current_user: CurrentUser = Depends(require_super_admin)):
    """Get platform fiscal data (super admin only)."""
    return await get_platform_fiscal_data()

@router.put("/admin/fiscal-data")
async def update_fiscal_data(
    data: PlatformFiscalDataUpdate,
    current_user: CurrentUser = Depends(require_super_admin)
):
    """Update platform fiscal data (super admin only)."""
    update_fields = {k: v for k, v in data.dict().items() if v is not None}
    if not update_fields:
        raise HTTPException(status_code=400, detail="No hay datos para actualizar")
    
    current = await get_platform_fiscal_data()
    current.update(update_fields)
    
    await db.platform_config.replace_one(
        {"_id": "fiscal_data"},
        {"_id": "fiscal_data", **current},
        upsert=True
    )

    # Sync branding to Stripe Account
    try:
        await _sync_branding_to_stripe(current)
    except Exception as e:
        logger.warning(f"Stripe branding sync failed: {e}")
    
    # Sync invoice prefix to all existing Stripe customers
    if data.invoice_prefix:
        try:
            prefix = data.invoice_prefix.upper().replace(" ", "")[:12]
            stores_with_customers = db.stores.find(
                {"stripe_customer_id": {"$exists": True, "$ne": None}},
                {"_id": 0, "stripe_customer_id": 1, "store_id": 1}
            )
            import stripe
            async for store in stores_with_customers:
                try:
                    stripe.Customer.modify(
                        store["stripe_customer_id"],
                        invoice_prefix=prefix
                    )
                except Exception:
                    pass
            logger.info(f"Invoice prefix '{prefix}' synced to Stripe customers")
        except Exception as e:
            logger.warning(f"Invoice prefix sync failed: {e}")

    return {k: v for k, v in current.items() if k != "_id"}


async def _sync_branding_to_stripe(fiscal_data: dict):
    """Sync branding settings (color, footer) to the Stripe platform account."""
    if not stripe_billing.init_stripe():
        return

    import stripe
    update_params = {}

    brand_color = fiscal_data.get("brand_color")
    if brand_color and brand_color.startswith("#"):
        update_params.setdefault("settings", {}).setdefault("branding", {})["primary_color"] = brand_color

    invoice_footer = fiscal_data.get("invoice_footer")
    if invoice_footer:
        update_params.setdefault("settings", {}).setdefault("invoices", {})["default_footer"] = invoice_footer

    invoice_logo_file_id = fiscal_data.get("invoice_logo_stripe_file_id")
    if invoice_logo_file_id:
        update_params.setdefault("settings", {}).setdefault("branding", {})["icon"] = invoice_logo_file_id

    if update_params:
        try:
            stripe.Account.modify(**update_params)
            logger.info(f"Stripe branding synced: {list(update_params.get('settings', {}).keys())}")
        except Exception as e:
            logger.error(f"Stripe Account.modify failed: {e}")
            raise


@router.post("/admin/fiscal-data/upload-logo")
async def upload_invoice_logo(
    logo: UploadFile = File(...),
    current_user: CurrentUser = Depends(require_super_admin)
):
    """Upload invoice logo, store it, and upload to Stripe Files API."""
    if not logo.content_type or not logo.content_type.startswith("image/"):
        raise HTTPException(status_code=400, detail="Solo se permiten imagenes (JPG/PNG)")

    import base64
    content = await logo.read()
    if len(content) > 2 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="La imagen no puede superar 2MB")

    # Store as base64 in DB for display
    b64 = base64.b64encode(content).decode("utf-8")
    data_uri = f"data:{logo.content_type};base64,{b64}"

    # Upload to Stripe Files API
    stripe_file_id = None
    if stripe_billing.init_stripe():
        import stripe
        import io
        try:
            stripe_file = stripe.File.create(
                purpose="business_icon",
                file=io.BytesIO(content),
                file_name=logo.filename or "logo.png",
            )
            stripe_file_id = stripe_file.id
            logger.info(f"Logo uploaded to Stripe: {stripe_file_id}")

            # Update Stripe account branding icon
            try:
                stripe.Account.modify(settings={"branding": {"icon": stripe_file_id}})
            except Exception as e:
                logger.warning(f"Stripe Account.modify icon failed: {e}")
        except Exception as e:
            logger.warning(f"Stripe File upload failed: {e}")

    # Save in platform_config
    update_fields = {"invoice_logo": data_uri}
    if stripe_file_id:
        update_fields["invoice_logo_stripe_file_id"] = stripe_file_id

    current = await get_platform_fiscal_data()
    current.update(update_fields)
    await db.platform_config.replace_one(
        {"_id": "fiscal_data"},
        {"_id": "fiscal_data", **current},
        upsert=True
    )

    return {"success": True, "logo_url": data_uri, "stripe_file_id": stripe_file_id}



@router.get("/admin/email-templates")
async def get_email_templates(current_user: CurrentUser = Depends(require_super_admin)):
    """Get all email templates (super admin only)."""
    templates = await email_service.get_all_templates(db)
    return {"templates": templates}

@router.get("/admin/email-templates/{alias}")
async def get_email_template(alias: str, current_user: CurrentUser = Depends(require_super_admin)):
    """Get a single email template by alias."""
    tpl = await email_service.get_template(db, alias)
    if not tpl:
        raise HTTPException(status_code=404, detail="Template no encontrada")
    return tpl

@router.put("/admin/email-templates/{alias}")
async def update_email_template(alias: str, data: EmailTemplateUpdate, current_user: CurrentUser = Depends(require_super_admin)):
    """Update an email template's subject and body."""
    success = await email_service.update_template(db, alias, data.subject, data.body, data.active)
    if not success:
        raise HTTPException(status_code=404, detail="Template no encontrada")
    return {"success": True, "message": "Template actualizada"}

@router.post("/admin/email-templates/{alias}/test")
async def test_email_template(alias: str, data: EmailTestRequest, current_user: CurrentUser = Depends(require_super_admin)):
    """Send a test email using sample data."""
    result = await email_service.send_test_email(db, alias, data.recipient_email)
    if not result.get("success"):
        raise HTTPException(status_code=500, detail=result.get("error", "Error al enviar"))
    return result

@router.get("/admin/email-logs")
async def get_email_logs(current_user: CurrentUser = Depends(require_super_admin), limit: int = 50):
    """Get recent email send logs."""
    logs = []
    async for log in db.email_logs.find({}, {"_id": 0}).sort("sent_at", -1).limit(limit):
        logs.append(log)
    return {"logs": logs}


@router.post("/admin/email-logs/{log_id}/resend")
async def resend_email_log(log_id: str, current_user: CurrentUser = Depends(require_super_admin)):
    """Re-send an email from the log using the same template, recipient and original data model."""
    log = await db.email_logs.find_one({"log_id": log_id}, {"_id": 0})
    if not log:
        raise HTTPException(status_code=404, detail="Registro de email no encontrado")

    template_alias = log.get("template_alias")
    recipient = log.get("recipient")
    data_model = log.get("data_model") or {}

    if not template_alias or not recipient:
        raise HTTPException(status_code=400, detail="El registro no tiene suficiente información para reenviar")

    result = await email_service.send_email(db, template_alias, recipient, data_model)

    if result.get("success"):
        return {"success": True, "message": f"Email reenviado correctamente a {recipient}"}
    else:
        raise HTTPException(status_code=500, detail=f"Error al reenviar: {result.get('error', 'desconocido')}")


@router.post("/admin/send-trial-reminders")
async def send_trial_reminders(current_user: CurrentUser = Depends(require_super_admin)):
    """Manually trigger trial ending reminder emails (super admin only)."""
    result = await email_service.check_and_send_trial_reminders(db)
    return result


@router.post("/admin/trigger-retention-cron")
async def trigger_retention_cron(current_user: CurrentUser = Depends(require_super_admin)):
    """Manually trigger the 60-day data-retention cron (super admin only)."""
    try:
        result = await email_service.run_data_retention_cron(db)
        return {"success": True, "result": result}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/admin/retention-audit-log")
async def get_retention_audit_log(current_user: CurrentUser = Depends(require_super_admin)):
    """Return deletion audit log entries (super admin only)."""
    logs = await db.deletion_audit_log.find({}, {"_id": 0}).sort("deleted_at", -1).to_list(500)
    return {"logs": logs}


@router.post("/admin/email-templates/{alias}/upload-logo")
async def upload_template_logo(
    alias: str,
    logo: UploadFile = File(...),
    current_user: CurrentUser = Depends(require_super_admin)
):
    """Upload a header logo for an email template."""
    if not logo.content_type or not logo.content_type.startswith("image/"):
        raise HTTPException(status_code=400, detail="Solo se permiten imagenes (JPG/PNG)")

    import base64
    content = await logo.read()
    if len(content) > 2 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="La imagen no puede superar 2MB")

    b64 = base64.b64encode(content).decode("utf-8")
    data_uri = f"data:{logo.content_type};base64,{b64}"

    result = await db.email_templates.update_one(
        {"alias": alias},
        {"$set": {"header_logo": data_uri, "updated_at": datetime.now(timezone.utc).isoformat()}}
    )
    if result.matched_count == 0:
        raise HTTPException(status_code=404, detail="Template no encontrada")

    return {"success": True, "logo_url": data_uri}





@router.get("/stores", response_model=List[StoreResponse])
async def get_all_stores(current_user: CurrentUser = Depends(require_super_admin)):
    """
    Get all stores with updated plan limits - SUPER_ADMIN only
    Returns stores with current plan limits from DB (not historical settings)
    """
    stores = await db.stores.find({}, {"_id": 0}).to_list(1000)
    
    # Get current plan limits (merge defaults + customs)
    plans_dict = {}
    for plan_type, limits in PLAN_LIMITS.items():
        plans_dict[plan_type] = {
            "plan_type": plan_type,
            **limits
        }
    
    # Override with custom plans from DB
    custom_plans = await db.plans.find({}, {"_id": 0}).to_list(10)
    for custom_plan in custom_plans:
        plan_type = custom_plan.get("plan_type")
        if plan_type in plans_dict:
            plans_dict[plan_type].update(custom_plan)
    
    # Update each store with current plan limits
    for store in stores:
        # Check both "plan" and "plan_type" fields — public registration uses plan_type, admin uses plan
        plan_type = store.get("plan") or store.get("plan_type", "trial")
        if plan_type not in plans_dict:
            plan_type = "trial"
        current_limits = plans_dict[plan_type]
        # Update settings with current plan limits (always from plan definition, not stored settings)
        if "settings" not in store:
            store["settings"] = {}
        store["settings"]["max_items"] = current_limits["max_items"]
        store["settings"]["max_customers"] = current_limits["max_customers"]
        store["settings"]["max_users"] = current_limits["max_users"]
    
    return stores

@router.post("/stores", response_model=StoreResponse)
async def create_store(store: StoreCreate, current_user: CurrentUser = Depends(require_super_admin)):
    """Create new store - SUPER_ADMIN only
    Automatically creates an admin user for the new store
    """
    # Get next store_id
    last_store = await db.stores.find_one(sort=[("store_id", -1)])
    next_id = (last_store.get("store_id", 0) + 1) if last_store else 2
    
    # Always use plan limits from PLAN_LIMITS, never the form values
    # This prevents incorrect limits from being stored (e.g. trial store getting basic limits)
    selected_plan = store.plan or "trial"
    plan_limits = PLAN_LIMITS.get(selected_plan, PLAN_LIMITS["trial"])

    # For trial stores: add trial metadata
    trial_start = datetime.now(timezone.utc).isoformat() if selected_plan == "trial" else None

    store_doc = {
        "store_id": next_id,
        "name": store.name,
        "status": "active",
        "plan": selected_plan,
        "plan_type": selected_plan,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "settings": {
            "max_users": plan_limits["max_users"],
            "max_items": plan_limits["max_items"],
            "max_customers": plan_limits["max_customers"],
            "auto_print_ticket": True,  # Impresión automática al finalizar alquiler
            "quick_scan_mode": True      # Modo pistola de códigos/lectura rápida
        },
        "contact": {
            "email": store.contact_email or "",
            "phone": store.contact_phone or "",
            "address": store.address or ""
        }
    }
    
    await db.stores.insert_one(store_doc)
    
    # ============ AUTO-CREATE ADMIN USER FOR NEW STORE ============
    import unicodedata
    import bcrypt as bcrypt_mod

    # Use contact_email as username if provided; otherwise auto-generate from store name
    if store.contact_email and "@" in store.contact_email:
        username = store.contact_email.lower().strip()
    else:
        def _to_ascii_slug(text: str) -> str:
            nfkd = unicodedata.normalize('NFKD', text)
            ascii_str = nfkd.encode('ascii', 'ignore').decode('ascii')
            return re.sub(r'[\s\-]+', '_', ascii_str).lower()
        username = f"{_to_ascii_slug(store.name)}_admin"

    default_password = "admin123"  # User should change this after first login
    
    # Check if username already exists
    existing_user = await db.users.find_one({"username": username})
    if not existing_user:
        user_id = str(uuid.uuid4())
        hashed_pw = bcrypt_mod.hashpw(default_password.encode('utf-8'), bcrypt_mod.gensalt()).decode('utf-8')
        
        admin_user = {
            "id": user_id,
            "username": username,
            "password": hashed_pw,
            "role": "admin",
            "store_id": next_id,
            "created_at": datetime.now(timezone.utc).isoformat()
        }
        
        await db.users.insert_one(admin_user)
    
    # Always include credentials in response so super admin can share them
    store_doc["admin_credentials"] = {
        "username": username,
        "password": default_password,
        "message": "IMPORTANTE: Cambia la contraseña después del primer login"
    }
    # ============================================================
    
    return store_doc

@router.get("/stores/{store_id}", response_model=StoreResponse)
async def get_store(store_id: int, current_user: CurrentUser = Depends(require_super_admin)):
    """Get specific store - SUPER_ADMIN only"""
    store = await db.stores.find_one({"store_id": store_id}, {"_id": 0})
    if not store:
        raise HTTPException(status_code=404, detail="Store not found")
    return store

@router.put("/stores/{store_id}")
async def update_store(store_id: int, updates: StoreUpdate, current_user: CurrentUser = Depends(require_super_admin)):
    """Update store - SUPER_ADMIN only"""
    update_dict = {}
    unset_dict = {}
    
    # Basic fields
    if updates.name is not None:
        update_dict["name"] = updates.name
    if updates.status is not None:
        update_dict["status"] = updates.status
    if updates.plan is not None:
        plan_key = updates.plan
        update_dict["plan"] = plan_key
        # Always keep plan_type in sync — this is what /api/plan/status reads
        update_dict["plan_type"] = plan_key
        # If moving to a paid plan, clean up all trial state and register manual billing cycle
        if plan_key != "trial":
            now_utc = datetime.now(timezone.utc)
            period_end = (now_utc + timedelta(days=365)).isoformat()
            update_dict["status"] = "active"
            update_dict["subscription_origin"] = "manual"
            update_dict["subscription_cancel_at_period_end"] = False
            update_dict["subscription_ends_at"] = period_end
            update_dict["plan_expires_at"] = period_end
            update_dict["plan_activated_at"] = now_utc.isoformat()
            unset_dict["trial_start_date"] = ""
            unset_dict["trial_cancelled"] = ""
            unset_dict["trial_cancelled_at"] = ""
            # Apply plan limits automatically
            plan_info = PLAN_LIMITS.get(plan_key, {})
            if plan_info:
                update_dict["settings.max_items"] = plan_info.get("max_items", 999999)
                update_dict["settings.max_customers"] = plan_info.get("max_customers", 999999)
                update_dict["settings.max_users"] = plan_info.get("max_users", 5)
            # Record manual payment in income panel
            import uuid as _uuid
            store_doc = await db.stores.find_one({"store_id": store_id}, {"name": 1, "_id": 0})
            store_name = store_doc.get("name", f"Tienda {store_id}") if store_doc else f"Tienda {store_id}"
            plan_price = plan_info.get("price", 0) if plan_info else 0
            iva_amount = round(plan_price * 21 / 100, 2)
            await db.payments.insert_one({
                "id": str(_uuid.uuid4()),
                "store_id": store_id,
                "store_name": store_name,
                "date": now_utc.isoformat(),
                "created_at": now_utc.isoformat(),
                "plan": plan_key,
                "plan_name": plan_info.get("name", plan_key.capitalize()) if plan_info else plan_key.capitalize(),
                "amount": plan_price,
                "iva_rate": 21,
                "iva_amount": iva_amount,
                "total_with_iva": round(plan_price + iva_amount, 2),
                "status": "paid",
                "type": "manual",
                "invoice_number": f"MANUAL-{now_utc.year}-{store_id:04d}",
                "subscription_ends_at": period_end,
            })
        else:
            # Reverting to trial
            update_dict["subscription_origin"] = ""
            update_dict["subscription_ends_at"] = ""
            update_dict["plan_expires_at"] = ""
    if updates.company_logo is not None:
        update_dict["company_logo"] = updates.company_logo
    if updates.ticket_footer is not None:
        update_dict["ticket_footer"] = updates.ticket_footer
    
    # Contact info
    if any([updates.contact_email is not None, updates.contact_phone is not None, updates.address is not None]):
        # Get existing contact first
        store = await db.stores.find_one({"store_id": store_id})
        contact = store.get("contact", {})
        
        if updates.contact_email is not None:
            contact["email"] = updates.contact_email
        if updates.contact_phone is not None:
            contact["phone"] = updates.contact_phone
        if updates.address is not None:
            contact["address"] = updates.address
        
        update_dict["contact"] = contact
    
    # Settings/limits
    if any([updates.max_users is not None, updates.max_items is not None, updates.max_customers is not None]):
        if updates.max_users is not None:
            update_dict["settings.max_users"] = updates.max_users
        if updates.max_items is not None:
            update_dict["settings.max_items"] = updates.max_items
        if updates.max_customers is not None:
            update_dict["settings.max_customers"] = updates.max_customers
    
    if update_dict or unset_dict:
        mongo_op = {}
        if update_dict:
            mongo_op["$set"] = update_dict
        if unset_dict:
            mongo_op["$unset"] = unset_dict
        await db.stores.update_one({"store_id": store_id}, mongo_op)

    # Send welcome email when Super Admin manually activates a paid plan
    new_plan = update_dict.get("plan_type")
    if new_plan and new_plan != "trial":
        try:
            store = await db.stores.find_one({"store_id": store_id})
            admin_user = await db.users.find_one(
                {"store_id": store_id, "role": {"$in": ["admin", "super_admin"]}},
                {"_id": 0, "username": 1, "email": 1}
            )
            if admin_user and admin_user.get("username"):
                plan_info = PLAN_LIMITS.get(new_plan, {})
                await email_service.send_email(db, "plan_purchased", admin_user["username"], {
                    "shop_name": store.get("name", "") if store else "",
                    "plan_name": plan_info.get("name", new_plan.capitalize()),
                    "amount_paid": "—",
                    "next_billing_date": "Según acuerdo",
                    "login_url": os.environ.get("FRONTEND_URL", "https://skiflowrental.com"),
                })
                logger.info(f"plan_purchased email sent to {admin_user['username']} for store {store_id} (manual activation)")
        except Exception as email_err:
            logger.warning(f"Could not send plan_purchased email (manual): {email_err}")

    return {"message": "Store updated successfully"}

@router.delete("/stores/{store_id}")
async def delete_store(store_id: int, current_user: CurrentUser = Depends(require_super_admin)):
    """Delete a store - SUPER_ADMIN only
    
    WARNING: This will:
    1. Delete the store record
    2. Delete all users associated with the store
    3. Optionally delete all store data (customers, items, rentals)
    
    Use with caution!
    """
    # Check if store exists
    store = await db.stores.find_one({"store_id": store_id})
    if not store:
        raise HTTPException(status_code=404, detail="Store not found")
    
    # Protect system/master tenant — cannot be deleted under any circumstance
    if store.get("is_system_store"):
        raise HTTPException(
            status_code=403,
            detail="Esta es la tienda espejo del sistema y no puede ser eliminada."
        )
    
    # Delete all users associated with this store
    users_result = await db.users.delete_many({"store_id": store_id})
    
    # Delete the store
    await db.stores.delete_one({"store_id": store_id})
    
    # Optional: Delete all store data (customers, items, rentals, etc.)
    # For now, we'll just delete the store and users
    # The data will remain but won't be accessible
    
    return {
        "message": f"Store {store_id} deleted successfully",
        "deleted_users": users_result.deleted_count,
        "store_name": store.get("name"),
        "warning": "Store data (customers, items, rentals) still exists in database but is inaccessible"
    }

@router.post("/stores/{store_id}/impersonate")
async def impersonate_store(store_id: int, current_user: CurrentUser = Depends(require_super_admin)):
    """Impersonate a store - SUPER_ADMIN only - Access as that store's admin"""
    # Verify the store exists
    store = await db.stores.find_one({"store_id": store_id})
    if not store:
        raise HTTPException(status_code=404, detail="Store not found")
    
    # Find any admin or super_admin user of that store
    admin_user = await db.users.find_one({"store_id": store_id, "role": {"$in": ["admin", "super_admin"]}})
    
    if not admin_user:
        # No admin found - impersonate as current super_admin with target store_id
        token = create_token(
            current_user.user_id,
            current_user.username,
            "admin",
            store_id
        )
        return {
            "access_token": token,
            "message": f"Impersonating store {store_id} as {current_user.username}"
        }
    
    # Create token for that user with the target store_id
    token = create_token(
        admin_user["id"],
        admin_user["username"],
        "admin",
        store_id
    )
    
    return {
        "access_token": token,
        "message": f"Impersonating store {store_id} as {admin_user['username']}"
    }

@router.get("/stores/{store_id}/stats")
async def get_store_stats(store_id: int, current_user: CurrentUser = Depends(require_super_admin)):
    """Get store statistics - SUPER_ADMIN only"""
    customers = await db.customers.count_documents({"store_id": store_id})
    items = await db.items.count_documents({"store_id": store_id, "status": {"$ne": "deleted"}})
    rentals = await db.rentals.count_documents({"store_id": store_id})
    users = await db.users.count_documents({"store_id": store_id})
    
    return {
        "store_id": store_id,
        "customers": customers,
        "items": items,
        "rentals": rentals,
        "users": users
    }



# ==================== PLANS MANAGEMENT ENDPOINTS ====================


@router.get("/plans")
async def get_all_plans(current_user: CurrentUser = Depends(get_current_user)):
    """
    Get all available plans with their limits and pricing.
    Always returns all 4 plans (trial, basic, pro, enterprise).
    Merges default PLAN_LIMITS with custom plans from DB if they exist.
    """
    # Start with default plans
    plans_dict = {}
    for plan_type, limits in PLAN_LIMITS.items():
        plans_dict[plan_type] = {
            "plan_type": plan_type,
            **limits
        }
    
    # Get custom plans from database and merge/override defaults
    custom_plans = await db.plans.find({}, {"_id": 0}).to_list(10)
    
    has_custom = False
    if custom_plans:
        has_custom = True
        for custom_plan in custom_plans:
            plan_type = custom_plan.get("plan_type")
            if plan_type in plans_dict:
                # Merge custom plan with default (custom overrides default)
                plans_dict[plan_type].update(custom_plan)
    
    return {
        "plans": plans_dict,
        "source": "mixed" if has_custom else "default",
        "customized_plans": [p.get("plan_type") for p in custom_plans] if custom_plans else []
    }

@router.put("/plans/{plan_type}")
async def update_plan(
    plan_type: str,
    updates: PlanUpdate,
    current_user: CurrentUser = Depends(require_super_admin)
):
    """
    Update a plan's configuration - SUPER_ADMIN ONLY
    Creates or updates a plan in the database.
    """
    # Validate plan_type
    if plan_type not in PLAN_LIMITS:
        raise HTTPException(
            status_code=400,
            detail=f"Plan inválido. Planes disponibles: {', '.join(PLAN_LIMITS.keys())}"
        )
    
    # Get current plan (from DB or defaults)
    existing_plan = await db.plans.find_one({"plan_type": plan_type})
    
    if existing_plan:
        # Update existing custom plan
        update_dict = {k: v for k, v in updates.model_dump().items() if v is not None}
        
        if update_dict:
            await db.plans.update_one(
                {"plan_type": plan_type},
                {"$set": update_dict}
            )
    else:
        # Create new custom plan based on defaults
        default_plan = PLAN_LIMITS[plan_type].copy()
        update_dict = {k: v for k, v in updates.model_dump().items() if v is not None}
        
        new_plan = {
            "plan_type": plan_type,
            **default_plan,
            **update_dict,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "updated_at": datetime.now(timezone.utc).isoformat()
        }
        
        await db.plans.insert_one(new_plan)
    
    # Return updated plan
    updated_plan = await db.plans.find_one({"plan_type": plan_type}, {"_id": 0})
    if not updated_plan:
        # If still not in DB, return the default with updates applied
        updated_plan = {
            "plan_type": plan_type,
            **PLAN_LIMITS[plan_type],
            **{k: v for k, v in updates.model_dump().items() if v is not None}
        }
    
    return updated_plan

@router.post("/plans/{plan_type}/reset")
async def reset_plan_to_default(
    plan_type: str,
    current_user: CurrentUser = Depends(require_super_admin)
):
    """
    Reset a plan to its default configuration - SUPER_ADMIN ONLY
    Deletes the custom plan from DB, reverting to PLAN_LIMITS.
    """
    if plan_type not in PLAN_LIMITS:
        raise HTTPException(status_code=400, detail="Plan inválido")
    
    result = await db.plans.delete_one({"plan_type": plan_type})
    
    return {
        "message": f"Plan '{plan_type}' restaurado a valores por defecto",
        "deleted": result.deleted_count > 0,
        "default_plan": {
            "plan_type": plan_type,
            **PLAN_LIMITS[plan_type]
        }
    }



@router.get("/team/members")
async def get_team_members(current_user: CurrentUser = Depends(get_current_user)):
    """Get all team members of the current store - ADMIN and STAFF can view"""
    store_filter = current_user.get_store_filter()
    
    # Get all users from this store
    users = await db.users.find(store_filter, {"_id": 0, "hashed_password": 0}).to_list(100)
    
    return [{
        "id": u["id"],
        "username": u["username"],
        "email": u.get("email", ""),
        "role": u.get("role", "staff"),
        "store_id": u.get("store_id"),
        "created_at": u.get("created_at", ""),
        "is_active": u.get("is_active", True)
    } for u in users]

@router.post("/team/members")
async def create_team_member(
    member: UserCreate,
    current_user: CurrentUser = Depends(require_admin)
):
    """Create new team member (STAFF) - ADMIN ONLY. Respects plan limits."""
    
    # PLAN LIMIT VALIDATION
    await check_plan_limit(current_user, 'users')
    
    store_filter = current_user.get_store_filter()
    
    # SECURITY: Check if username already exists globally
    existing_user = await db.users.find_one({"username": member.username})
    if existing_user:
        raise HTTPException(status_code=400, detail="El nombre de usuario ya existe")
    
    # SECURITY: STAFF cannot create admin users
    if member.role not in ["staff", "employee"]:
        if current_user.role != "super_admin":
            raise HTTPException(status_code=403, detail="Solo puedes crear usuarios tipo 'staff'")
    
    # Create user
    from passlib.context import CryptContext
    pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
    
    user_doc = {
        "id": str(uuid.uuid4()),
        "username": member.username,
        "email": member.username,  # Use username as email by default
        "hashed_password": pwd_context.hash(member.password),
        "role": "staff",  # Force staff role for team members
        "store_id": current_user.store_id,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "created_by": current_user.user_id,
        "is_active": True
    }
    
    await db.users.insert_one(user_doc)
    
    return {
        "id": user_doc["id"],
        "username": user_doc["username"],
        "email": user_doc["email"],
        "role": user_doc["role"],
        "store_id": user_doc["store_id"],
        "created_at": user_doc["created_at"]
    }

@router.put("/team/members/{user_id}")
async def update_team_member(
    user_id: str,
    updates: dict,
    current_user: CurrentUser = Depends(require_admin)
):
    """
    Update team member - ADMIN ONLY
    Can update username, email, is_active, and optionally password
    """
    
    store_filter = current_user.get_store_filter()
    
    # SECURITY: Can only update users from same store
    user = await db.users.find_one({**store_filter, "id": user_id})
    if not user:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")
    
    # SECURITY: Cannot modify super_admin unless you are super_admin
    if user.get("role") == "super_admin" and current_user.role != "super_admin":
        # Allow super_admin to edit their own profile
        if user_id != current_user.user_id:
            raise HTTPException(status_code=403, detail="No puedes modificar al super admin")
    
    if "role" in updates and updates["role"] not in ["staff", "employee"]:
        if current_user.role != "super_admin":
            raise HTTPException(status_code=403, detail="No puedes cambiar roles a admin")
    
    # Update allowed fields
    allowed_fields = ["username", "email", "is_active"]
    update_data = {k: v for k, v in updates.items() if k in allowed_fields}
    
    # Handle password update if provided
    if "password" in updates and updates["password"]:
        password = updates["password"].strip()
        if len(password) < 6:
            raise HTTPException(status_code=400, detail="La contraseña debe tener al menos 6 caracteres")
        update_data["password"] = hash_password(password)
    
    if update_data:
        await db.users.update_one(
            {**store_filter, "id": user_id},
            {"$set": update_data}
        )
    
    updated_user = await db.users.find_one({**store_filter, "id": user_id}, {"_id": 0, "hashed_password": 0, "password": 0})
    return updated_user

@router.put("/team/members/{user_id}/reset-password")
async def reset_user_password(
    user_id: str,
    request: ResetPasswordRequest,
    current_user: CurrentUser = Depends(require_admin)
):
    """
    Reset user password - ADMIN ONLY
    Admins can reset passwords for users in their store
    """
    
    store_filter = current_user.get_store_filter()
    
    # Validate new password length
    if len(request.new_password) < 6:
        raise HTTPException(status_code=400, detail="La contraseña debe tener al menos 6 caracteres")
    
    # SECURITY: Can only reset passwords for users from same store
    user = await db.users.find_one({**store_filter, "id": user_id})
    if not user:
        raise HTTPException(status_code=404, detail="Usuario no encontrado en tu tienda")
    
    # SECURITY: Cannot reset super_admin password unless you are super_admin
    if user.get("role") == "super_admin" and current_user.role != "super_admin":
        raise HTTPException(status_code=403, detail="No puedes cambiar la contraseña del super admin")
    
    # Hash the new password
    new_password_hash = hash_password(request.new_password)
    
    # Update password (remove old hashed_password field if exists)
    await db.users.update_one(
        {**store_filter, "id": user_id},
        {
            "$set": {"password": new_password_hash},
            "$unset": {"hashed_password": ""}
        }
    )
    
    return {
        "message": "Contraseña actualizada correctamente",
        "username": user.get("username")
    }

@router.delete("/team/members/{user_id}")
async def delete_team_member(
    user_id: str,
    current_user: CurrentUser = Depends(require_admin)
):
    """Delete team member - ADMIN ONLY. Cannot delete yourself or other admins."""
    
    store_filter = current_user.get_store_filter()
    
    # SECURITY: Cannot delete yourself
    if user_id == current_user.user_id:
        raise HTTPException(status_code=400, detail="No puedes eliminarte a ti mismo")
    
    # SECURITY: Can only delete users from same store
    user = await db.users.find_one({**store_filter, "id": user_id})
    if not user:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")
    
    # SECURITY: Cannot delete admin or super_admin
    if user.get("role") in ["admin", "super_admin"]:
        raise HTTPException(status_code=403, detail="No puedes eliminar a un administrador")
    
    result = await db.users.delete_one({**store_filter, "id": user_id})
    
    if result.deleted_count == 0:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")
    
    return {"message": "Usuario eliminado correctamente"}

@router.get("/team/count")
async def get_team_count(current_user: CurrentUser = Depends(get_current_user)):
    """Get current team member count for limit validation"""
    store_filter = current_user.get_store_filter()
    
    # Get plan info for limits
    store = await db.stores.find_one({"store_id": current_user.store_id})
    if not store:
        raise HTTPException(status_code=404, detail="Tienda no encontrada")
    
    plan_info = get_plan_limits(store)
    max_users = plan_info["max_users"]
    
    # Count all users (admin + staff)
    total_count = await db.users.count_documents(store_filter)
    
    # Count by role
    admin_count = await db.users.count_documents({**store_filter, "role": "admin"})
    staff_count = await db.users.count_documents({**store_filter, "role": {"$in": ["staff", "employee"]}})
    
    return {
        "total": total_count,
        "admin": admin_count,
        "staff": staff_count,
        "max_users": max_users,
        "max_staff": max_users - 1 if max_users != 999 else 999,  # Reserve 1 for admin
        "can_add_more": total_count < max_users,
        "plan_name": plan_info["name"]
    }


@router.get("/help/videos", response_model=List[VideoTutorial])
async def get_video_tutorials(current_user: CurrentUser = Depends(get_current_user)):
    """Get all active video tutorials - GLOBAL CONTENT (visible for all stores)"""
    # GLOBAL: No filter by store_id - all stores see the same help content
    videos = await db.video_tutorials.find(
        {"active": True}, 
        {"_id": 0}
    ).sort("order", 1).to_list(100)
    return [VideoTutorial(**v) for v in videos]

@router.get("/help/videos/all", response_model=List[VideoTutorial])
async def get_all_video_tutorials(current_user: CurrentUser = Depends(require_super_admin)):
    """Get all video tutorials (including inactive) - SUPER ADMIN ONLY"""
    # GLOBAL: No filter by store_id
    videos = await db.video_tutorials.find(
        {}, 
        {"_id": 0}
    ).sort("order", 1).to_list(100)
    return [VideoTutorial(**v) for v in videos]

@router.post("/help/videos", response_model=VideoTutorial)
async def create_video_tutorial(
    video: VideoTutorialCreate,
    current_user: CurrentUser = Depends(require_super_admin)
):
    """Create new video tutorial - SUPER ADMIN ONLY (GLOBAL CONTENT)"""
    video_doc = {
        "id": str(uuid.uuid4()),
        "store_id": None,  # GLOBAL: No store_id - visible for all stores
        "created_at": datetime.now(timezone.utc).isoformat(),
        **video.model_dump()
    }
    await db.video_tutorials.insert_one(video_doc)
    return VideoTutorial(**video_doc)

@router.put("/help/videos/{video_id}", response_model=VideoTutorial)
async def update_video_tutorial(
    video_id: str,
    video: VideoTutorialCreate,
    current_user: CurrentUser = Depends(require_super_admin)
):
    """Update video tutorial - SUPER ADMIN ONLY"""
    # GLOBAL: No filter by store_id
    update_data = video.model_dump()
    result = await db.video_tutorials.update_one(
        {"id": video_id},
        {"$set": update_data}
    )
    
    if result.matched_count == 0:
        raise HTTPException(status_code=404, detail="Video no encontrado")
    
    updated = await db.video_tutorials.find_one({"id": video_id}, {"_id": 0})
    return VideoTutorial(**updated)

@router.delete("/help/videos/{video_id}")
async def delete_video_tutorial(
    video_id: str,
    current_user: CurrentUser = Depends(require_super_admin)
):
    """Delete video tutorial - SUPER ADMIN ONLY"""
    # GLOBAL: No filter by store_id
    result = await db.video_tutorials.delete_one({"id": video_id})
    
    if result.deleted_count == 0:
        raise HTTPException(status_code=404, detail="Video no encontrado")
    
    return {"message": "Video eliminado correctamente"}

# FAQ ENDPOINTS
async def get_video_tutorials(current_user: CurrentUser = Depends(get_current_user)):
    """Get all active video tutorials - GLOBAL CONTENT (visible for all stores)"""
    # GLOBAL: No filter by store_id - all stores see the same help content
    videos = await db.video_tutorials.find(
        {"active": True}, 
        {"_id": 0}
    ).sort("order", 1).to_list(100)
    return [VideoTutorial(**v) for v in videos]

@router.get("/help/videos/all", response_model=List[VideoTutorial])
async def get_all_video_tutorials(current_user: CurrentUser = Depends(require_super_admin)):
    """Get all video tutorials (including inactive) - SUPER ADMIN ONLY"""
    # GLOBAL: No filter by store_id
    videos = await db.video_tutorials.find(
        {}, 
        {"_id": 0}
    ).sort("order", 1).to_list(100)
    return [VideoTutorial(**v) for v in videos]

@router.post("/help/videos", response_model=VideoTutorial)
async def create_video_tutorial(
    video: VideoTutorialCreate,
    current_user: CurrentUser = Depends(require_super_admin)
):
    """Create new video tutorial - SUPER ADMIN ONLY (GLOBAL CONTENT)"""
    video_doc = {
        "id": str(uuid.uuid4()),
        "store_id": None,  # GLOBAL: No store_id - visible for all stores
        "created_at": datetime.now(timezone.utc).isoformat(),
        **video.model_dump()
    }
    await db.video_tutorials.insert_one(video_doc)
    return VideoTutorial(**video_doc)

@router.put("/help/videos/{video_id}", response_model=VideoTutorial)
async def update_video_tutorial(
    video_id: str,
    video: VideoTutorialCreate,
    current_user: CurrentUser = Depends(require_super_admin)
):
    """Update video tutorial - SUPER ADMIN ONLY"""
    # GLOBAL: No filter by store_id
    update_data = video.model_dump()
    result = await db.video_tutorials.update_one(
        {"id": video_id},
        {"$set": update_data}
    )
    
    if result.matched_count == 0:
        raise HTTPException(status_code=404, detail="Video no encontrado")
    
    updated = await db.video_tutorials.find_one({"id": video_id}, {"_id": 0})
    return VideoTutorial(**updated)

@router.delete("/help/videos/{video_id}")
async def delete_video_tutorial(
    video_id: str,
    current_user: CurrentUser = Depends(require_super_admin)
):
    """Delete video tutorial - SUPER ADMIN ONLY"""
    # GLOBAL: No filter by store_id
    result = await db.video_tutorials.delete_one({"id": video_id})
    
    if result.deleted_count == 0:
        raise HTTPException(status_code=404, detail="Video no encontrado")
    
    return {"message": "Video eliminado correctamente"}

# FAQ ENDPOINTS

@router.get("/help/faqs", response_model=List[FAQ])
async def get_faqs(current_user: CurrentUser = Depends(get_current_user)):
    """Get all active FAQs - GLOBAL CONTENT (visible for all stores)"""
    # GLOBAL: No filter by store_id - all stores see the same help content
    faqs = await db.faqs.find(
        {"active": True}, 
        {"_id": 0}
    ).sort("order", 1).to_list(100)
    return [FAQ(**f) for f in faqs]

@router.get("/help/faqs/all", response_model=List[FAQ])
async def get_all_faqs(current_user: CurrentUser = Depends(require_super_admin)):
    """Get all FAQs (including inactive) - SUPER ADMIN ONLY"""
    # GLOBAL: No filter by store_id
    faqs = await db.faqs.find(
        {}, 
        {"_id": 0}
    ).sort("order", 1).to_list(100)
    return [FAQ(**f) for f in faqs]

@router.post("/help/faqs", response_model=FAQ)
async def create_faq(
    faq: FAQCreate,
    current_user: CurrentUser = Depends(require_super_admin)
):
    """Create new FAQ - SUPER ADMIN ONLY (GLOBAL CONTENT)"""
    faq_doc = {
        "id": str(uuid.uuid4()),
        "store_id": None,  # GLOBAL: No store_id - visible for all stores
        "created_at": datetime.now(timezone.utc).isoformat(),
        **faq.model_dump()
    }
    await db.faqs.insert_one(faq_doc)
    return FAQ(**faq_doc)

@router.put("/help/faqs/{faq_id}", response_model=FAQ)
async def update_faq(
    faq_id: str,
    faq: FAQCreate,
    current_user: CurrentUser = Depends(require_super_admin)
):
    """Update FAQ - SUPER ADMIN ONLY"""
    # GLOBAL: No filter by store_id
    update_data = faq.model_dump()
    result = await db.faqs.update_one(
        {"id": faq_id},
        {"$set": update_data}
    )
    
    if result.matched_count == 0:
        raise HTTPException(status_code=404, detail="FAQ no encontrado")
    
    updated = await db.faqs.find_one({"id": faq_id}, {"_id": 0})
    return FAQ(**updated)

@router.delete("/help/faqs/{faq_id}")
async def delete_faq(
    faq_id: str,
    current_user: CurrentUser = Depends(require_super_admin)
):
    """Delete FAQ - SUPER ADMIN ONLY"""
    # GLOBAL: No filter by store_id
    result = await db.faqs.delete_one({"id": faq_id})
    
    if result.deleted_count == 0:
        raise HTTPException(status_code=404, detail="FAQ no encontrado")
    
    return {"message": "FAQ eliminado correctamente"}


@router.get("/admin/payments")
async def get_admin_payments(current_user: CurrentUser = Depends(require_super_admin)):
    """Get all payments across all stores with monthly stats — SUPER ADMIN ONLY."""
    # Fetch all payments
    payments_cursor = db.payments.find({}, {"_id": 0}).sort("created_at", -1)
    payments = await payments_cursor.to_list(500)

    # Build store_id → name map
    store_ids = list({p.get("store_id") for p in payments if p.get("store_id")})
    stores_map = {}
    if store_ids:
        stores = await db.stores.find(
            {"store_id": {"$in": store_ids}}, {"store_id": 1, "name": 1, "_id": 0}
        ).to_list(100)
        stores_map = {s["store_id"]: s.get("name", "") for s in stores}

    # Enrich payments with store_name (use embedded store_name if available, fall back to stores_map)
    for p in payments:
        if not p.get("store_name"):
            p["store_name"] = stores_map.get(p.get("store_id"), f"Tienda {p.get('store_id','?')}")

    # Monthly stats aggregation
    monthly_stats = await db.payments.aggregate([
        {"$match": {"status": "paid"}},
        {"$addFields": {
            "month": {"$substr": [{"$ifNull": ["$date", "$created_at"]}, 0, 7]}
        }},
        {"$group": {
            "_id": "$month",
            "count": {"$sum": 1},
            "total_base": {"$sum": {"$ifNull": ["$amount", 0]}},
            "total_iva": {"$sum": {"$ifNull": ["$iva_amount", 0]}},
            "total_with_iva": {"$sum": {"$ifNull": ["$total_with_iva", {"$ifNull": ["$amount", 0]}]}},
        }},
        {"$sort": {"_id": -1}},
    ]).to_list(24)

    # Summary
    total_revenue = sum(p.get("amount", 0) for p in payments if p.get("status") == "paid")
    total_iva = sum(p.get("iva_amount", 0) for p in payments if p.get("status") == "paid")

    return {
        "payments": payments,
        "monthly_stats": monthly_stats,
        "summary": {
            "total_payments": len([p for p in payments if p.get("status") == "paid"]),
            "total_revenue": total_revenue,
            "total_iva": total_iva,
            "total_with_iva": total_revenue + total_iva,
        },
    }
