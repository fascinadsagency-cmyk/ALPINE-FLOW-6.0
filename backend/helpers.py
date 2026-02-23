# -*- coding: utf-8 -*-
import re
import uuid
import bcrypt
import logging
from datetime import datetime, timezone, timedelta
from fastapi import HTTPException
from database import db
from multitenant import CurrentUser, create_token as mt_create_token

logger = logging.getLogger(__name__)

# ==================== PLAN DEFINITIONS ====================
PLAN_LIMITS = {
    "trial": {
        "name": "Free Trial",
        "max_items": 999999,
        "max_customers": 999999,
        "max_users": 999,
        "price": 0,
        "duration_days": 15
    },
    "basic": {
        "name": "Plan Basico",
        "max_items": 1000,
        "max_customers": 5000,
        "max_users": 5,
        "price": 950,
        "stripe_price_id": "price_basic_annual"
    },
    "pro": {
        "name": "Plan PRO",
        "max_items": 6000,
        "max_customers": 40000,
        "max_users": 10,
        "price": 1450,
        "stripe_price_id": "price_pro_annual"
    },
    "enterprise": {
        "name": "Plan Enterprise",
        "max_items": 999999,
        "max_customers": 999999,
        "max_users": 15,
        "price": 1950,
        "stripe_price_id": "price_enterprise_annual"
    }
}

# ==================== AUTH HELPERS ====================

def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')

def verify_password(plain: str, hashed: str) -> bool:
    return bcrypt.checkpw(plain.encode('utf-8'), hashed.encode('utf-8'))

create_token = mt_create_token

# ==================== PLAN HELPERS ====================

def get_plan_limits(store: dict) -> dict:
    plan_name = store.get("plan") or store.get("plan_type", "trial")
    if plan_name not in PLAN_LIMITS:
        plan_name = "trial"
    plan_info = dict(PLAN_LIMITS[plan_name])  # Always fresh copy
    # For trial plans: always return the full plan limits (unlimited).
    # Stored settings may have incorrect/old values — never allow them to restrict a trial store.
    if plan_name == "trial":
        return plan_info
    # For paid plans: allow custom overrides stored in settings (e.g. admin granting extra capacity)
    settings = store.get("settings", {})
    if settings.get("max_users"):
        plan_info["max_users"] = settings["max_users"]
    if settings.get("max_items"):
        plan_info["max_items"] = settings["max_items"]
    if settings.get("max_customers"):
        plan_info["max_customers"] = settings["max_customers"]
    return plan_info

async def check_plan_limit(current_user, limit_type: str):
    store = await db.stores.find_one({"store_id": current_user.store_id})
    if not store:
        return
    plan_info = get_plan_limits(store)
    plan_type = store.get("plan") or store.get("plan_type", "trial")
    if plan_type == "trial":
        # Block immediately if trial was explicitly cancelled
        if store.get("trial_cancelled"):
            raise HTTPException(status_code=403, detail="Tu periodo de prueba ha sido cancelado. Por favor, selecciona un plan para continuar.")
        trial_start = store.get("trial_start_date")
        if trial_start:
            if isinstance(trial_start, str):
                trial_start_dt = datetime.fromisoformat(trial_start.replace('Z', '+00:00'))
            else:
                trial_start_dt = trial_start
            if (datetime.now(timezone.utc) - trial_start_dt).days > 14:
                raise HTTPException(status_code=403, detail="Tu periodo de prueba ha expirado. Por favor, selecciona un plan para continuar.")
    store_filter = current_user.get_store_filter()
    limit_map = {
        'items': ('max_items', 999999, db.items),
        'customers': ('max_customers', 999999, db.customers),
        'users': ('max_users', 999, db.users),
    }
    key, unlimited_val, collection = limit_map[limit_type]
    max_val = plan_info[key]
    if max_val >= unlimited_val:
        return
    current_count = await collection.count_documents(store_filter)
    if current_count >= max_val:
        raise HTTPException(
            status_code=403,
            detail={
                "error": "PLAN_LIMIT_EXCEEDED",
                "limit_type": limit_type,
                "current_count": current_count,
                "max_allowed": max_val,
                "plan_name": plan_info["name"],
                "plan_type": plan_type,
                "message": f"Limite de {limit_type} alcanzado ({max_val}). Actualiza tu plan para anadir mas."
            }
        )

# ==================== TYPE MANAGEMENT HELPERS ====================

def normalize_type_name(type_name: str) -> str:
    """Normalize type name for consistent storage.
    IMPORTANT: UTF-8 safe — does NOT strip or replace Spanish characters (ñ, á, é, í, ó, ú, ü).
    Only normalizes whitespace. Preserves original casing and all Unicode characters.
    """
    if not type_name:
        return ""
    normalized = type_name.strip()
    normalized = re.sub(r'\s+', ' ', normalized)
    return normalized

def format_type_label(normalized_value: str) -> str:
    return normalized_value.replace('_', ' ').title()

async def ensure_type_and_tariff_exist(store_id: int, type_name: str) -> dict:
    normalized = normalize_type_name(type_name)
    if not normalized:
        normalized = "general"
    store_filter = {"store_id": store_id}
    existing_type = await db.item_types.find_one({**store_filter, "value": normalized})
    if not existing_type:
        type_doc = {
            "id": str(uuid.uuid4()),
            "store_id": store_id,
            "value": normalized,
            "label": format_type_label(normalized),
            "created_at": datetime.now(timezone.utc).isoformat()
        }
        await db.item_types.insert_one(type_doc)
        logger.info(f"Auto-created type '{normalized}' for store {store_id}")
    existing_tariff = await db.tariffs.find_one({**store_filter, "item_type": normalized})
    if not existing_tariff:
        tariff_id = str(uuid.uuid4())
        tariff_doc = {
            "id": tariff_id,
            "store_id": store_id,
            "item_type": normalized,
            "daily_rate": 0.0,
            "deposit": 0.0,
            "name": format_type_label(normalized),
            "created_at": datetime.now(timezone.utc).isoformat()
        }
        await db.tariffs.insert_one(tariff_doc)
        logger.info(f"Auto-created tariff for type '{normalized}' with price 0 for store {store_id}")
        return {"normalized_type": normalized, "tariff_id": tariff_id, "daily_rate": 0.0}
    return {
        "normalized_type": normalized,
        "tariff_id": existing_tariff.get("id", ""),
        "daily_rate": existing_tariff.get("daily_rate", 0.0)
    }

async def auto_cleanup_empty_type(store_id: int, type_value: str):
    if not type_value:
        return
    normalized = normalize_type_name(type_value)
    store_filter = {"store_id": store_id}
    remaining_items = await db.items.count_documents({
        **store_filter, "item_type": normalized, "status": {"$nin": ["deleted"]}
    })
    if remaining_items == 0:
        type_deleted = await db.item_types.delete_one({**store_filter, "value": normalized})
        tariff_deleted = await db.tariffs.delete_one({**store_filter, "item_type": normalized})
        if type_deleted.deleted_count > 0 or tariff_deleted.deleted_count > 0:
            logger.info(f"Auto-cleanup: Removed empty type '{normalized}' from store {store_id}")

async def sync_item_types_from_inventory(store_id: int) -> dict:
    store_filter = {"store_id": store_id}
    inventory_types = await db.items.distinct("item_type", store_filter)
    inventory_types = [t for t in inventory_types if t and t.strip()]
    existing_type_docs = await db.item_types.find(store_filter, {"_id": 0, "value": 1}).to_list(5000)
    existing_type_values = {doc["value"] for doc in existing_type_docs}
    missing_types = [t for t in inventory_types if t not in existing_type_values]
    created_count = 0
    for type_value in missing_types:
        type_doc = {
            "id": str(uuid.uuid4()),
            "store_id": store_id,
            "value": type_value,
            "label": format_type_label(type_value),
            "is_default": False,
            "created_at": datetime.now(timezone.utc).isoformat()
        }
        await db.item_types.insert_one(type_doc)
        tariff_exists = await db.tariffs.find_one({**store_filter, "item_type": type_value})
        if not tariff_exists:
            tariff_doc = {
                "id": str(uuid.uuid4()),
                "store_id": store_id,
                "item_type": type_value,
                "daily_rate": 0.0,
                "deposit": 0.0,
                "name": format_type_label(type_value),
                "created_at": datetime.now(timezone.utc).isoformat()
            }
            await db.tariffs.insert_one(tariff_doc)
        created_count += 1
        logger.info(f"Self-healing: Created type+tariff '{type_value}' for store {store_id}")
    return {
        "inventory_types_count": len(inventory_types),
        "existing_types_count": len(existing_type_values),
        "created_count": created_count,
        "synced": True
    }

# ==================== RENTAL HELPERS ====================

def calculate_days(start_date: str, end_date: str) -> int:
    start = datetime.fromisoformat(start_date.split('T')[0])
    end = datetime.fromisoformat(end_date.split('T')[0])
    return max(1, (end - start).days + 1)

# ==================== PAYMENT METHOD HELPERS ====================

PAID_METHODS = ["cash", "card", "online", "deposit", "other"]
UNPAID_METHODS = ["pending"]

PAYMENT_METHOD_LABELS = {
    "cash": "Efectivo",
    "card": "Tarjeta",
    "online": "Pago Online",
    "deposit": "Deposito",
    "other": "Otro",
    "pending": "Pendiente"
}

def is_paid_method(method: str) -> bool:
    return method in PAID_METHODS

def is_unpaid_method(method: str) -> bool:
    return method in UNPAID_METHODS

# ==================== TARIFF CALCULATION HELPERS ====================

def _get_pack_price(pack, days):
    if not pack or not days or days <= 0:
        return 0
    if days <= 10:
        return pack.get(f"day_{days}") or pack.get("day_1") or 0
    if days > 10 and pack.get("day_11_plus"):
        base10 = pack.get("day_10") or pack.get("day_9") or pack.get("day_8") or pack.get("day_7") or 0
        return base10 + (days - 10) * pack.get("day_11_plus", 0)
    return pack.get("day_1") or 0

def _get_tariff_price(tariffs, item_type, days):
    tariff = next((t for t in tariffs if t.get("item_type", "").lower() == (item_type or "").lower()), None)
    if not tariff:
        return 0
    if days <= 10:
        return tariff.get(f"day_{days}") or tariff.get("day_1") or 0
    return tariff.get("day_11_plus") or tariff.get("day_1") or 0

def calculate_tariff_price_backend(item_types, days, packs, tariffs):
    if not days or days <= 0 or not item_types:
        return 0
    normalized = [t.lower() for t in item_types if t]
    type_counts = {}
    for t in normalized:
        type_counts[t] = type_counts.get(t, 0) + 1
    total_pack_price = 0
    used_types = {}
    if packs:
        sorted_packs = sorted(packs, key=lambda p: len(p.get("items", [])), reverse=True)
        for pack in sorted_packs:
            pack_items = pack.get("items", [])
            if not pack_items:
                continue
            required = {}
            for t in pack_items:
                required[t.lower()] = required.get(t.lower(), 0) + 1
            can_form = True
            while can_form:
                for ptype, req in required.items():
                    avail = type_counts.get(ptype, 0) - used_types.get(ptype, 0)
                    if avail < req:
                        can_form = False
                        break
                if can_form:
                    total_pack_price += _get_pack_price(pack, days)
                    for ptype, req in required.items():
                        used_types[ptype] = used_types.get(ptype, 0) + req
    loose_price = 0
    for t, count in type_counts.items():
        remaining = count - used_types.get(t, 0)
        if remaining > 0:
            loose_price += remaining * _get_tariff_price(tariffs, t, days)
    return total_pack_price + loose_price

# ==================== CASH HELPERS ====================

async def get_next_operation_number(store_id: int = None):
    counter_id = f"operation_number_store_{store_id}" if store_id else "operation_number"
    counter = await db.counters.find_one_and_update(
        {"_id": counter_id},
        {"$inc": {"sequence": 1}},
        upsert=True,
        return_document=True
    )
    sequence = counter.get("sequence", 1)
    return f"A{sequence:06d}"

async def get_next_closure_number(date: str) -> int:
    pipeline = [
        {"$match": {"date": date}},
        {"$group": {"_id": None, "max_number": {"$max": "$closure_number"}}}
    ]
    result = await db.cash_closings.aggregate(pipeline).to_list(1)
    if result and result[0].get("max_number"):
        return result[0]["max_number"] + 1
    return 1

async def auto_close_stale_sessions(store_id: int = None):
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    query = {"status": "open", "date": {"$lt": today}}
    if store_id is not None:
        query["store_id"] = store_id
    stale_sessions = await db.cash_sessions.find(query, {"_id": 0}).to_list(500)
    if not stale_sessions:
        return 0
    closed_count = 0
    for session in stale_sessions:
        try:
            session_id = session["id"]
            session_date = session["date"]
            session_store_id = session.get("store_id")
            opening_balance = session.get("opening_balance", 0)
            pipeline = [
                {"$match": {"session_id": session_id}},
                {"$group": {
                    "_id": {"movement_type": "$movement_type", "payment_method": "$payment_method"},
                    "total": {"$sum": "$amount"},
                    "count": {"$sum": 1}
                }}
            ]
            results = await db.cash_movements.aggregate(pipeline).to_list(500)
            by_method = {
                "cash": {"income": 0, "expense": 0, "refund": 0},
                "card": {"income": 0, "expense": 0, "refund": 0}
            }
            movements_count = 0
            for r in results:
                movement_type = r["_id"]["movement_type"]
                payment_method = r["_id"]["payment_method"] or "cash"
                amount = r["total"]
                movements_count += r["count"]
                if payment_method not in by_method:
                    by_method[payment_method] = {"income": 0, "expense": 0, "refund": 0}
                if movement_type == "income":
                    by_method[payment_method]["income"] += amount
                elif movement_type == "expense":
                    by_method[payment_method]["expense"] += amount
                elif movement_type == "refund":
                    by_method[payment_method]["refund"] += amount
            ingresos_brutos = sum(m["income"] for m in by_method.values())
            total_gastos = sum(m["expense"] for m in by_method.values())
            total_devoluciones = sum(m["refund"] for m in by_method.values())
            total_salidas = total_gastos + total_devoluciones
            balance_neto_dia = ingresos_brutos - total_salidas
            cash_data = by_method.get("cash", {"income": 0, "expense": 0, "refund": 0})
            efectivo_esperado = opening_balance + cash_data["income"] - cash_data["expense"] - cash_data["refund"]
            card_data = by_method.get("card", {"income": 0, "expense": 0, "refund": 0})
            tarjeta_esperada = card_data["income"] - card_data["expense"] - card_data["refund"]
            closing_time = f"{session_date}T23:59:59+00:00"
            closing_id = str(uuid.uuid4())
            closing_doc = {
                "id": closing_id,
                "store_id": session_store_id,
                "date": session_date,
                "session_id": session_id,
                "opening_balance": opening_balance,
                "ingresos_brutos": round(ingresos_brutos, 2),
                "total_salidas": round(total_salidas, 2),
                "balance_neto_dia": round(balance_neto_dia, 2),
                "expected_cash": round(efectivo_esperado, 2),
                "expected_card": round(tarjeta_esperada, 2),
                "physical_cash": round(efectivo_esperado, 2),
                "card_total": round(tarjeta_esperada, 2),
                "discrepancy_cash": 0,
                "discrepancy_card": 0,
                "discrepancy_total": 0,
                "notes": "Cierre automatico del sistema",
                "closed_by": "SISTEMA",
                "closed_at": closing_time,
                "movements_count": movements_count,
                "by_payment_method": by_method,
                "closure_number": session.get("session_number", 1),
                "is_auto_closed": True,
                "total_income": round(ingresos_brutos, 2),
                "total_expense": round(total_gastos, 2),
                "total_refunds": round(total_devoluciones, 2),
                "expected_balance": round(opening_balance + balance_neto_dia, 2),
                "difference": 0
            }
            await db.cash_closings.insert_one(closing_doc)
            await db.cash_sessions.update_one(
                {"id": session_id},
                {"$set": {"status": "closed", "closed_at": closing_time, "closure_id": closing_id}}
            )
            closed_count += 1
            logger.info(f"Auto-closed session {session_id} for date {session_date} (store {session_store_id})")
        except Exception as e:
            logger.error(f"Error auto-closing session {session.get('id')}: {e}")
    if closed_count > 0:
        logger.info(f"Auto-closed {closed_count} stale cash sessions")
    return closed_count

# ==================== FINANCIAL CALCULATOR SERVICE ====================

class FinancialCalculatorService:
    @staticmethod
    async def get_financial_summary(
        start_date: str, end_date: str, store_filter: dict = None,
        session_id: str = None, include_manual_movements: bool = True,
        include_deposits: bool = True
    ) -> dict:
        start_dt = f"{start_date}T00:00:00"
        end_dt = f"{end_date}T23:59:59"
        match_filter = {"created_at": {"$gte": start_dt, "$lte": end_dt}}
        if store_filter:
            match_filter.update(store_filter)
        if session_id:
            match_filter["session_id"] = session_id
        exclude_types = []
        if not include_manual_movements:
            exclude_types.extend(["manual_entry", "manual_withdrawal", "adjustment"])
        if not include_deposits:
            exclude_types.extend(["deposit", "deposit_return"])
        if exclude_types:
            match_filter["type"] = {"$nin": exclude_types}
        pipeline = [
            {"$match": match_filter},
            {"$group": {
                "_id": {
                    "movement_type": "$movement_type",
                    "payment_method": {"$ifNull": ["$payment_method", "cash"]},
                    "category": {"$ifNull": ["$category", "other"]}
                },
                "total": {"$sum": "$amount"},
                "count": {"$sum": 1}
            }}
        ]
        results = await db.cash_movements.aggregate(pipeline).to_list(200)
        summary = {
            "period": {"start": start_date, "end": end_date},
            "by_payment_method": {
                "cash": {"income": 0, "expense": 0, "refund": 0, "neto": 0, "count": 0},
                "card": {"income": 0, "expense": 0, "refund": 0, "neto": 0, "count": 0}
            },
            "by_category": {
                "rental": {"total": 0, "count": 0},
                "rental_adjustment": {"total": 0, "count": 0},
                "swap_supplement": {"total": 0, "count": 0},
                "swap_refund": {"total": 0, "count": 0},
                "return": {"total": 0, "count": 0},
                "external_repair": {"total": 0, "count": 0},
                "manual": {"total": 0, "count": 0},
                "other": {"total": 0, "count": 0}
            },
            "totals": {
                "gross_income": 0, "total_expenses": 0, "total_refunds": 0,
                "net_balance": 0, "cash_neto": 0, "card_neto": 0
            },
            "movements_count": 0
        }
        for r in results:
            movement_type = r["_id"]["movement_type"]
            payment_method = r["_id"]["payment_method"]
            category = r["_id"]["category"]
            amount = r["total"]
            count = r["count"]
            summary["movements_count"] += count
            if payment_method not in summary["by_payment_method"]:
                summary["by_payment_method"][payment_method] = {
                    "income": 0, "expense": 0, "refund": 0, "neto": 0, "count": 0
                }
            if movement_type == "income":
                summary["by_payment_method"][payment_method]["income"] += amount
                summary["by_payment_method"][payment_method]["count"] += count
                summary["totals"]["gross_income"] += amount
            elif movement_type == "expense":
                summary["by_payment_method"][payment_method]["expense"] += amount
                summary["totals"]["total_expenses"] += amount
            elif movement_type == "refund":
                summary["by_payment_method"][payment_method]["refund"] += amount
                summary["totals"]["total_refunds"] += amount
            if category in summary["by_category"]:
                if movement_type == "income":
                    summary["by_category"][category]["total"] += amount
                elif movement_type == "refund":
                    summary["by_category"][category]["total"] -= amount
                summary["by_category"][category]["count"] += count
        for method in summary["by_payment_method"]:
            m = summary["by_payment_method"][method]
            m["neto"] = m["income"] - m["expense"] - m["refund"]
        summary["totals"]["cash_neto"] = summary["by_payment_method"]["cash"]["neto"]
        summary["totals"]["card_neto"] = summary["by_payment_method"]["card"]["neto"]
        summary["totals"]["net_balance"] = (
            summary["totals"]["gross_income"] -
            summary["totals"]["total_expenses"] -
            summary["totals"]["total_refunds"]
        )
        return summary

    @staticmethod
    async def get_reconciliation_data(start_date: str, end_date: str, store_filter: dict = None) -> dict:
        start_dt = f"{start_date}T00:00:00"
        end_dt = f"{end_date}T23:59:59"
        base_filter = {"created_at": {"$gte": start_dt, "$lte": end_dt}}
        if store_filter:
            base_filter.update(store_filter)
        movements = await db.cash_movements.find(base_filter, {"_id": 0}).to_list(5000)
        rentals = await db.rentals.find(
            base_filter,
            {"_id": 0, "id": 1, "paid_amount": 1, "payment_method": 1, "customer_name": 1}
        ).to_list(5000)
        movements_total = {
            "cash": sum(m["amount"] for m in movements if m.get("payment_method") == "cash" and m.get("movement_type") == "income"),
            "card": sum(m["amount"] for m in movements if m.get("payment_method") == "card" and m.get("movement_type") == "income")
        }
        rentals_total = {
            "cash": sum(r.get("paid_amount", 0) for r in rentals if r.get("payment_method") == "cash"),
            "card": sum(r.get("paid_amount", 0) for r in rentals if r.get("payment_method") == "card")
        }
        rental_ids_with_movement = set(
            m.get("rental_id") for m in movements
            if m.get("rental_id") and m.get("category") == "rental"
        )
        orphan_rentals = [
            {"id": r["id"], "amount": r.get("paid_amount", 0), "customer": r.get("customer_name")}
            for r in rentals
            if r["id"] not in rental_ids_with_movement and r.get("paid_amount", 0) > 0
        ]
        rental_ids = set(r["id"] for r in rentals)
        orphan_movements = [
            {"id": m.get("id"), "rental_id": m.get("rental_id"), "amount": m.get("amount")}
            for m in movements
            if m.get("rental_id") and m.get("rental_id") not in rental_ids and m.get("category") == "rental"
        ]
        discrepancy = {
            "cash": movements_total["cash"] - rentals_total["cash"],
            "card": movements_total["card"] - rentals_total["card"]
        }
        return {
            "period": {"start": start_date, "end": end_date},
            "cash_movements_totals": movements_total,
            "rentals_totals": rentals_total,
            "discrepancy": discrepancy,
            "orphan_rentals": orphan_rentals[:50],
            "orphan_movements": orphan_movements[:50],
            "explanation": {
                "positive_discrepancy": "cash_movements tiene mas -> puede incluir ajustes, reparaciones, etc.",
                "negative_discrepancy": "rentals tiene mas -> hay alquileres sin registro en caja",
                "expected": "Normalmente cash_movements >= rentals porque incluye mas tipos de transacciones"
            }
        }

financial_service = FinancialCalculatorService()

# ==================== PLATFORM FISCAL DATA ====================

PLATFORM_FISCAL_DATA_DEFAULT = {
    "company_name": "AlpineFlow Software S.L.",
    "cif": "B12345678",
    "address": "Calle Tecnología 123, 28001 Madrid, España",
    "email": "facturacion@alpineflow.es",
    "phone": "+34 900 123 456"
}

async def get_platform_fiscal_data():
    """Get platform fiscal data from DB, falling back to defaults."""
    data = await db.platform_config.find_one({"_id": "fiscal_data"})
    if data:
        return {k: v for k, v in data.items() if k != "_id"}
    return PLATFORM_FISCAL_DATA_DEFAULT

