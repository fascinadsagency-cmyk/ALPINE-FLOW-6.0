"""
Stripe Billing Module - SkiFlow Rental SaaS
Manages subscriptions, upgrades with proration, and webhook handling.
Uses native Stripe SDK with live keys (NOT emergentintegrations proxy).
"""

import stripe
import os
import logging
import uuid
from datetime import datetime, timezone, timedelta
import email_service

logger = logging.getLogger("stripe_billing")

IVA_RATE = 21.0  # Spain VAT

PLAN_CONFIG = {
    "basic": {
        "name": "SkiFlow Rental - Plan Básico",
        "description": "1,000 artículos, 5,000 clientes, 5 usuarios",
        "base_price_eur": 950,
    },
    "pro": {
        "name": "SkiFlow Rental - Plan PRO",
        "description": "6,000 artículos, 40,000 clientes, 10 usuarios",
        "base_price_eur": 1450,
    },
    "enterprise": {
        "name": "SkiFlow Rental - Plan Enterprise",
        "description": "Artículos y clientes ilimitados, 15 usuarios",
        "base_price_eur": 1950,
    },
}


def init_stripe():
    """Initialize Stripe SDK with live secret key."""
    key = os.environ.get("STRIPE_SECRET_KEY")
    if not key:
        logger.warning("STRIPE_SECRET_KEY not set")
        return False
    stripe.api_key = key
    # Reset api_base in case emergentintegrations changed it
    stripe.api_base = "https://api.stripe.com"
    return True


async def sync_products_and_prices(db):
    """
    Create Stripe Products, Prices, and Tax Rate if they don't exist.
    Stores IDs in MongoDB stripe_config collection for reuse.
    """
    if not init_stripe():
        return None

    config = await db.stripe_config.find_one({"_id": "billing_config"})
    if config and config.get("products_synced"):
        logger.info("Stripe products already synced")
        return config

    logger.info("Syncing Stripe products and prices...")

    # Create Tax Rate for 21% IVA
    tax_rate = stripe.TaxRate.create(
        display_name="IVA",
        description="Impuesto sobre el Valor Añadido (España)",
        percentage=IVA_RATE,
        country="ES",
        inclusive=False,
        active=True,
    )
    logger.info(f"Created tax rate: {tax_rate.id}")

    plans = {}
    for plan_key, plan_data in PLAN_CONFIG.items():
        product = stripe.Product.create(
            name=plan_data["name"],
            description=plan_data["description"],
            metadata={"plan_type": plan_key, "app": "skiflow_rental"},
        )

        # Price is BASE (without IVA). IVA is added at checkout via tax_rate.
        price = stripe.Price.create(
            product=product.id,
            unit_amount=int(plan_data["base_price_eur"] * 100),
            currency="eur",
            recurring={"interval": "year"},
            metadata={"plan_type": plan_key},
        )

        plans[plan_key] = {
            "product_id": product.id,
            "price_id": price.id,
            "base_price": plan_data["base_price_eur"],
        }
        logger.info(f"Created plan {plan_key}: product={product.id}, price={price.id}")

    billing_config = {
        "_id": "billing_config",
        "products_synced": True,
        "tax_rate_id": tax_rate.id,
        "plans": plans,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }

    await db.stripe_config.replace_one(
        {"_id": "billing_config"}, billing_config, upsert=True
    )
    logger.info("Stripe billing config saved to DB")
    return billing_config


async def get_billing_config(db):
    """Get cached billing config from DB."""
    config = await db.stripe_config.find_one({"_id": "billing_config"})
    if not config:
        config = await sync_products_and_prices(db)
    return config


async def get_or_create_stripe_customer(db, store_id, email, store_name):
    """Get existing Stripe customer or create one."""
    store = await db.stores.find_one({"store_id": store_id})
    customer_id = store.get("stripe_customer_id") if store else None

    if customer_id:
        try:
            customer = stripe.Customer.retrieve(customer_id)
            if not customer.get("deleted"):
                return customer_id
        except stripe.error.InvalidRequestError:
            pass

    # Validate email: use provided email only if it looks valid, otherwise try store contact
    valid_email = None
    if email and "@" in email and "." in email.split("@")[-1]:
        valid_email = email
    elif store and store.get("contact", {}).get("email"):
        contact_email = store["contact"]["email"]
        if "@" in contact_email and "." in contact_email.split("@")[-1]:
            valid_email = contact_email

    create_params = {
        "name": store_name or f"Tienda {store_id}",
        "metadata": {"store_id": str(store_id)},
    }
    if valid_email:
        create_params["email"] = valid_email
    
    # Apply unique invoice prefix per customer (Stripe requires unique prefixes)
    try:
        platform_fiscal = await db.platform_config.find_one({"_id": "fiscal_data"})
        invoice_prefix = (platform_fiscal or {}).get("invoice_prefix")
        if invoice_prefix:
            base = invoice_prefix.upper().replace(" ", "")[:8]
            create_params["invoice_prefix"] = f"{base}{store_id:04d}"[:12]
    except Exception:
        pass

    customer = stripe.Customer.create(**create_params)

    await db.stores.update_one(
        {"store_id": store_id},
        {"$set": {"stripe_customer_id": customer.id}},
    )

    return customer.id


async def create_subscription_checkout(db, store_id, plan_type, email, store_name, origin_url, trial_period_days=None):
    """Create a Stripe Checkout Session in subscription mode."""
    if not init_stripe():
        raise ValueError("Stripe not configured")

    config = await get_billing_config(db)
    if not config:
        raise ValueError("Stripe billing not configured")

    plan_data = config["plans"].get(plan_type)
    if not plan_data:
        raise ValueError(f"Plan '{plan_type}' not found")

    customer_id = await get_or_create_stripe_customer(db, store_id, email, store_name)

    origin_url = origin_url.rstrip("/")
    success_url = f"{origin_url}/pago-exitoso?session_id={{CHECKOUT_SESSION_ID}}"
    cancel_url = f"{origin_url}/seleccionar-plan"

    subscription_data = {
        "metadata": {
            "store_id": str(store_id),
            "plan_type": plan_type,
        }
    }
    if trial_period_days and trial_period_days > 0:
        subscription_data["trial_period_days"] = trial_period_days

    session = stripe.checkout.Session.create(
        customer=customer_id,
        payment_method_types=["card"],
        line_items=[
            {
                "price": plan_data["price_id"],
                "quantity": 1,
                "tax_rates": [config["tax_rate_id"]],
            }
        ],
        mode="subscription",
        success_url=success_url,
        cancel_url=cancel_url,
        billing_address_collection="required",
        tax_id_collection={"enabled": True},
        customer_update={"address": "auto", "name": "auto"},
        metadata={
            "store_id": str(store_id),
            "plan_type": plan_type,
        },
        subscription_data=subscription_data,
    )

    return {"checkout_url": session.url, "session_id": session.id}


async def verify_checkout_session(db, session_id):
    """Verify a checkout session and activate the subscription."""
    if not init_stripe():
        raise ValueError("Stripe not configured")

    session = stripe.checkout.Session.retrieve(session_id, expand=["subscription"])

    if session.payment_status != "paid":
        return {
            "status": session.status,
            "payment_status": session.payment_status,
        }

    store_id = int(session.metadata.get("store_id", 0))
    plan_type = session.metadata.get("plan_type")
    subscription = session.subscription

    if store_id and plan_type and subscription:
        await _activate_subscription(db, store_id, plan_type, subscription)

    return {
        "status": "complete",
        "payment_status": "paid",
        "plan_type": plan_type,
        "subscription_id": subscription.id if subscription else None,
    }


async def upgrade_subscription(db, store_id, new_plan_type):
    """
    Upgrade a subscription to a new plan with automatic proration.
    Stripe calculates the prorated amount automatically.
    """
    if not init_stripe():
        raise ValueError("Stripe not configured")

    config = await get_billing_config(db)
    new_plan = config["plans"].get(new_plan_type)
    if not new_plan:
        raise ValueError(f"Plan '{new_plan_type}' not found")

    store = await db.stores.find_one({"store_id": store_id})
    sub_id = store.get("stripe_subscription_id") if store else None

    if not sub_id:
        raise ValueError("No active subscription found")

    subscription = stripe.Subscription.retrieve(sub_id)

    if subscription.status not in ("active", "trialing"):
        raise ValueError(f"Subscription is {subscription.status}, cannot upgrade")

    # Modify subscription with proration
    updated = stripe.Subscription.modify(
        sub_id,
        items=[
            {
                "id": subscription["items"]["data"][0].id,
                "price": new_plan["price_id"],
                "tax_rates": [config["tax_rate_id"]],
            }
        ],
        proration_behavior="create_prorations",
        metadata={
            "store_id": str(store_id),
            "plan_type": new_plan_type,
        },
    )

    # Update store plan immediately
    from helpers import PLAN_LIMITS
    plan_info = PLAN_LIMITS.get(new_plan_type, {})

    await db.stores.update_one(
        {"store_id": store_id},
        {
            "$set": {
                "plan_type": new_plan_type,
                "plan_activated_at": datetime.now(timezone.utc).isoformat(),
                "plan_expires_at": datetime.fromtimestamp(
                    updated.current_period_end, tz=timezone.utc
                ).isoformat(),
                "stripe_subscription_id": updated.id,
                "status": "active",
                "settings.max_items": plan_info.get("max_items", 3000),
                "settings.max_customers": plan_info.get("max_customers", 10000),
                "settings.max_users": plan_info.get("max_users", 10),
            }
        },
    )

    # Calculate proration amount
    upcoming = stripe.Invoice.upcoming(subscription=sub_id)
    proration_amount = upcoming.amount_due / 100  # Convert from cents

    return {
        "subscription_id": updated.id,
        "new_plan": new_plan_type,
        "proration_amount": proration_amount,
        "current_period_end": datetime.fromtimestamp(
            updated.current_period_end, tz=timezone.utc
        ).isoformat(),
    }


async def cancel_subscription(db, store_id):
    """Cancel subscription at end of billing period (cancel_at_period_end=True). Never cancels immediately."""
    if not init_stripe():
        raise ValueError("Stripe not configured")

    store = await db.stores.find_one({"store_id": store_id})
    sub_id = store.get("stripe_subscription_id") if store else None

    if not sub_id:
        raise ValueError("No se encontró ninguna suscripción activa en Atlas. Contacta con soporte.")

    # Verify subscription exists and is cancellable
    try:
        subscription = stripe.Subscription.retrieve(sub_id)
    except stripe.error.InvalidRequestError as e:
        raise ValueError(f"La suscripción '{sub_id}' no existe en Stripe: {e.user_message or str(e)}")

    if subscription.status == "canceled":
        raise ValueError("Esta suscripción ya está cancelada en Stripe.")
    if subscription.status not in ("active", "trialing", "past_due"):
        raise ValueError(f"La suscripción está en estado '{subscription.status}' y no puede cancelarse desde aquí. Contacta con soporte.")

    # Schedule cancellation at period end — NEVER immediate deletion
    try:
        updated = stripe.Subscription.modify(sub_id, cancel_at_period_end=True)
    except stripe.error.StripeError as e:
        raise ValueError(f"Error de Stripe al cancelar: {getattr(e, 'user_message', None) or str(e)}")

    period_end = datetime.fromtimestamp(updated.current_period_end, tz=timezone.utc)

    # Save cancellation state + ends_at — do NOT set status=inactive
    await db.stores.update_one(
        {"store_id": store_id},
        {"$set": {
            "subscription_cancel_at_period_end": True,
            "subscription_ends_at": period_end.isoformat(),
        }},
    )

    # Send cancellation confirmation email
    admin = await db.users.find_one({"store_id": store_id, "role": "admin"})
    if admin:
        try:
            await email_service.send_email(db, "subscription_cancelled", admin["username"], {
                "shop_name": store.get("name", ""),
                "plan_name": store.get("plan_type", "").capitalize(),
                "access_end_date": period_end.strftime("%d de %B de %Y"),
            })
        except Exception as mail_err:
            logger.warning(f"Cancel email failed: {mail_err}")

    return {
        "subscription_id": updated.id,
        "cancel_at_period_end": True,
        "current_period_end": period_end.isoformat(),
    }


async def reactivate_subscription(db, store_id):
    """Remove cancel_at_period_end so subscription renews normally."""
    if not init_stripe():
        raise ValueError("Stripe no configurado")

    store = await db.stores.find_one({"store_id": store_id})
    sub_id = store.get("stripe_subscription_id") if store else None

    if not sub_id:
        raise ValueError("No hay suscripción activa de Stripe")

    updated = stripe.Subscription.modify(sub_id, cancel_at_period_end=False)
    period_end = datetime.fromtimestamp(updated.current_period_end, tz=timezone.utc)

    await db.stores.update_one(
        {"store_id": store_id},
        {"$set": {"subscription_cancel_at_period_end": False}},
    )

    return {
        "subscription_id": updated.id,
        "cancel_at_period_end": False,
        "current_period_end": period_end.isoformat(),
    }


async def get_subscription_status(db, store_id):
    """Get current subscription status from Stripe."""
    store = await db.stores.find_one({"store_id": store_id})
    if not store:
        return None

    sub_id = store.get("stripe_subscription_id")
    if not sub_id:
        return {
            "has_subscription": False,
            "plan_type": store.get("plan_type", "trial"),
            "status": store.get("status", "trial"),
        }

    if not init_stripe():
        # Fallback to DB values when Stripe is not configured
        return {
            "has_subscription": True,
            "plan_type": store.get("plan_type"),
            "status": "unknown",
            "cancel_at_period_end": store.get("subscription_cancel_at_period_end", False),
            "current_period_end": store.get("plan_expires_at"),
        }

    try:
        subscription = stripe.Subscription.retrieve(sub_id)
        cancel_pending = getattr(subscription, 'cancel_at_period_end', False)
        sub_status = getattr(subscription, 'status', 'unknown')

        # Stripe SDK v7+: 'current_period_end' no longer exists on subscription objects.
        # Use 'cancel_at' (the scheduled cancellation timestamp) when cancel_at_period_end=True,
        # otherwise use 'billing_cycle_anchor' as next renewal reference, or fall back to DB.
        period_end_ts = None
        cancel_at_ts = getattr(subscription, 'cancel_at', None)
        billing_anchor_ts = getattr(subscription, 'billing_cycle_anchor', None)
        plan_expires_db = store.get('subscription_ends_at') or store.get('plan_expires_at')

        if cancel_pending and cancel_at_ts:
            period_end_ts = cancel_at_ts          # end = scheduled cancellation date
        elif billing_anchor_ts:
            period_end_ts = billing_anchor_ts     # end = next renewal anchor
        
        period_end_iso = (
            datetime.fromtimestamp(period_end_ts, tz=timezone.utc).isoformat()
            if period_end_ts else plan_expires_db or ""
        )

        result = {
            "has_subscription": True,
            "subscription_id": subscription.id,
            "status": sub_status,
            "plan_type": store.get("plan_type"),
            "cancel_at_period_end": cancel_pending,
            "current_period_end": period_end_iso,
        }
        return result
    except stripe.error.InvalidRequestError:
        return {
            "has_subscription": False,
            "plan_type": store.get("plan_type", "trial"),
            "status": "expired",
            "cancel_at_period_end": store.get("subscription_cancel_at_period_end", False),
            "current_period_end": store.get("subscription_ends_at") or store.get("plan_expires_at", ""),
        }


async def _activate_subscription(db, store_id, plan_type, subscription, session_id=None):
    """Internal: activate subscription on the store after successful payment."""
    from helpers import PLAN_LIMITS
    plan_info = PLAN_LIMITS.get(plan_type, {})

    sub_id = subscription.id if hasattr(subscription, "id") else str(subscription)

    # Get full subscription object if we only have ID
    if isinstance(subscription, str):
        subscription = stripe.Subscription.retrieve(subscription)

    # PREVENT DUPLICATES: Atomic check using session_id OR subscription_id
    duplicate_filter = {"store_id": store_id, "status": "paid"}
    if session_id:
        duplicate_filter["session_id"] = session_id
    else:
        duplicate_filter["stripe_subscription_id"] = sub_id
    
    existing_payment = await db.payments.find_one(duplicate_filter)
    if existing_payment:
        logger.info(f"Subscription {sub_id} already activated for store {store_id}, skipping duplicate")
        return

    # Get period end
    period_end_ts = getattr(subscription, 'current_period_end', None)
    if period_end_ts is None:
        period_end_ts = subscription.get('current_period_end') if hasattr(subscription, 'get') else None
    
    if period_end_ts:
        period_end = datetime.fromtimestamp(period_end_ts, tz=timezone.utc).isoformat()
    else:
        period_end = (datetime.now(timezone.utc) + timedelta(days=365)).isoformat()

    # Build store update
    store_update = {
        "plan_type": plan_type,
        "plan_activated_at": datetime.now(timezone.utc).isoformat(),
        "plan_expires_at": period_end,
        "stripe_subscription_id": sub_id,
        "subscription_cancel_at_period_end": False,
        "status": "active",
        "settings.max_items": plan_info.get("max_items", 3000),
        "settings.max_customers": plan_info.get("max_customers", 10000),
        "settings.max_users": plan_info.get("max_users", 10),
    }
    
    # Fetch billing data from Stripe customer and LOCK it
    # Store in billing_data.* and billing_locked (matching frontend reads)
    try:
        customer_id = getattr(subscription, 'customer', None)
        if customer_id:
            customer = stripe.Customer.retrieve(customer_id, expand=["tax_ids"])
            
            if customer.get("name"):
                store_update["billing_data.company_name"] = customer["name"]
            if customer.get("email"):
                store_update["billing_data.email"] = customer["email"]
            
            addr = customer.get("address") or {}
            if addr.get("line1"):
                parts = [addr.get("line1", "")]
                if addr.get("line2"):
                    parts.append(addr["line2"])
                store_update["billing_data.address"] = ", ".join(parts)
            if addr.get("city"):
                store_update["billing_data.city"] = addr["city"]
            if addr.get("postal_code"):
                store_update["billing_data.postal_code"] = addr["postal_code"]
            if addr.get("country"):
                store_update["billing_data.country"] = addr["country"]
            
            tax_ids = customer.tax_ids.data if hasattr(customer, "tax_ids") and customer.tax_ids else []
            if tax_ids:
                store_update["billing_data.cif_nif"] = tax_ids[0].value
            
            store_update["billing_locked"] = True
            logger.info(f"Billing data synced and locked for store {store_id}")
    except Exception as e:
        logger.warning(f"Could not fetch billing data from Stripe: {e}")

    await db.stores.update_one(
        {"store_id": store_id},
        {
            "$set": store_update,
            "$unset": {"trial_start_date": ""},
        },
    )

    # Get the REAL invoice number from Stripe
    import uuid
    stripe_invoice_number = None
    stripe_invoice_id = None
    try:
        customer_id = getattr(subscription, 'customer', None)
        if customer_id:
            invoices = stripe.Invoice.list(customer=customer_id, subscription=sub_id, limit=1)
            if invoices.data:
                stripe_invoice_number = invoices.data[0].number
                stripe_invoice_id = invoices.data[0].id
    except Exception as e:
        logger.warning(f"Could not fetch Stripe invoice number: {e}")
    
    invoice_number = stripe_invoice_number or f"ALF-{datetime.now().year}-{store_id:04d}-{uuid.uuid4().hex[:4].upper()}"
    
    try:
        amount = subscription["items"]["data"][0]["price"]["unit_amount"] / 100
    except (KeyError, TypeError, IndexError):
        try:
            amount = subscription.items.data[0].price.unit_amount / 100
        except Exception:
            config = await get_billing_config(db)
            plan_data = config.get("plans", {}).get(plan_type, {})
            amount = plan_data.get("base_price", 0)

    # Use update_one with upsert to prevent race-condition duplicates
    store_doc = await db.stores.find_one({"store_id": store_id}, {"name": 1, "_id": 0})
    store_name = store_doc.get("name", f"Tienda {store_id}") if store_doc else f"Tienda {store_id}"
    payment_key = {"store_id": store_id, "stripe_subscription_id": sub_id, "type": "subscription"}
    await db.payments.update_one(
        payment_key,
        {"$setOnInsert": {
            "id": str(uuid.uuid4()),
            "store_id": store_id,
            "store_name": store_name,
            "date": datetime.now(timezone.utc).isoformat(),
            "plan": plan_type,
            "plan_name": plan_info.get("name", plan_type),
            "amount": amount,
            "iva_rate": IVA_RATE,
            "iva_amount": round(amount * IVA_RATE / 100, 2),
            "total_with_iva": round(amount * (1 + IVA_RATE / 100), 2),
            "status": "paid",
            "invoice_number": invoice_number,
            "stripe_invoice_id": stripe_invoice_id,
            "stripe_subscription_id": sub_id,
            "session_id": session_id,
            "type": "subscription",
            "created_at": datetime.now(timezone.utc).isoformat(),
        }},
        upsert=True
    )


async def handle_webhook_event(db, payload, sig_header):
    """Handle Stripe webhook events for billing."""
    webhook_secret = os.environ.get("STRIPE_WEBHOOK_SECRET")

    if webhook_secret:
        event = stripe.Webhook.construct_event(payload, sig_header, webhook_secret)
    else:
        import json
        event = stripe.Event.construct_from(json.loads(payload), stripe.api_key)

    event_type = event.type
    data = event.data.object

    logger.info(f"Stripe webhook event: {event_type}")

    if event_type == "checkout.session.completed":
        if data.mode == "subscription":
            store_id = int(data.metadata.get("store_id", 0))
            plan_type = data.metadata.get("plan_type")
            sub_id = data.subscription
            checkout_session_id = data.id

            if store_id and plan_type and sub_id:
                subscription = stripe.Subscription.retrieve(sub_id)
                await _activate_subscription(db, store_id, plan_type, subscription, session_id=checkout_session_id)

                # Send welcome/upgrade email
                store = await db.stores.find_one({"store_id": store_id})
                if store:
                    admin = await db.users.find_one({"store_id": store_id, "role": "admin"})
                    if admin:
                        period_end = datetime.fromtimestamp(subscription.current_period_end, tz=timezone.utc)
                        await email_service.send_email(db, "welcome_saas", admin["username"], {
                            "shop_name": store.get("name", ""),
                            "plan_name": plan_type.capitalize(),
                            "trial_end_date": period_end.strftime("%d de %B de %Y"),
                            "login_url": os.environ.get("FRONTEND_URL", "https://skiflowrental.com/login"),
                        })

    elif event_type == "customer.subscription.updated":
        sub_id = data.id  # Always use the real subscription ID from the event
        store_id_str = data.metadata.get("store_id")
        plan_type = data.metadata.get("plan_type")

        # Always try to find the store — either by metadata or by current subscription_id
        if store_id_str:
            store = await db.stores.find_one({"store_id": int(store_id_str)})
        else:
            store = await db.stores.find_one({"stripe_subscription_id": sub_id})

        if store and plan_type:
            from helpers import PLAN_LIMITS
            plan_info = PLAN_LIMITS.get(plan_type, {})
            period_end_ts = getattr(data, 'current_period_end', None)
            period_end = datetime.fromtimestamp(period_end_ts, tz=timezone.utc).isoformat() if period_end_ts else None

            update_fields = {
                "plan_type": plan_type,
                "status": "active",
                "stripe_subscription_id": sub_id,  # Always sync the subscription ID
                "settings.max_items": plan_info.get("max_items", 3000),
                "settings.max_customers": plan_info.get("max_customers", 10000),
                "settings.max_users": plan_info.get("max_users", 10),
            }
            if period_end:
                update_fields["plan_expires_at"] = period_end

            await db.stores.update_one(
                {"store_id": store["store_id"]},
                {"$set": update_fields}
            )
        elif store and not plan_type:
            # Subscription updated without plan metadata — just sync ID and period
            period_end_ts = getattr(data, 'current_period_end', None)
            period_end = datetime.fromtimestamp(period_end_ts, tz=timezone.utc).isoformat() if period_end_ts else None
            sync_fields = {"stripe_subscription_id": sub_id}
            if period_end:
                sync_fields["plan_expires_at"] = period_end
            # Also sync cancel_at_period_end from Stripe
            cancel_at = getattr(data, 'cancel_at_period_end', None)
            if cancel_at is not None:
                sync_fields["subscription_cancel_at_period_end"] = cancel_at
            await db.stores.update_one({"store_id": store["store_id"]}, {"$set": sync_fields})

    elif event_type == "customer.subscription.deleted":
        store_id_str = data.metadata.get("store_id")
        if store_id_str:
            store_id = int(store_id_str)
            await db.stores.update_one(
                {"store_id": store_id},
                {
                    "$set": {
                        "plan_type": "trial",
                        "status": "expired",
                        "stripe_subscription_id": None,
                        "subscription_cancel_at_period_end": False,
                    }
                },
            )

    elif event_type == "invoice.paid":
        sub_id = data.subscription
        if sub_id:
            store = await db.stores.find_one({"stripe_subscription_id": sub_id})
            if store:
                subscription = stripe.Subscription.retrieve(sub_id)
                period_end = datetime.fromtimestamp(subscription.current_period_end, tz=timezone.utc)
                await db.stores.update_one(
                    {"store_id": store["store_id"]},
                    {
                        "$set": {
                            "plan_expires_at": period_end.isoformat(),
                            "status": "active",
                        }
                    },
                )

                # ── RECORD RENEWAL PAYMENT with Stripe's own invoice_number ──
                # Only record if this is a renewal (not the initial activation already handled)
                stripe_inv_number = getattr(data, "number", None)
                stripe_inv_id = getattr(data, "id", None)
                stripe_inv_pdf = getattr(data, "invoice_pdf", None)
                stripe_pi_id = getattr(data, "payment_intent", None)
                if isinstance(stripe_pi_id, object) and hasattr(stripe_pi_id, "id"):
                    stripe_pi_id = stripe_pi_id.id
                amount_paid = (getattr(data, "amount_paid", 0) or 0) / 100

                if stripe_inv_number and amount_paid > 0:
                    from helpers import PLAN_LIMITS
                    plan_type = store.get("plan_type", "")
                    plan_info = PLAN_LIMITS.get(plan_type, {})
                    store_id = store["store_id"]
                    store_name = store.get("name", f"Tienda {store_id}")
                    # Upsert: prevents duplicates on webhook retries
                    await db.payments.update_one(
                        {"store_id": store_id, "stripe_invoice_id": stripe_inv_id},
                        {"$setOnInsert": {
                            "id": str(uuid.uuid4()),
                            "store_id": store_id,
                            "store_name": store_name,
                            "date": datetime.now(timezone.utc).isoformat(),
                            "plan": plan_type,
                            "plan_name": plan_info.get("name", plan_type),
                            "amount": amount_paid,
                            "iva_rate": IVA_RATE,
                            "iva_amount": round(amount_paid * IVA_RATE / 100, 2),
                            "total_with_iva": round(amount_paid * (1 + IVA_RATE / 100), 2),
                            "status": "paid",
                            "invoice_number": stripe_inv_number,
                            "stripe_invoice_id": stripe_inv_id,
                            "stripe_invoice_pdf": stripe_inv_pdf,
                            "stripe_payment_intent": stripe_pi_id,
                            "stripe_subscription_id": sub_id,
                            "type": "renewal",
                            "created_at": datetime.now(timezone.utc).isoformat(),
                        }},
                        upsert=True
                    )
                else:
                    # Update existing record if invoice_number is now available (e.g., finalized after create)
                    if stripe_inv_id and stripe_inv_number:
                        await db.payments.update_one(
                            {"stripe_invoice_id": stripe_inv_id, "store_id": store["store_id"]},
                            {"$set": {
                                "invoice_number": stripe_inv_number,
                                "stripe_invoice_pdf": stripe_inv_pdf,
                                "stripe_payment_intent": stripe_pi_id,
                                "status": "paid",
                            }}
                        )

                # Send invoice_paid email
                admin = await db.users.find_one({"store_id": store["store_id"], "role": "admin"})
                if admin:
                    invoice_url = getattr(data, "hosted_invoice_url", None) or getattr(data, "invoice_pdf", None) or ""
                    amount = f"{amount_paid:,.2f} EUR".replace(",", ".")
                    await email_service.send_email(db, "invoice_paid", admin["username"], {
                        "shop_name": store.get("name", ""),
                        "plan_name": store.get("plan_type", "").capitalize(),
                        "amount_paid": amount,
                        "next_billing_date": period_end.strftime("%d de %B de %Y"),
                        "invoice_url": invoice_url,
                    })

    elif event_type == "invoice.payment_failed":
        sub_id = data.subscription
        if sub_id:
            store = await db.stores.find_one({"stripe_subscription_id": sub_id})
            if store:
                await db.stores.update_one(
                    {"store_id": store["store_id"]},
                    {"$set": {"status": "payment_failed"}},
                )
                # Send payment_failed email
                admin = await db.users.find_one({"store_id": store["store_id"], "role": "admin"})
                if admin:
                    amount = f"{(data.amount_due or 0) / 100:,.2f} EUR".replace(",", ".")
                    await email_service.send_email(db, "payment_failed", admin["username"], {
                        "shop_name": store.get("name", ""),
                        "plan_name": store.get("plan_type", "").capitalize(),
                        "amount_due": amount,
                        "retry_date": "En los proximos dias",
                        "update_payment_url": os.environ.get("FRONTEND_URL", "https://skiflowrental.com") + "/facturacion",
                    })

    return {"received": True, "event_type": event_type}
