from fastapi import APIRouter, HTTPException, Depends, Request, Query
from fastapi.responses import FileResponse
from database import db
from models import (
    PlanStatusResponse, PlanSelectionRequest,
    CreateCheckoutRequest, PlanChangeRequest, PlanChangeCalculation,
    SubscriptionCheckoutRequest, SubscriptionUpgradeRequest,
    BillingDataUpdate, PaymentRecord
)
from helpers import PLAN_LIMITS, get_plan_limits, get_platform_fiscal_data
from multitenant import get_current_user, CurrentUser, require_admin
from emergentintegrations.payments.stripe.checkout import (
    StripeCheckout, CheckoutSessionResponse, CheckoutStatusResponse, CheckoutSessionRequest
)
import stripe_billing
from stripe_billing import init_stripe
import email_service
import uuid
import os
import logging
from datetime import datetime, timezone, timedelta
from typing import Optional, List
from pathlib import Path

# PDF Generation
from reportlab.lib.pagesizes import A4
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer, Image
from reportlab.lib.units import cm, mm

router = APIRouter(prefix="/api")
logger = logging.getLogger(__name__)

@router.get("/plan/status", response_model=PlanStatusResponse)
async def get_plan_status(current_user: CurrentUser = Depends(get_current_user)):
    """
    Get current plan status including trial information.
    Returns remaining trial days and current usage.
    """
    # SUPER_ADMIN BYPASS: Always return active status
    if current_user.role == "super_admin":
        return PlanStatusResponse(
            plan_type="enterprise",
            plan_name="Admin Master (Bypass)",
            is_trial=False,
            trial_days_remaining=0,
            trial_expired=False,
            current_items=0,
            current_customers=0,
            current_users=0,
            max_items=999999,
            max_customers=999999,
            max_users=999,
            price=0
        )
    
    store = await db.stores.find_one({"store_id": current_user.store_id})
    if not store:
        raise HTTPException(status_code=404, detail="Store not found")
    
    # Get current plan or default to trial
    plan_type = store.get("plan_type", "trial")
    trial_start = store.get("trial_start_date")
    
    # Calculate trial status
    is_trial = plan_type == "trial"
    trial_days_remaining = 0
    trial_hours_remaining = 0
    trial_expired = False
    trial_end_date = ""
    
    if is_trial:
        if trial_start:
            # Parse trial start date
            if isinstance(trial_start, str):
                trial_start_dt = datetime.fromisoformat(trial_start.replace('Z', '+00:00'))
            else:
                trial_start_dt = trial_start
            
            # Calculate exact time remaining
            trial_end_dt = trial_start_dt + timedelta(days=14)
            trial_end_date = trial_end_dt.isoformat()
            time_remaining = trial_end_dt - datetime.now(timezone.utc)
            
            if time_remaining.total_seconds() > 0:
                trial_days_remaining = time_remaining.days
                # If less than 24 hours, show hours
                if trial_days_remaining == 0:
                    trial_hours_remaining = int(time_remaining.total_seconds() // 3600)
            else:
                trial_expired = True
        else:
            # No trial start date, set it now
            await db.stores.update_one(
                {"store_id": current_user.store_id},
                {"$set": {"trial_start_date": datetime.now(timezone.utc).isoformat()}}
            )
            trial_days_remaining = 14
            trial_end_date = (datetime.now(timezone.utc) + timedelta(days=14)).isoformat()
    
    # Get plan limits
    plan_info = PLAN_LIMITS.get(plan_type, PLAN_LIMITS["trial"])
    
    # Count current usage
    store_filter = current_user.get_store_filter()
    current_items = await db.items.count_documents(store_filter)
    current_customers = await db.customers.count_documents(store_filter)
    current_users = await db.users.count_documents(store_filter)
    
    # ── Subscription status (Stripe or DB fallback) ──────────────────────
    has_subscription = False
    cancel_at_period_end = False
    current_period_end = ""
    subscription_ends_at = ""

    if not is_trial:
        sub_id = store.get("stripe_subscription_id")
        origin = store.get("subscription_origin", "stripe")

        if origin == "manual":
            # Manual subscription — no Stripe, read everything from DB
            has_subscription = True
            cancel_at_period_end = store.get("subscription_cancel_at_period_end", False)
            current_period_end = store.get("subscription_ends_at") or store.get("plan_expires_at", "")
            subscription_ends_at = current_period_end
        elif sub_id and init_stripe():
            try:
                import stripe as _stripe
                sub = _stripe.Subscription.retrieve(sub_id)
                has_subscription = True
                cancel_at_period_end = bool(getattr(sub, "cancel_at_period_end", False))
                period_end_ts = getattr(sub, "current_period_end", None)
                if period_end_ts:
                    current_period_end = datetime.fromtimestamp(period_end_ts, tz=timezone.utc).isoformat()
                    subscription_ends_at = current_period_end
                else:
                    current_period_end = store.get("subscription_ends_at") or store.get("plan_expires_at", "")
                    subscription_ends_at = current_period_end
            except Exception:
                has_subscription = bool(sub_id)
                cancel_at_period_end = store.get("subscription_cancel_at_period_end", False)
                current_period_end = store.get("subscription_ends_at") or store.get("plan_expires_at", "")
                subscription_ends_at = current_period_end
        else:
            has_subscription = bool(sub_id)
            cancel_at_period_end = store.get("subscription_cancel_at_period_end", False)
            current_period_end = store.get("subscription_ends_at") or store.get("plan_expires_at", "")
            subscription_ends_at = current_period_end

    return PlanStatusResponse(
        plan_type=plan_type,
        plan_name=plan_info["name"],
        is_trial=is_trial,
        trial_days_remaining=trial_days_remaining,
        trial_hours_remaining=trial_hours_remaining,
        trial_expired=trial_expired,
        trial_end_date=trial_end_date,
        current_items=current_items,
        current_customers=current_customers,
        current_users=current_users,
        max_items=plan_info["max_items"],
        max_customers=plan_info["max_customers"],
        max_users=plan_info["max_users"],
        price=plan_info.get("price", 0),
        has_subscription=has_subscription,
        cancel_at_period_end=cancel_at_period_end,
        current_period_end=current_period_end,
        subscription_ends_at=subscription_ends_at,
    )

@router.get("/plan/available")
async def get_available_plans():
    """
    Get all available plans with their limits and prices.
    Returns customized plans from DB if they exist, otherwise uses PLAN_LIMITS.
    """
    
    # Get plans from /api/plans endpoint logic (merges custom + defaults)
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
    
    # Build response for frontend
    plans = []
    
    # Basic Plan
    basic = plans_dict["basic"]
    plans.append({
        "id": "basic",
        "name": basic["name"],
        "max_items": basic["max_items"],
        "max_customers": basic["max_customers"],
        "max_users": basic["max_users"],
        "price": basic["price"],
        "price_display": f"{basic['price']}€/año",
        "features": [
            f"{basic['max_items']:,} artículos",
            f"{basic['max_customers']:,} clientes",
            f"{basic['max_users']} usuarios",
            "Soporte por email"
        ]
    })
    
    # PRO Plan
    pro = plans_dict["pro"]
    plans.append({
        "id": "pro",
        "name": pro["name"],
        "max_items": pro["max_items"],
        "max_customers": pro["max_customers"],
        "max_users": pro["max_users"],
        "price": pro["price"],
        "price_display": f"{pro['price']}€/año",
        "recommended": True,
        "features": [
            f"{pro['max_items']:,} artículos",
            f"{pro['max_customers']:,} clientes",
            f"{pro['max_users']} usuarios",
            "Soporte prioritario",
            "Informes avanzados"
        ]
    })
    
    # Enterprise Plan
    enterprise = plans_dict["enterprise"]
    plans.append({
        "id": "enterprise",
        "name": enterprise["name"],
        "max_items": -1 if enterprise["max_items"] >= 999999 else enterprise["max_items"],  # Show unlimited if very high
        "max_customers": -1 if enterprise["max_customers"] >= 999999 else enterprise["max_customers"],
        "max_users": enterprise["max_users"],
        "price": enterprise["price"],
        "price_display": f"{enterprise['price']}€/año",
        "features": [
            "Artículos ilimitados" if enterprise["max_items"] >= 999999 else f"{enterprise['max_items']:,} artículos",
            "Clientes ilimitados" if enterprise["max_customers"] >= 999999 else f"{enterprise['max_customers']:,} clientes",
            f"{enterprise['max_users']} usuarios",
            "Soporte 24/7",
            "API personalizada",
            "Integraciones premium"
        ]
    })
    
    return {"plans": plans}

@router.post("/plan/select")
async def select_plan(
    request: PlanSelectionRequest,
    current_user: CurrentUser = Depends(require_admin)
):
    """
    Select a plan for the store. 
    Validates that current data doesn't exceed plan limits.
    Only ADMIN can change plan.
    """
    plan_type = request.plan_type
    
    if plan_type not in ["basic", "pro", "enterprise"]:
        raise HTTPException(status_code=400, detail="Plan inválido. Opciones: basic, pro, enterprise")
    
    plan_info = PLAN_LIMITS[plan_type]
    store_filter = current_user.get_store_filter()
    
    # Count current usage
    current_items = await db.items.count_documents(store_filter)
    current_customers = await db.customers.count_documents(store_filter)
    
    # Validate limits
    errors = []
    if plan_info["max_items"] != 999999 and current_items > plan_info["max_items"]:
        errors.append(f"Tu inventario actual ({current_items} artículos) supera el límite del {plan_info['name']} ({plan_info['max_items']})")
    
    if plan_info["max_customers"] != 999999 and current_customers > plan_info["max_customers"]:
        errors.append(f"Tu base de clientes ({current_customers}) supera el límite del {plan_info['name']} ({plan_info['max_customers']})")
    
    if errors:
        raise HTTPException(
            status_code=400,
            detail={
                "message": "Tu uso actual supera los límites del plan seleccionado",
                "errors": errors,
                "suggestion": "Elimina artículos/clientes o elige un plan superior"
            }
        )
    
    # Update store plan (for direct activation without payment)
    await db.stores.update_one(
        {"store_id": current_user.store_id},
        {
            "$set": {
                "plan_type": plan_type,
                "plan_activated_at": datetime.now(timezone.utc).isoformat(),
                "plan_expires_at": (datetime.now(timezone.utc) + timedelta(days=365)).isoformat(),
                "settings.max_items": plan_info["max_items"],
                "settings.max_customers": plan_info["max_customers"],
                "settings.max_users": plan_info["max_users"]
            },
            "$unset": {
                "trial_start_date": ""  # Remove trial info
            }
        }
    )
    
    return {
        "success": True,
        "message": f"Plan {plan_info['name']} activado correctamente",
        "plan": plan_type,
        "plan_name": plan_info["name"]
    }



@router.post("/plan/checkout")
async def create_stripe_checkout(
    request: CreateCheckoutRequest,
    http_request: Request,
    current_user: CurrentUser = Depends(require_admin)
):
    """
    Create a Stripe Checkout session for plan payment.
    Returns checkout URL to redirect user to Stripe.
    """
    plan_type = request.plan_type
    
    if plan_type not in ["basic", "pro", "enterprise"]:
        raise HTTPException(status_code=400, detail="Plan inválido")
    
    plan_info = PLAN_LIMITS[plan_type]
    store_filter = current_user.get_store_filter()
    
    # Validate limits BEFORE creating checkout
    current_items = await db.items.count_documents(store_filter)
    current_customers = await db.customers.count_documents(store_filter)
    
    errors = []
    if plan_info["max_items"] != 999999 and current_items > plan_info["max_items"]:
        errors.append(f"Tu inventario actual ({current_items}) supera el límite del plan ({plan_info['max_items']})")
    if plan_info["max_customers"] != 999999 and current_customers > plan_info["max_customers"]:
        errors.append(f"Tus clientes ({current_customers}) superan el límite del plan ({plan_info['max_customers']})")
    
    if errors:
        raise HTTPException(status_code=400, detail={"message": "Datos superan límites del plan", "errors": errors})
    
    # Create subscription checkout via native Stripe SDK
    if not stripe_billing.init_stripe():
        raise HTTPException(status_code=500, detail="Stripe no configurado")
    
    origin_url = request.origin_url.rstrip("/")
    admin_user = await db.users.find_one({"store_id": current_user.store_id, "role": "admin"}, {"_id": 0})
    store = await db.stores.find_one({"store_id": current_user.store_id}, {"_id": 0})
    
    email = admin_user.get("username", "") if admin_user else current_user.username
    store_name = store.get("name", "") if store else ""
    
    result = await stripe_billing.create_subscription_checkout(
        db, 
        current_user.store_id, 
        plan_type, 
        email, 
        store_name, 
        origin_url
    )
    
    if "error" in result:
        raise HTTPException(status_code=400, detail=result["error"])
    
    return {
        "checkout_url": result["url"],
        "session_id": result["session_id"]
    }


@router.get("/plan/checkout/status/{session_id}")
async def get_checkout_status(
    session_id: str,
    current_user: CurrentUser = Depends(get_current_user)
):
    """
    Check status of a Stripe checkout session using native Stripe SDK.
    """
    if not stripe_billing.init_stripe():
        raise HTTPException(status_code=500, detail="Stripe no configurado")
    
    try:
        result = await stripe_billing.verify_checkout_session(db, session_id)
        
        if result.get("status") == "complete":
            return {
                "status": "complete",
                "payment_status": "paid",
                "plan_type": result.get("plan_type"),
                "message": f"¡Pago exitoso! Plan activado."
            }
        elif result.get("status") == "expired":
            return {
                "status": "expired",
                "payment_status": "expired",
                "message": "La sesión de pago ha expirado"
            }
        else:
            return {
                "status": result.get("status", "pending"),
                "payment_status": result.get("payment_status", "pending"),
                "message": "Procesando pago..."
            }
    except Exception as e:
        logger.error(f"Error checking checkout status: {e}")
        return {
            "status": "pending",
            "payment_status": "pending",
            "message": "Verificando pago..."
        }


@router.post("/webhook/stripe")
async def stripe_webhook(request: Request):
    """
    Handle Stripe webhook events using native Stripe SDK.
    """
    # Initialize Stripe with live key
    if not stripe_billing.init_stripe():
        raise HTTPException(status_code=500, detail="Stripe no configurado")
    
    body = await request.body()
    signature = request.headers.get("Stripe-Signature", "")
    
    try:
        result = await stripe_billing.handle_webhook_event(db, body, signature)
        return {"status": "ok"}
    except Exception as e:
        logger.error(f"Webhook error: {e}")
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/plan/simulate-payment")
async def simulate_payment(
    request: PlanSelectionRequest,
    current_user: CurrentUser = Depends(require_admin)
):
    """
    Simulate payment success and activate plan.
    For testing purposes - bypasses Stripe.
    """
    # First validate and select the plan
    return await select_plan(request, current_user)


# ==================== PLAN UPGRADE/DOWNGRADE WITH PRORATION ====================

@router.get("/plan/change/calculate/{new_plan_type}")
async def calculate_plan_change(
    new_plan_type: str,
    current_user: CurrentUser = Depends(require_admin)
):
    """
    Calculate the prorated amount for a plan change.
    Returns: credit from current plan, cost of new plan, and amount to pay.
    """
    if new_plan_type not in ["basic", "pro", "enterprise"]:
        raise HTTPException(status_code=400, detail="Plan inválido")
    
    store = await db.stores.find_one({"store_id": current_user.store_id})
    if not store:
        raise HTTPException(status_code=404, detail="Tienda no encontrada")
    
    current_plan = store.get("plan_type", "trial")
    
    # If on trial, no proration needed
    if current_plan == "trial":
        new_plan_info = PLAN_LIMITS[new_plan_type]
        return {
            "current_plan": "trial",
            "current_plan_name": "Free Trial",
            "new_plan": new_plan_type,
            "new_plan_name": new_plan_info["name"],
            "current_price": 0,
            "new_price": new_plan_info["price"],
            "days_used": 0,
            "days_remaining": 365,
            "credit_amount": 0,
            "prorate_amount": new_plan_info["price"],
            "amount_to_pay": new_plan_info["price"],
            "is_upgrade": True,
            "can_change": True,
            "blockers": []
        }
    
    # Get current plan info
    current_plan_info = PLAN_LIMITS.get(current_plan, PLAN_LIMITS["basic"])
    new_plan_info = PLAN_LIMITS[new_plan_type]
    
    # Calculate days used/remaining
    plan_expires_at = store.get("plan_expires_at")
    plan_activated_at = store.get("plan_activated_at")
    now = datetime.now(timezone.utc)
    
    if plan_expires_at:
        if isinstance(plan_expires_at, str):
            expires_dt = datetime.fromisoformat(plan_expires_at.replace('Z', '+00:00'))
        else:
            expires_dt = plan_expires_at
        days_remaining = max(0, (expires_dt - now).days)
        
        if plan_activated_at:
            if isinstance(plan_activated_at, str):
                activated_dt = datetime.fromisoformat(plan_activated_at.replace('Z', '+00:00'))
            else:
                activated_dt = plan_activated_at
            total_period_days = max(1, (expires_dt - activated_dt).days)
            days_used = total_period_days - days_remaining
        else:
            total_period_days = 365
            days_used = 365 - days_remaining
    elif plan_activated_at:
        if isinstance(plan_activated_at, str):
            activated_dt = datetime.fromisoformat(plan_activated_at.replace('Z', '+00:00'))
        else:
            activated_dt = plan_activated_at
        days_used = (now - activated_dt).days
        days_remaining = max(0, 365 - days_used)
        total_period_days = 365
    else:
        days_used = 0
        days_remaining = 365
        total_period_days = 365
    
    # Calculate proration
    current_daily_rate = current_plan_info["price"] / 365
    new_daily_rate = new_plan_info["price"] / 365
    
    # Credit = unused portion of current plan
    credit_amount = round(current_daily_rate * days_remaining, 2)
    
    # New plan cost = prorated for remaining days
    prorate_amount = round(new_daily_rate * days_remaining, 2)
    
    # Amount to pay = new cost - credit
    amount_to_pay = round(max(0, prorate_amount - credit_amount), 2)
    
    is_upgrade = new_plan_info["price"] > current_plan_info["price"]
    
    # Check for blockers (downgrade validation)
    blockers = []
    store_filter = current_user.get_store_filter()
    current_items = await db.items.count_documents(store_filter)
    current_customers = await db.customers.count_documents(store_filter)
    current_users = await db.users.count_documents(store_filter)
    
    if new_plan_info["max_items"] != 999999 and current_items > new_plan_info["max_items"]:
        excess = current_items - new_plan_info["max_items"]
        blockers.append({
            "type": "items",
            "current": current_items,
            "limit": new_plan_info["max_items"],
            "excess": excess,
            "message": f"Debes eliminar {excess} artículo(s) para cambiar al plan {new_plan_info['name']}"
        })
    
    if new_plan_info["max_customers"] != 999999 and current_customers > new_plan_info["max_customers"]:
        excess = current_customers - new_plan_info["max_customers"]
        blockers.append({
            "type": "customers",
            "current": current_customers,
            "limit": new_plan_info["max_customers"],
            "excess": excess,
            "message": f"Debes eliminar {excess} cliente(s) para cambiar al plan {new_plan_info['name']}"
        })
    
    if current_users > new_plan_info["max_users"]:
        excess = current_users - new_plan_info["max_users"]
        blockers.append({
            "type": "users",
            "current": current_users,
            "limit": new_plan_info["max_users"],
            "excess": excess,
            "message": f"Debes eliminar {excess} usuario(s) para cambiar al plan {new_plan_info['name']}"
        })
    
    can_change = len(blockers) == 0
    
    return {
        "current_plan": current_plan,
        "current_plan_name": current_plan_info["name"],
        "new_plan": new_plan_type,
        "new_plan_name": new_plan_info["name"],
        "current_price": current_plan_info["price"],
        "new_price": new_plan_info["price"],
        "days_used": days_used,
        "days_remaining": days_remaining,
        "credit_amount": credit_amount,
        "prorate_amount": prorate_amount,
        "amount_to_pay": amount_to_pay,
        "is_upgrade": is_upgrade,
        "can_change": can_change,
        "blockers": blockers
    }


@router.post("/plan/upgrade")
async def upgrade_plan(
    request: PlanChangeRequest,
    http_request: Request,
    current_user: CurrentUser = Depends(require_admin)
):
    """
    Create a Stripe Checkout session for plan upgrade with proration.
    Charges the proportional difference for remaining days immediately.
    """
    new_plan_type = request.new_plan_type
    
    if new_plan_type not in ["basic", "pro", "enterprise"]:
        raise HTTPException(status_code=400, detail="Plan inválido")
    
    # Calculate proration
    calculation = await calculate_plan_change(new_plan_type, current_user)
    
    # Check if change is allowed
    if not calculation["can_change"]:
        raise HTTPException(
            status_code=400,
            detail={
                "message": "No puedes cambiar a este plan",
                "blockers": calculation["blockers"]
            }
        )
    
    store = await db.stores.find_one({"store_id": current_user.store_id})
    plan_info = PLAN_LIMITS[new_plan_type]
    current_plan = store.get("plan_type", "trial") if store else "trial"
    has_subscription = bool(store.get("stripe_subscription_id")) if store else False
    
    # ---- TRIAL → PAID: Create a new subscription checkout ----
    if current_plan == "trial" or not has_subscription:
        if not stripe_billing.init_stripe():
            raise HTTPException(status_code=500, detail="Stripe no configurado")
        
        config = await stripe_billing.get_billing_config(db)
        if not config:
            raise HTTPException(status_code=500, detail="Stripe billing no configurado")
        
        plan_data = config["plans"].get(new_plan_type)
        if not plan_data or not plan_data.get("price_id"):
            raise HTTPException(status_code=400, detail=f"Plan '{new_plan_type}' no tiene un precio configurado en Stripe")
        
        customer_id = await stripe_billing.get_or_create_stripe_customer(
            db, current_user.store_id, current_user.username,
            store.get("name", "") if store else ""
        )
        
        origin_url = request.origin_url.rstrip("/") if request.origin_url else str(http_request.base_url).rstrip("/")
        success_url = f"{origin_url}/pago-exitoso?session_id={{CHECKOUT_SESSION_ID}}"
        cancel_url = f"{origin_url}/facturacion"
        
        import stripe
        session = stripe.checkout.Session.create(
            customer=customer_id,
            payment_method_types=["card"],
            line_items=[{
                "price": plan_data["price_id"],
                "quantity": 1,
                "tax_rates": [config["tax_rate_id"]],
            }],
            mode="subscription",
            success_url=success_url,
            cancel_url=cancel_url,
            billing_address_collection="required",
            tax_id_collection={"enabled": True},
            customer_update={"address": "auto", "name": "auto"},
            metadata={
                "store_id": str(current_user.store_id),
                "plan_type": new_plan_type,
            },
        )
        
        await db.payment_transactions.insert_one({
            "id": str(uuid.uuid4()),
            "session_id": session.id,
            "store_id": current_user.store_id,
            "user_id": current_user.user_id,
            "username": current_user.username,
            "plan_type": new_plan_type,
            "plan_name": plan_info["name"],
            "previous_plan": current_plan,
            "amount": plan_info["price"],
            "currency": "EUR",
            "payment_status": "pending",
            "type": "new_subscription",
            "created_at": datetime.now(timezone.utc).isoformat()
        })
        
        return {
            "success": True,
            "requires_payment": True,
            "checkout_url": session.url,
            "session_id": session.id,
            "amount_to_pay": calculation["amount_to_pay"],
            "calculation": calculation
        }
    
    # If amount to pay is 0 or negative (downgrade credit), just switch plan
    if calculation["amount_to_pay"] <= 0:
        # Direct activation — modify subscription with no proration
        sub_id = store.get("stripe_subscription_id") if store else None
        if sub_id:
            try:
                if not stripe_billing.init_stripe():
                    raise ValueError("Stripe not configured")
                import stripe
                config = await stripe_billing.get_billing_config(db)
                new_plan_data = config["plans"].get(new_plan_type)
                subscription = stripe.Subscription.retrieve(sub_id)
                stripe.Subscription.modify(
                    sub_id,
                    items=[{
                        "id": subscription["items"]["data"][0].id,
                        "price": new_plan_data["price_id"],
                        "tax_rates": [config["tax_rate_id"]],
                    }],
                    proration_behavior="none",
                    metadata={"store_id": str(current_user.store_id), "plan_type": new_plan_type},
                )
            except Exception as e:
                logger.error(f"Stripe subscription modify (downgrade) error: {e}")
        
        await db.stores.update_one(
            {"store_id": current_user.store_id},
            {"$set": {
                "plan_type": new_plan_type,
                "settings.max_items": plan_info["max_items"],
                "settings.max_customers": plan_info["max_customers"],
                "settings.max_users": plan_info["max_users"]
            }}
        )
        
        return {
            "success": True,
            "message": f"Plan cambiado a {plan_info['name']}.",
            "requires_payment": False,
            "plan": new_plan_type
        }
    
    # ---- Upgrade via stripe.Subscription.modify (proration) ----
    if not stripe_billing.init_stripe():
        raise HTTPException(status_code=500, detail="Stripe no configurado")
    import stripe
    
    config = await stripe_billing.get_billing_config(db)
    if not config:
        raise HTTPException(status_code=500, detail="Stripe billing no configurado")
    
    new_plan_data = config["plans"].get(new_plan_type)
    if not new_plan_data or not new_plan_data.get("price_id"):
        raise HTTPException(status_code=400, detail=f"Plan '{new_plan_type}' no tiene un precio configurado en Stripe")
    
    sub_id = store.get("stripe_subscription_id")
    if not sub_id:
        raise HTTPException(status_code=400, detail="No se encontró una suscripción activa para modificar")
    
    try:
        subscription = stripe.Subscription.retrieve(sub_id)
        if subscription.status not in ("active", "trialing"):
            raise HTTPException(status_code=400, detail=f"La suscripción está en estado '{subscription.status}', no se puede modificar")
        
        current_item_id = subscription["items"]["data"][0].id
        is_trialing = subscription.status == "trialing"
        
        modify_params = {
            "items": [{
                "id": current_item_id,
                "price": new_plan_data["price_id"],
            }],
            "proration_behavior": "always_invoice",
            "payment_behavior": "pending_if_incomplete",
        }
        # End trial immediately so Stripe charges the proration
        if is_trialing:
            modify_params["trial_end"] = "now"
        
        updated_sub = stripe.Subscription.modify(sub_id, **modify_params)
        
        # Check the latest invoice status
        latest_invoice_id = updated_sub.latest_invoice
        if isinstance(latest_invoice_id, str):
            invoice = stripe.Invoice.retrieve(latest_invoice_id)
        else:
            invoice = latest_invoice_id
        
        invoice_status = invoice.status if invoice else None
        # Use ONLY Stripe's real amount — never our local calculation
        stripe_amount_cents = invoice["amount_paid"] if invoice else 0
        stripe_amount = stripe_amount_cents / 100
        
        # Always update store plan (subscription items are already changed in Stripe)
        period_end = None
        try:
            period_end = datetime.fromtimestamp(
                updated_sub["current_period_end"], tz=timezone.utc
            ).isoformat()
        except Exception:
            pass
        
        update_fields = {
            "plan_type": new_plan_type,
            "stripe_subscription_id": updated_sub.id,  # Always sync — ID stays same after modify
            "settings.max_items": plan_info["max_items"],
            "settings.max_customers": plan_info["max_customers"],
            "settings.max_users": plan_info["max_users"],
            "status": "active",
            "subscription_cancel_at_period_end": False,  # Upgrade resets any pending cancellation
        }
        if period_end:
            update_fields["plan_expires_at"] = period_end
        
        await db.stores.update_one(
            {"store_id": current_user.store_id},
            {"$set": update_fields}
        )
        
        if invoice_status == "paid" and stripe_amount > 0:
            # Use ONLY Stripe's invoice number — never generate an internal one
            stripe_invoice_number = getattr(invoice, "number", None) or invoice.get("number") if invoice else None
            stripe_invoice_id = invoice.id if invoice else None
            stripe_invoice_pdf = getattr(invoice, "invoice_pdf", None) or invoice.get("invoice_pdf") if invoice else None
            stripe_payment_intent = getattr(invoice, "payment_intent", None) or invoice.get("payment_intent") if invoice else None
            if isinstance(stripe_payment_intent, object) and hasattr(stripe_payment_intent, "id"):
                stripe_payment_intent = stripe_payment_intent.id

            # If Stripe has no number yet (edge case), fall back with a note
            invoice_number = stripe_invoice_number or f"STRIPE-{stripe_invoice_id or 'PENDING'}"

            iva_amount = round(stripe_amount * stripe_billing.IVA_RATE / 100, 2)
            await db.payments.insert_one({
                "id": str(uuid.uuid4()),
                "store_id": current_user.store_id,
                "date": datetime.now(timezone.utc).isoformat(),
                "plan": new_plan_type,
                "plan_name": plan_info["name"],
                "amount": stripe_amount,
                "iva_rate": stripe_billing.IVA_RATE,
                "iva_amount": iva_amount,
                "total_with_iva": round(stripe_amount + iva_amount, 2),
                "status": "paid",
                "type": "upgrade",
                "previous_plan": calculation["current_plan"],
                "stripe_invoice_id": stripe_invoice_id,
                "stripe_invoice_pdf": stripe_invoice_pdf,
                "stripe_payment_intent": stripe_payment_intent,
                "invoice_number": invoice_number,
                "created_at": datetime.now(timezone.utc).isoformat()
            })
            
            return {
                "success": True,
                "requires_payment": False,
                "message": f"Plan actualizado a {plan_info['name']}. Cobro de {stripe_amount:.2f}€ realizado.",
                "plan": new_plan_type,
                "amount_charged": stripe_amount,
            }
        elif invoice_status == "paid" and stripe_amount == 0:
            # Stripe didn't charge anything (proration was 0) — plan updated, no payment record
            return {
                "success": True,
                "requires_payment": False,
                "message": f"Plan actualizado a {plan_info['name']}. No se requirió cobro adicional.",
                "plan": new_plan_type,
                "amount_charged": 0,
            }
        else:
            # Payment pending (needs 3DS or other action) — return hosted invoice URL
            hosted_url = invoice.hosted_invoice_url if invoice else None
            return {
                "success": True,
                "requires_payment": True,
                "hosted_invoice_url": hosted_url,
                "message": f"Plan actualizado a {plan_info['name']}. Completa el pago del prorrateo.",
                "plan": new_plan_type,
            }
    
    except stripe.error.StripeError as e:
        logger.error(f"Stripe subscription modify error: {e}")
        raise HTTPException(status_code=500, detail=f"Error de Stripe: {str(e)}")
    except Exception as e:
        logger.error(f"Upgrade subscription error: {e}")
        raise HTTPException(status_code=500, detail=f"Error al actualizar la suscripción: {str(e)}")



@router.post("/subscription/checkout")
async def create_subscription_checkout(
    request: SubscriptionCheckoutRequest,
    current_user: CurrentUser = Depends(require_admin)
):
    """Create a Stripe Checkout Session in subscription mode with 21% IVA."""
    if request.plan_type not in ["basic", "pro", "enterprise"]:
        raise HTTPException(status_code=400, detail="Plan inválido")

    store = await db.stores.find_one({"store_id": current_user.store_id})
    store_name = store.get("name", "") if store else ""

    # Validate limits before checkout
    plan_info = PLAN_LIMITS[request.plan_type]
    store_filter = current_user.get_store_filter()
    current_items = await db.items.count_documents(store_filter)
    current_customers = await db.customers.count_documents(store_filter)

    errors = []
    if plan_info["max_items"] != 999999 and current_items > plan_info["max_items"]:
        errors.append(f"Tu inventario ({current_items}) supera el límite del plan ({plan_info['max_items']})")
    if plan_info["max_customers"] != 999999 and current_customers > plan_info["max_customers"]:
        errors.append(f"Tus clientes ({current_customers}) superan el límite del plan ({plan_info['max_customers']})")
    if errors:
        raise HTTPException(status_code=400, detail={"message": "Datos superan límites", "errors": errors})

    try:
        result = await stripe_billing.create_subscription_checkout(
            db,
            current_user.store_id,
            request.plan_type,
            current_user.username,
            store_name,
            request.origin_url,
            trial_period_days=request.trial_days,
        )

        # Record pending transaction
        await db.payment_transactions.insert_one({
            "id": str(uuid.uuid4()),
            "session_id": result["session_id"],
            "store_id": current_user.store_id,
            "user_id": current_user.user_id,
            "username": current_user.username,
            "plan_type": request.plan_type,
            "plan_name": plan_info["name"],
            "amount": float(plan_info["price"]),
            "iva_rate": stripe_billing.IVA_RATE,
            "currency": "EUR",
            "payment_status": "pending",
            "type": "subscription",
            "created_at": datetime.now(timezone.utc).isoformat(),
        })

        return result
    except Exception as e:
        logger.error(f"Subscription checkout error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/subscription/verify/{session_id}")
async def verify_subscription_checkout(
    session_id: str,
    current_user: CurrentUser = Depends(get_current_user)
):
    """Verify a checkout session and activate the plan (new subscription or upgrade)."""
    try:
        if not stripe_billing.init_stripe():
            return {"status": "pending", "payment_status": "pending", "message": "Stripe no configurado"}
        
        import stripe
        session = stripe.checkout.Session.retrieve(session_id)
        
        if session.payment_status != "paid":
            return {
                "status": session.status,
                "payment_status": session.payment_status,
            }
        
        store_id = int(session.metadata.get("store_id", 0))
        plan_type = session.metadata.get("plan_type")
        is_upgrade = session.metadata.get("is_upgrade") == "true"
        
        if not store_id or not plan_type:
            return {"status": "complete", "payment_status": "paid", "plan_type": plan_type}
        
        # Check if already processed (prevent duplicates)
        existing = await db.payment_transactions.find_one({
            "session_id": session_id, "payment_status": "paid"
        })
        if existing:
            return {
                "status": "complete",
                "payment_status": "paid",
                "plan_type": plan_type,
                "plan_name": PLAN_LIMITS.get(plan_type, {}).get("name", plan_type),
                "already_processed": True
            }
        
        plan_info = PLAN_LIMITS.get(plan_type, {})
        
        if is_upgrade:
            # --- UPGRADE FLOW ---
            # Modify the existing subscription to the new plan price (no Stripe proration)
            store = await db.stores.find_one({"store_id": store_id})
            sub_id = store.get("stripe_subscription_id") if store else None
            
            if sub_id:
                try:
                    config = await stripe_billing.get_billing_config(db)
                    new_plan_data = config["plans"].get(plan_type)
                    subscription = stripe.Subscription.retrieve(sub_id)
                    
                    updated_sub = stripe.Subscription.modify(
                        sub_id,
                        items=[{
                            "id": subscription["items"]["data"][0].id,
                            "price": new_plan_data["price_id"],
                            "tax_rates": [config["tax_rate_id"]],
                        }],
                        proration_behavior="none",
                        metadata={"store_id": str(store_id), "plan_type": plan_type},
                    )
                    
                    period_end = datetime.fromtimestamp(
                        updated_sub.current_period_end, tz=timezone.utc
                    ).isoformat()
                    logger.info(f"Subscription {sub_id} upgraded to {plan_type} for store {store_id}")
                except Exception as e:
                    logger.error(f"Error modifying subscription for upgrade: {e}")
                    period_end = store.get("plan_expires_at", (datetime.now(timezone.utc) + timedelta(days=365)).isoformat())
            else:
                period_end = store.get("plan_expires_at", (datetime.now(timezone.utc) + timedelta(days=365)).isoformat())
            
            # Update store plan
            await db.stores.update_one(
                {"store_id": store_id},
                {"$set": {
                    "plan_type": plan_type,
                    "plan_expires_at": period_end,
                    "settings.max_items": plan_info.get("max_items", 3000),
                    "settings.max_customers": plan_info.get("max_customers", 10000),
                    "settings.max_users": plan_info.get("max_users", 10),
                    "status": "active",
                }}
            )
            
            # Get the upgrade transaction amount
            transaction = await db.payment_transactions.find_one({"session_id": session_id})
            amount = transaction.get("amount", 0) if transaction else 0

            # Fetch the real Stripe invoice for this checkout session
            stripe_inv_number = None
            stripe_inv_id = None
            stripe_inv_pdf = None
            stripe_payment_intent_id = None
            try:
                # The session's payment_intent links to the invoice
                session_full = stripe.checkout.Session.retrieve(session_id, expand=["invoice", "payment_intent"])
                inv = session_full.get("invoice") if hasattr(session_full, "get") else getattr(session_full, "invoice", None)
                if inv and not isinstance(inv, str):
                    stripe_inv_number = getattr(inv, "number", None) or (inv.get("number") if hasattr(inv, "get") else None)
                    stripe_inv_id = getattr(inv, "id", None)
                    stripe_inv_pdf = getattr(inv, "invoice_pdf", None) or (inv.get("invoice_pdf") if hasattr(inv, "get") else None)
                elif inv and isinstance(inv, str):
                    inv_obj = stripe.Invoice.retrieve(inv)
                    stripe_inv_number = inv_obj.number
                    stripe_inv_id = inv_obj.id
                    stripe_inv_pdf = inv_obj.invoice_pdf
                # Payment Intent ID
                pi = session_full.get("payment_intent") if hasattr(session_full, "get") else getattr(session_full, "payment_intent", None)
                if pi:
                    stripe_payment_intent_id = getattr(pi, "id", pi) if not isinstance(pi, str) else pi
            except Exception as e:
                logger.warning(f"Could not fetch Stripe invoice for session {session_id}: {e}")

            invoice_number = stripe_inv_number or f"STRIPE-{stripe_inv_id or session_id[:8].upper()}"
            
            # Record in payments collection — use upsert to prevent duplicates
            await db.payments.update_one(
                {"store_id": store_id, "session_id": session_id, "type": "upgrade"},
                {"$setOnInsert": {
                    "id": str(uuid.uuid4()),
                    "store_id": store_id,
                    "session_id": session_id,
                    "date": datetime.now(timezone.utc).isoformat(),
                    "plan": plan_type,
                    "plan_name": plan_info.get("name", plan_type),
                    "amount": amount,
                    "iva_rate": stripe_billing.IVA_RATE,
                    "iva_amount": round(amount * stripe_billing.IVA_RATE / 100, 2),
                    "total_with_iva": round(amount * (1 + stripe_billing.IVA_RATE / 100), 2),
                    "status": "paid",
                    "invoice_number": invoice_number,
                    "stripe_invoice_id": stripe_inv_id,
                    "stripe_invoice_pdf": stripe_inv_pdf,
                    "stripe_payment_intent": stripe_payment_intent_id,
                    "type": "upgrade",
                    "previous_plan": session.metadata.get("previous_plan", ""),
                    "days_remaining": int(session.metadata.get("days_remaining", 0)),
                    "created_at": datetime.now(timezone.utc).isoformat(),
                }},
                upsert=True
            )
        else:
            # --- NEW SUBSCRIPTION FLOW ---
            subscription = session.subscription
            if subscription:
                if isinstance(subscription, str):
                    subscription = stripe.Subscription.retrieve(subscription)
                await stripe_billing._activate_subscription(db, store_id, plan_type, subscription, session_id=session_id)
        
        # Update transaction record
        await db.payment_transactions.update_one(
            {"session_id": session_id},
            {"$set": {
                "payment_status": "paid",
                "paid_at": datetime.now(timezone.utc).isoformat(),
            }}
        )
        
        # Send "plan purchased" confirmation email
        try:
            store = await db.stores.find_one({"store_id": store_id}, {"_id": 0, "name": 1, "plan_expires_at": 1})
            store_admin = await db.users.find_one(
                {"store_id": store_id, "role": {"$in": ["admin", "super_admin"]}},
                {"_id": 0, "username": 1, "email": 1}
            )
            if store_admin and store_admin.get("email"):
                amount_paid_raw = session.amount_total or 0
                amount_paid_fmt = f"€{amount_paid_raw / 100:.2f}" if amount_paid_raw else "—"
                next_billing = store.get("plan_expires_at", "")
                if next_billing:
                    try:
                        from datetime import date
                        dt = datetime.fromisoformat(next_billing.replace("Z", "+00:00"))
                        next_billing = dt.strftime("%d/%m/%Y")
                    except Exception:
                        pass
                await email_service.send_email(db, "plan_purchased", store_admin["email"], {
                    "shop_name": store.get("name", "Tu tienda"),
                    "plan_name": plan_info.get("name", plan_type),
                    "amount_paid": amount_paid_fmt,
                    "next_billing_date": next_billing,
                    "login_url": os.environ.get("FRONTEND_URL", "https://skiflowrental.com"),
                })
                logger.info(f"plan_purchased email sent to {store_admin['email']} for store {store_id}")
        except Exception as email_err:
            logger.warning(f"Could not send plan_purchased email: {email_err}")
        
        return {
            "status": "complete",
            "payment_status": "paid",
            "plan_type": plan_type,
            "plan_name": plan_info.get("name", plan_type),
            "is_upgrade": is_upgrade,
        }
    except Exception as e:
        logger.error(f"Subscription verify error: {e}")
        return {"status": "pending", "payment_status": "pending", "message": "Verificando..."}


@router.post("/subscription/upgrade")
async def upgrade_subscription(
    request: SubscriptionUpgradeRequest,
    current_user: CurrentUser = Depends(require_admin)
):
    """Upgrade subscription with automatic Stripe proration."""
    if request.new_plan_type not in ["basic", "pro", "enterprise"]:
        raise HTTPException(status_code=400, detail="Plan inválido")

    store = await db.stores.find_one({"store_id": current_user.store_id})
    current_plan = store.get("plan_type", "trial") if store else "trial"

    if current_plan == request.new_plan_type:
        raise HTTPException(status_code=400, detail="Ya estás en este plan")

    # Validate limits for the new plan
    plan_info = PLAN_LIMITS[request.new_plan_type]
    store_filter = current_user.get_store_filter()
    current_items = await db.items.count_documents(store_filter)
    current_customers = await db.customers.count_documents(store_filter)

    errors = []
    if plan_info["max_items"] != 999999 and current_items > plan_info["max_items"]:
        errors.append(f"Tu inventario ({current_items}) supera el límite del plan ({plan_info['max_items']})")
    if plan_info["max_customers"] != 999999 and current_customers > plan_info["max_customers"]:
        errors.append(f"Tus clientes ({current_customers}) superan el límite del plan ({plan_info['max_customers']})")
    if errors:
        raise HTTPException(status_code=400, detail={"message": "Datos superan límites", "errors": errors})

    try:
        result = await stripe_billing.upgrade_subscription(db, current_user.store_id, request.new_plan_type)
        return {
            "success": True,
            "message": f"Plan actualizado a {plan_info['name']}. Prorrateo aplicado automáticamente.",
            **result,
        }
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.error(f"Upgrade error: {e}")
        raise HTTPException(status_code=500, detail=f"Error al actualizar: {str(e)}")


@router.post("/subscription/cancel-trial")
async def cancel_trial_endpoint(current_user: CurrentUser = Depends(require_admin)):
    """
    Cancel a Free Trial immediately.
    - Marks the store as inactive (no Stripe interaction needed)
    - Sets trial_cancelled=True to stop trial reminder emails
    - User loses access immediately upon confirmation
    """
    store = await db.stores.find_one({"store_id": current_user.store_id})
    if not store:
        raise HTTPException(status_code=404, detail="Tienda no encontrada")

    plan_type = store.get("plan_type", "trial")
    if plan_type != "trial":
        raise HTTPException(status_code=400, detail="Este endpoint es solo para cuentas en Trial")

    now = datetime.now(timezone.utc).isoformat()

    await db.stores.update_one(
        {"store_id": current_user.store_id},
        {"$set": {
            "status": "inactive",
            "trial_cancelled": True,
            "trial_cancelled_at": now,
        }}
    )

    logger.info(f"Trial cancelled for store {current_user.store_id} by user {current_user.username}")
    return {"success": True, "message": "Trial cancelado. Tu cuenta ha sido desactivada."}


@router.post("/subscription/cancel")
async def cancel_subscription_endpoint(
    current_user: CurrentUser = Depends(require_admin)
):
    """Cancel subscription at end of billing period. Handles both Stripe and manual subscriptions."""
    store = await db.stores.find_one({"store_id": current_user.store_id})
    if not store:
        raise HTTPException(status_code=404, detail="Tienda no encontrada")

    origin = store.get("subscription_origin", "stripe")

    # ── Manual subscription: just flag in DB, no Stripe call ──
    if origin == "manual":
        ends_at = store.get("subscription_ends_at") or store.get("plan_expires_at", "")
        await db.stores.update_one(
            {"store_id": current_user.store_id},
            {"$set": {"subscription_cancel_at_period_end": True}}
        )
        try:
            friendly_date = datetime.fromisoformat(ends_at.replace("Z", "+00:00")).strftime("%d/%m/%Y") if ends_at else ""
        except Exception:
            friendly_date = ends_at
        try:
            plan_info = PLAN_LIMITS.get(store.get("plan_type", ""), {})
            await email_service.send_email(db, "subscription_cancelled", current_user.username, {
                "shop_name": store.get("name", ""),
                "plan_name": plan_info.get("name", store.get("plan_type", "").capitalize()),
                "access_end_date": friendly_date,
            })
        except Exception as email_err:
            logger.warning(f"Cancel email failed (manual): {email_err}")
        return {
            "success": True,
            "cancel_at_period_end": True,
            "current_period_end": ends_at,
            "subscription_ends_at": ends_at,
            "message": f"Baja programada para el {friendly_date}. Seguirás con acceso completo hasta esa fecha." if friendly_date else "Baja programada. Seguirás con acceso completo hasta el fin del periodo.",
        }

    # ── Stripe subscription ──
    try:
        result = await stripe_billing.cancel_subscription(db, current_user.store_id)
        period_end_str = result.get("current_period_end", "")
        try:
            friendly_date = datetime.fromisoformat(period_end_str).strftime("%d/%m/%Y") if period_end_str else ""
        except Exception:
            friendly_date = period_end_str
        return {
            "success": True,
            "message": f"Suscripción programada para cancelar el {friendly_date}. Seguirás con acceso completo hasta esa fecha.",
            **result,
        }
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.error(f"Cancel subscription error: {e}")
        raise HTTPException(status_code=500, detail=f"Error inesperado al cancelar: {str(e)}")


@router.post("/subscription/downgrade-to-trial")
async def downgrade_to_trial(current_user: CurrentUser = Depends(require_admin)):
    """
    Cancel a paid plan and revert to Trial.
    - If the store has an active Stripe subscription → cancel at period end (safe)
    - If no Stripe subscription → immediate downgrade to Trial in DB
    """
    store = await db.stores.find_one({"store_id": current_user.store_id})
    if not store:
        raise HTTPException(status_code=404, detail="Tienda no encontrada")

    # ── If there's a Stripe subscription, route through the safe cancel path ──
    if store.get("stripe_subscription_id"):
        try:
            result = await stripe_billing.cancel_subscription(db, current_user.store_id)
            return {
                "success": True,
                "message": "Suscripción cancelada. Seguirá activa hasta el fin del periodo.",
                **result,
            }
        except Exception as e:
            logger.error(f"Stripe cancel during downgrade: {e}")
            raise HTTPException(status_code=500, detail=f"Error al cancelar con Stripe: {str(e)}")

    if store.get("plan_type") == "trial":
        raise HTTPException(status_code=400, detail="Ya estás en modo Trial")

    old_plan = store.get("plan_type", "").capitalize()

    await db.stores.update_one(
        {"store_id": current_user.store_id},
        {"$set": {
            "plan_type": "trial",
            "status": "active",
            "trial_start_date": datetime.now(timezone.utc).isoformat(),
            "settings.max_items": PLAN_LIMITS["trial"]["max_items"],
            "settings.max_customers": PLAN_LIMITS["trial"]["max_customers"],
            "settings.max_users": PLAN_LIMITS["trial"]["max_users"],
        }}
    )

    try:
        await email_service.send_email(db, "subscription_cancelled", current_user.username, {
            "shop_name": store.get("name", ""),
            "plan_name": old_plan,
            "access_end_date": "Inmediato (sin suscripcion activa)",
        })
    except Exception as e:
        logger.warning(f"Cancel email failed: {e}")

    return {"success": True, "message": "Plan cambiado a Trial."}



@router.post("/subscription/reactivate")
async def reactivate_subscription(current_user: CurrentUser = Depends(require_admin)):
    """
    Reactivate a subscription that was marked for cancellation.
    Works for both Stripe and manual subscriptions.
    """
    store = await db.stores.find_one({"store_id": current_user.store_id})
    if not store:
        raise HTTPException(status_code=404, detail="Tienda no encontrada")
    if not store.get("subscription_cancel_at_period_end"):
        raise HTTPException(status_code=400, detail="La suscripción no está pendiente de cancelación")

    origin = store.get("subscription_origin", "stripe")

    # ── Manual subscription: just unset flag in DB ──
    if origin == "manual":
        await db.stores.update_one(
            {"store_id": current_user.store_id},
            {"$set": {"subscription_cancel_at_period_end": False}}
        )
        return {"success": True, "message": "Suscripción reactivada. Se renovará automáticamente.", "cancel_at_period_end": False}

    # ── Stripe subscription ──
    if not store.get("stripe_subscription_id"):
        raise HTTPException(status_code=400, detail="No hay suscripción activa de Stripe")
    try:
        result = await stripe_billing.reactivate_subscription(db, current_user.store_id)
        return {"success": True, "message": "Suscripción reactivada. Se renovará automáticamente.", **result}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.error(f"Reactivate error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/subscription/status")
async def get_subscription_status(
    current_user: CurrentUser = Depends(get_current_user)
):
    """Get current subscription status from Stripe."""
    try:
        result = await stripe_billing.get_subscription_status(db, current_user.store_id)
        # Add billing config info for frontend display
        config = await stripe_billing.get_billing_config(db)
        if config:
            result["plans_config"] = {
                k: {"base_price": v["base_price"]}
                for k, v in config.get("plans", {}).items()
            }
            result["iva_rate"] = stripe_billing.IVA_RATE
        return result
    except Exception as e:
        logger.error(f"Subscription status error: {e}")
        return {"has_subscription": False, "plan_type": "trial", "status": "unknown"}


@router.post("/webhook/stripe-billing")
async def stripe_billing_webhook(request: Request):
    """Handle Stripe webhook events for subscriptions."""
    stripe_billing.init_stripe()
    body = await request.body()
    sig = request.headers.get("Stripe-Signature", "")

    try:
        result = await stripe_billing.handle_webhook_event(db, body, sig)
        return result
    except Exception as e:
        logger.error(f"Billing webhook error: {e}")
        return {"status": "error", "message": str(e)}


# ==================== BILLING ROUTES (ADMIN ONLY) ====================


@router.get("/billing/data")
async def get_billing_data(current_user: CurrentUser = Depends(require_admin)):
    """Get store billing/fiscal data - ADMIN ONLY"""
    store = await db.stores.find_one({"store_id": current_user.store_id})
    if not store:
        raise HTTPException(status_code=404, detail="Tienda no encontrada")
    
    billing_data = store.get("billing_data", {})
    return {
        "billing_data": {
            "company_name": billing_data.get("company_name", store.get("name", "")),
            "cif_nif": billing_data.get("cif_nif", ""),
            "address": billing_data.get("address", ""),
            "city": billing_data.get("city", ""),
            "postal_code": billing_data.get("postal_code", ""),
            "country": billing_data.get("country", "España"),
            "email": billing_data.get("email", ""),
        },
        "company_name": billing_data.get("company_name", store.get("name", "")),
        "cif_nif": billing_data.get("cif_nif", ""),
        "address": billing_data.get("address", ""),
        "city": billing_data.get("city", ""),
        "postal_code": billing_data.get("postal_code", ""),
        "country": billing_data.get("country", "España"),
        "billing_locked": store.get("billing_locked", False),
    }

@router.put("/billing/data")
async def update_billing_data(
    data: BillingDataUpdate,
    current_user: CurrentUser = Depends(require_admin)
):
    """Update store billing/fiscal data - ADMIN ONLY. Blocked if billing_locked."""
    store = await db.stores.find_one({"store_id": current_user.store_id})
    if not store:
        raise HTTPException(status_code=404, detail="Tienda no encontrada")

    if store.get("billing_locked"):
        raise HTTPException(
            status_code=403,
            detail="Los datos fiscales estan bloqueados. Fueron configurados a traves de Stripe. Contacta con Soporte para modificarlos."
        )

    update_dict = {k: v for k, v in data.model_dump().items() if v is not None}
    
    if not update_dict:
        raise HTTPException(status_code=400, detail="No hay datos para actualizar")
    
    await db.stores.update_one(
        {"store_id": current_user.store_id},
        {"$set": {f"billing_data.{k}": v for k, v in update_dict.items()}}
    )
    
    return {"success": True, "message": "Datos de facturación actualizados"}

@router.get("/billing/payments")
async def get_payment_history(current_user: CurrentUser = Depends(require_admin)):
    """Get payment history for the store - ADMIN ONLY"""
    payments = await db.payments.find(
        {"store_id": current_user.store_id}
    ).sort("date", -1).to_list(100)
    
    return {
        "payments": [
            {
                "id": p.get("id", str(p.get("_id", ""))),
                "date": p.get("date", ""),
                "plan": p.get("plan", ""),
                "plan_name": p.get("plan_name", ""),
                "amount": p.get("amount", 0),
                "status": p.get("status", "pending"),
                "invoice_number": p.get("invoice_number", ""),
                "stripe_invoice_id": p.get("stripe_invoice_id"),
                "stripe_invoice_pdf": p.get("stripe_invoice_pdf"),
                "stripe_payment_intent": p.get("stripe_payment_intent"),
                "type": p.get("type", "subscription"),
            }
            for p in payments
        ]
    }

@router.post("/billing/payments")
async def create_payment_record(
    current_user: CurrentUser = Depends(require_admin)
):
    """
    Create a payment record when plan is activated.
    In production, this would be called by payment gateway webhook.
    """
    store = await db.stores.find_one({"store_id": current_user.store_id})
    if not store:
        raise HTTPException(status_code=404, detail="Tienda no encontrada")
    
    plan_type = store.get("plan_type", "trial")
    if plan_type == "trial":
        raise HTTPException(status_code=400, detail="No hay plan activo para facturar")
    
    plan_info = PLAN_LIMITS.get(plan_type, {})
    
    # Generate invoice number: ALF-YEAR-STOREID-SEQUENCE
    year = datetime.now().year
    last_payment = await db.payments.find_one(
        {"store_id": current_user.store_id},
        sort=[("created_at", -1)]
    )
    sequence = 1
    if last_payment and last_payment.get("invoice_number", "").startswith(f"ALF-{year}"):
        try:
            sequence = int(last_payment["invoice_number"].split("-")[-1]) + 1
        except:
            pass
    
    invoice_number = f"ALF-{year}-{current_user.store_id:04d}-{sequence:04d}"
    
    payment_doc = {
        "id": str(uuid.uuid4()),
        "store_id": current_user.store_id,
        "date": datetime.now(timezone.utc).isoformat(),
        "plan": plan_type,
        "plan_name": plan_info.get("name", plan_type),
        "amount": plan_info.get("price", 0),
        "status": "paid",
        "invoice_number": invoice_number,
        "created_at": datetime.now(timezone.utc).isoformat()
    }
    
    await db.payments.insert_one(payment_doc)
    
    return {
        "success": True,
        "payment_id": payment_doc["id"],
        "invoice_number": invoice_number
    }

@router.get("/billing/invoice/{payment_id}/stripe-url")
async def get_stripe_invoice_url(
    payment_id: str,
    current_user: CurrentUser = Depends(require_admin)
):
    """
    Returns a FRESH Stripe invoice URL (hosted_invoice_url) for the given payment.
    Always calls Stripe live — never serves a stale cached URL.
    hosted_invoice_url is the permanent Stripe-hosted page (does not expire).
    invoice_pdf is a signed S3 URL (expires in hours) — only used as fallback.
    """
    # Find payment record
    payment = await db.payments.find_one({
        "store_id": current_user.store_id,
        "id": payment_id
    })
    if not payment:
        raise HTTPException(status_code=404, detail="Pago no encontrado")

    stripe_invoice_id = payment.get("stripe_invoice_id")

    # Validate: must be a real Stripe invoice ID (starts with "in_")
    if not stripe_invoice_id or not str(stripe_invoice_id).startswith("in_"):
        # No Stripe invoice — local PDF fallback
        return {
            "url": None,
            "type": "local",
            "message": "Esta factura no tiene un documento Stripe asociado. Usa la descarga local.",
        }

    if not stripe_billing.init_stripe():
        return {
            "url": None,
            "type": "error",
            "message": "Estamos recuperando su factura de la plataforma de pagos, por favor reintente en unos segundos.",
        }

    try:
        import stripe as _stripe
        inv = _stripe.Invoice.retrieve(stripe_invoice_id)

        # hosted_invoice_url is PERMANENT and the official customer-facing page
        hosted_url = getattr(inv, "hosted_invoice_url", None) or inv.get("hosted_invoice_url") if hasattr(inv, "get") else None
        # invoice_pdf is a signed S3 URL — use only as last resort
        pdf_url = getattr(inv, "invoice_pdf", None) or (inv.get("invoice_pdf") if hasattr(inv, "get") else None)

        # Refresh invoice number in DB while we're here
        inv_number = getattr(inv, "number", None) or (inv.get("number") if hasattr(inv, "get") else None)
        if inv_number and inv_number != payment.get("invoice_number"):
            await db.payments.update_one(
                {"id": payment_id, "store_id": current_user.store_id},
                {"$set": {"invoice_number": inv_number}}
            )

        if hosted_url:
            return {
                "url": hosted_url,
                "type": "stripe_hosted",
                "invoice_number": inv_number or payment.get("invoice_number"),
            }
        if pdf_url:
            return {
                "url": pdf_url,
                "type": "stripe_pdf",
                "invoice_number": inv_number or payment.get("invoice_number"),
            }

        # Invoice exists in Stripe but URL not ready yet (e.g., draft/open)
        return {
            "url": None,
            "type": "not_ready",
            "message": "Estamos recuperando su factura de la plataforma de pagos, por favor reintente en unos segundos.",
        }

    except Exception as e:
        logger.warning(f"Stripe invoice URL fetch failed for {stripe_invoice_id}: {e}")
        return {
            "url": None,
            "type": "error",
            "message": "Estamos recuperando su factura de la plataforma de pagos, por favor reintente en unos segundos.",
        }


@router.get("/billing/invoice/{payment_id}/download")
async def download_invoice(
    payment_id: str,
    current_user: CurrentUser = Depends(require_admin)
):
    """
    Download invoice PDF — ADMIN ONLY.
    Priority: redirect to Stripe hosted PDF if available, otherwise generate local PDF.
    """
    from bson import ObjectId
    from fastapi.responses import RedirectResponse
    
    # Find payment record
    payment = await db.payments.find_one({
        "store_id": current_user.store_id,
        "id": payment_id
    })
    if not payment:
        try:
            payment = await db.payments.find_one({
                "store_id": current_user.store_id,
                "_id": ObjectId(payment_id)
            })
        except:
            pass
    
    if not payment:
        raise HTTPException(status_code=404, detail="Pago no encontrado")
    
    # ── PRIORITY 1: Serve Stripe's own PDF (guaranteed number match) ──────────
    # Try cached PDF URL first, then fetch live from Stripe API
    stripe_invoice_pdf = payment.get("stripe_invoice_pdf")
    stripe_invoice_id = payment.get("stripe_invoice_id")
    
    if not stripe_invoice_pdf and stripe_invoice_id:
        # Fetch live from Stripe to get the PDF URL
        try:
            if stripe_billing.init_stripe():
                import stripe as _stripe
                inv = _stripe.Invoice.retrieve(stripe_invoice_id)
                stripe_invoice_pdf = inv.invoice_pdf
                # Cache it for next time
                if stripe_invoice_pdf:
                    await db.payments.update_one(
                        {"id": payment_id, "store_id": current_user.store_id},
                        {"$set": {"stripe_invoice_pdf": stripe_invoice_pdf,
                                  "invoice_number": inv.number or payment.get("invoice_number")}}
                    )
        except Exception as e:
            logger.warning(f"Could not fetch Stripe invoice PDF for {stripe_invoice_id}: {e}")
    
    if stripe_invoice_pdf:
        # Redirect directly to Stripe's PDF — number is guaranteed to match
        return RedirectResponse(url=stripe_invoice_pdf, status_code=302)
    
    # ── PRIORITY 2: Generate local PDF (only for records without Stripe invoice) ─
    store = await db.stores.find_one({"store_id": current_user.store_id})
    if not store:
        raise HTTPException(status_code=404, detail="Tienda no encontrada")
    
    billing_data = store.get("billing_data", {})
    
    # Load platform branding/fiscal config from super admin
    fiscal = await get_platform_fiscal_data()
    brand_color = fiscal.get("brand_color") or "#1e40af"
    invoice_footer = fiscal.get("invoice_footer") or ""
    
    # Create PDF directory if not exists
    pdf_dir = Path("/app/backend/invoices")
    pdf_dir.mkdir(exist_ok=True)
    
    # Generate PDF filename
    invoice_number = payment.get("invoice_number", payment_id)
    pdf_filename = f"{invoice_number}.pdf"
    pdf_path = pdf_dir / pdf_filename
    
    # Generate PDF
    doc = SimpleDocTemplate(
        str(pdf_path),
        pagesize=A4,
        rightMargin=2*cm,
        leftMargin=2*cm,
        topMargin=2*cm,
        bottomMargin=2*cm
    )
    
    styles = getSampleStyleSheet()
    story = []
    
    # Title style — uses super admin brand_color
    title_style = ParagraphStyle(
        'Title',
        parent=styles['Heading1'],
        fontSize=24,
        spaceAfter=30,
        textColor=colors.HexColor(brand_color)
    )
    
    # Header
    story.append(Paragraph("FACTURA", title_style))
    story.append(Spacer(1, 20))
    
    # Invoice info
    invoice_info = f"""
    <b>Número de Factura:</b> {invoice_number}<br/>
    <b>Fecha:</b> {payment.get('date', '')[:10]}<br/>
    <b>Estado:</b> {'Pagado' if payment.get('status') == 'paid' else 'Pendiente'}
    """
    story.append(Paragraph(invoice_info, styles['Normal']))
    story.append(Spacer(1, 30))
    
    # Two column layout for fiscal data
    # Emisor (Platform) - loaded from super admin config
    emisor_text = f"""
    <b>EMISOR</b><br/>
    {fiscal.get('company_name', 'N/A')}<br/>
    CIF: {fiscal.get('cif', 'N/A')}<br/>
    {fiscal.get('address', 'N/A')}<br/>
    {fiscal.get('email', '')}
    """
    
    # Receptor (Store)
    store_name = billing_data.get('company_name') or store.get('name', 'N/A')
    store_cif = billing_data.get('cif_nif', 'N/A')
    store_address = billing_data.get('address', 'N/A')
    store_city = billing_data.get('city', '')
    store_postal = billing_data.get('postal_code', '')
    store_full_address = f"{store_address}"
    if store_postal or store_city:
        store_full_address += f", {store_postal} {store_city}"
    
    receptor_text = f"""
    <b>CLIENTE</b><br/>
    {store_name}<br/>
    NIF/CIF: {store_cif}<br/>
    {store_full_address}
    """
    
    # Create table for two columns
    fiscal_data = [[
        Paragraph(emisor_text, styles['Normal']),
        Paragraph(receptor_text, styles['Normal'])
    ]]
    fiscal_table = Table(fiscal_data, colWidths=[8*cm, 8*cm])
    fiscal_table.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('LEFTPADDING', (0, 0), (-1, -1), 0),
        ('RIGHTPADDING', (0, 0), (-1, -1), 0),
    ]))
    story.append(fiscal_table)
    story.append(Spacer(1, 40))
    
    # Invoice details table
    plan_name = payment.get('plan_name', payment.get('plan', 'N/A'))
    amount = payment.get('amount', 0)
    iva = amount * 0.21  # 21% IVA
    total = amount + iva
    
    details_data = [
        ['Concepto', 'Cantidad', 'Precio', 'Total'],
        [f'Suscripción Anual - {plan_name}', '1', f'{amount:.2f} €', f'{amount:.2f} €'],
        ['', '', '', ''],
        ['', '', 'Base Imponible:', f'{amount:.2f} €'],
        ['', '', 'IVA (21%):', f'{iva:.2f} €'],
        ['', '', 'TOTAL:', f'{total:.2f} €'],
    ]
    
    details_table = Table(details_data, colWidths=[8*cm, 2*cm, 3*cm, 3*cm])
    details_table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor(brand_color)),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
        ('ALIGN', (1, 0), (-1, -1), 'RIGHT'),
        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
        ('FONTSIZE', (0, 0), (-1, 0), 11),
        ('BOTTOMPADDING', (0, 0), (-1, 0), 12),
        ('TOPPADDING', (0, 0), (-1, 0), 12),
        ('GRID', (0, 0), (-1, 1), 1, colors.HexColor('#e2e8f0')),
        ('FONTNAME', (2, 3), (2, -1), 'Helvetica-Bold'),
        ('FONTNAME', (3, -1), (3, -1), 'Helvetica-Bold'),
        ('FONTSIZE', (3, -1), (3, -1), 12),
        ('LINEABOVE', (2, 3), (-1, 3), 1, colors.HexColor('#e2e8f0')),
    ]))
    story.append(details_table)
    story.append(Spacer(1, 40))
    
    # Footer — uses super admin invoice_footer + platform company name
    platform_name = fiscal.get('company_name', 'SkiFlow Rental')
    footer_lines = f"""
    <b>Forma de pago:</b> Transferencia bancaria / Tarjeta de crédito<br/><br/>
    """
    if invoice_footer:
        footer_lines += f"{invoice_footer}<br/><br/>"
    footer_lines += f"""
    <i>Esta factura ha sido generada electrónicamente y es válida sin firma.</i><br/>
    <i>{platform_name} - Todos los derechos reservados</i>
    """
    footer_style = ParagraphStyle(
        'Footer',
        parent=styles['Normal'],
        fontSize=9,
        textColor=colors.HexColor('#64748b')
    )
    story.append(Paragraph(footer_lines, footer_style))
    
    # Build PDF
    doc.build(story)
    
    # Return file
    return FileResponse(
        path=str(pdf_path),
        filename=pdf_filename,
        media_type="application/pdf"
    )


# ==================== STORE MANAGEMENT ROUTES (SUPER_ADMIN ONLY) ====================
