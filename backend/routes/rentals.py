from fastapi import APIRouter, HTTPException, Depends, Query
from database import db
from models import (
    RentalCreate, RentalResponse, RentalItemInput, ReturnInput,
    AddItemsToRentalInput, UndoReturnInput, PaymentRequest,
    CentralSwapRequest, UpdateRentalDaysRequest,
    UpdatePaymentMethodRequest, ModifyDurationRequest,
    ExtendItemsRequest, RefundRequest
)
from helpers import (
    calculate_days, get_next_operation_number,
    PAID_METHODS, UNPAID_METHODS, PAYMENT_METHOD_LABELS,
    is_paid_method, is_unpaid_method,
    _get_pack_price, _get_tariff_price, calculate_tariff_price_backend
)
from multitenant import get_current_user, CurrentUser
import uuid
import logging
from datetime import datetime, timezone, timedelta
from typing import List, Optional

router = APIRouter(prefix="/api")
logger = logging.getLogger(__name__)

def calculate_days(start_date: str, end_date: str) -> int:
    start = datetime.fromisoformat(start_date.replace('Z', '+00:00'))
    end = datetime.fromisoformat(end_date.replace('Z', '+00:00'))
    return max(1, (end - start).days + 1)

@router.post("/rentals", response_model=RentalResponse)
async def create_rental(rental: RentalCreate, current_user: CurrentUser = Depends(get_current_user)):
    return await _create_rental_impl(rental, current_user)

async def _create_rental_impl(rental: RentalCreate, current_user: CurrentUser):
    # CRITICAL: Validate active cash session FIRST (if ANY payment is being made)
    total_cash_in = rental.paid_amount + rental.deposit
    if total_cash_in > 0:
        date = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        active_session = await db.cash_sessions.find_one({**current_user.get_store_filter(), **{"date": date, "status": "open"}})
        
        if not active_session:
            logger.error(f"[CREATE_RENTAL] FAIL: No cash session. Store: {current_user.store_id}, Date: {date}")
            raise HTTPException(
                status_code=400,
                detail="No hay sesión de caja activa. No se puede registrar el cobro. Abre la caja primero desde 'Gestión de Caja'."
            )
    
    # Validate customer
    customer = await db.customers.find_one({**current_user.get_store_filter(), **{"id": rental.customer_id}}, {"_id": 0})
    if not customer:
        logger.error(f"[CREATE_RENTAL] FAIL: Customer not found. ID: {rental.customer_id}, Store: {current_user.store_id}")
        raise HTTPException(status_code=404, detail="Customer not found")
    
    # Validate and get items (supports both regular and generic items)
    items_data = []
    for item_input in rental.items:
        logger.info(f"[CREATE_RENTAL] Processing item barcode: {item_input.barcode}")
        # Try to find item by barcode OR by ID (for generic items that use ID as barcode)
        item = await db.items.find_one({**current_user.get_store_filter(), **{"barcode": item_input.barcode}}, {"_id": 0})
        if not item:
            # Fallback: search by ID (generic items may send their ID as barcode)
            item = await db.items.find_one({**current_user.get_store_filter(), **{"id": item_input.barcode}}, {"_id": 0})
        
        if not item:
            logger.error(f"[CREATE_RENTAL] FAIL: Item not found. Barcode: {item_input.barcode}, Store: {current_user.store_id}")
            raise HTTPException(status_code=404, detail=f"Artículo {item_input.barcode} no encontrado")
        
        # Handle GENERIC items differently
        if item.get("is_generic"):
            quantity = item_input.quantity or 1
            available = item.get("stock_available", 0)
            
            if available < quantity:
                raise HTTPException(
                    status_code=400, 
                    detail=f"Stock insuficiente para {item.get('name', 'artículo genérico')}. Disponible: {available}, Solicitado: {quantity}"
                )
            
            # Decrease available stock
            new_available = available - quantity
            await db.items.update_one(
                {"id": item["id"]},
                {"$set": {"stock_available": new_available}}
            )
            
            items_data.append({
                "item_id": item["id"],
                "barcode": item.get("barcode", item["id"]),
                "internal_code": item.get("internal_code", ""),  # Include internal code
                "item_type": item.get("item_type", "generic"),
                "brand": item.get("brand", ""),
                "model": item.get("model", ""),
                "size": item.get("size", ""),
                "name": item.get("name", "Artículo Genérico"),
                "is_generic": True,
                "quantity": quantity,
                "unit_price": item_input.unit_price or item.get("rental_price", 0),
                "item_days": item_input.item_days or None,
                "pack_instance_id": item_input.pack_instance_id or None,
                "person_name": item_input.person_name or "",
                "returned": False
            })
        else:
            # Handle REGULAR items
            if item.get("status") != "available":
                logger.error(f"[CREATE_RENTAL] FAIL: Item not available. Barcode: {item_input.barcode}, Status: {item.get('status')}, Store: {current_user.store_id}")
                raise HTTPException(status_code=400, detail=f"Artículo {item_input.barcode} no está disponible (estado: {item.get('status')})")
            
            items_data.append({
                "item_id": item["id"],
                "barcode": item["barcode"],
                "internal_code": item.get("internal_code", ""),
                "item_type": item["item_type"],
                "brand": item.get("brand", ""),
                "model": item.get("model", ""),
                "size": item.get("size", ""),
                "is_generic": False,
                "quantity": 1,
                "unit_price": item_input.unit_price or 0,
                "item_days": item_input.item_days or None,
                "pack_instance_id": item_input.pack_instance_id or None,
                "pack_id": item_input.pack_id or None,       # ← DB pack ID, preserved forever
                "pack_name": item_input.pack_name or None,   # ← Pack name as chosen, never re-evaluated
                "person_name": item_input.person_name or "",
                "returned": False
            })
            
            # Mark regular item as rented
            await db.items.update_one({**current_user.get_store_filter(), "id": item["id"]}, {"$set": {"status": "rented"}})
    
    days = calculate_days(rental.start_date, rental.end_date)
    rental_id = str(uuid.uuid4())
    
    # === VALIDACIÓN CONTABLE ESTRICTA ===
    # Regla de oro: un alquiler "pendiente" SIEMPRE debe tener deuda > 0
    actual_paid = rental.paid_amount
    actual_pending = rental.total_amount - actual_paid
    
    if rental.payment_method == "pending":
        # Si viene como pendiente pero paid >= total, forzar corrección
        if actual_paid >= rental.total_amount and rental.total_amount > 0:
            logger.warning(f"[CREATE_RENTAL] Corrección contable: pending con paid_amount={actual_paid} >= total={rental.total_amount}. Forzando paid=0.")
            actual_paid = 0
            actual_pending = rental.total_amount
        # Si pending_amount sería 0 o negativo, forzar deuda total
        if actual_pending <= 0 and rental.total_amount > 0:
            logger.warning(f"[CREATE_RENTAL] Corrección contable: pending con pending_amount={actual_pending}. Forzando pending=total.")
            actual_paid = 0
            actual_pending = rental.total_amount
    else:
        # Para otros métodos, si pagó el total, pending = 0
        actual_pending = max(0, rental.total_amount - actual_paid)
    
    doc = {
        "id": rental_id,
        "store_id": current_user.store_id,  # CRITICAL: Multi-tenant isolation
        "customer_id": rental.customer_id,
        "customer_name": customer["name"],
        "customer_dni": customer["dni"],
        "start_date": rental.start_date,
        "end_date": rental.end_date,
        "days": days,
        "items": items_data,
        "payment_method": rental.payment_method,
        "payment_detail": rental.payment_detail,  # Mixed payment breakdown {cash, card}
        "total_amount": rental.total_amount,
        "paid_amount": actual_paid,
        "pending_amount": actual_pending,
        "deposit": rental.deposit,
        "status": "active",
        "notes": rental.notes or "",
        "created_at": datetime.now(timezone.utc).isoformat()
    }
    
    await db.rentals.insert_one({**current_user.get_store_filter(), **doc})
    await db.customers.update_one({**current_user.get_store_filter(), "id": rental.customer_id}, {"$inc": {"total_rentals": 1}})
    
    # AUTO-REGISTER in CAJA: Create cash movement(s) for payment and deposit
    total_cash_in = actual_paid + rental.deposit
    if total_cash_in > 0:
        # Get active session (already validated at the beginning)
        date = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        active_session = await db.cash_sessions.find_one({**current_user.get_store_filter(), **{"date": date, "status": "open"}})
        
        if not active_session:
            # Continue without creating movements (should not happen as we validated earlier)
            return RentalResponse(**doc)
        
        # Prepare rental items for ticket printing
        rental_items_for_ticket = []
        for item_input in rental.items:
            # Get item details from database using barcode
            item_doc = await db.items.find_one({**current_user.get_store_filter(), **{"barcode": item_input.barcode}})
            item_name = item_doc.get("item_type", "Artículo") if item_doc else "Artículo"
            item_size = item_doc.get("size", "") if item_doc else ""
            item_brand = item_doc.get("brand", "") if item_doc else ""
            item_internal_code = item_doc.get("internal_code", "") if item_doc else ""
            
            rental_items_for_ticket.append({
                "name": f"{item_name.title()} {item_brand}".strip(),
                "size": item_size,
                "internal_code": item_internal_code,
                "days": days,
                "subtotal": item_input.unit_price or 0,
                "item_type": item_name
            })
        
        operation_number = await get_next_operation_number(current_user.store_id)
        
        # Register payment if > 0
        if actual_paid > 0:
            payment_detail = rental.payment_detail or {}
            cash_part = payment_detail.get("cash", 0) if rental.payment_method == "mixed" else 0
            card_part = payment_detail.get("card", 0) if rental.payment_method == "mixed" else 0

            if rental.payment_method == "mixed" and (cash_part > 0 or card_part > 0):
                # MIXED: create two separate movements (one cash, one card)
                for part_amount, part_method in [(cash_part, "cash"), (card_part, "card")]:
                    if part_amount > 0:
                        await db.cash_movements.insert_one({
                            "id": str(uuid.uuid4()),
                            "store_id": current_user.store_id,
                            "operation_number": operation_number,
                            "session_id": active_session["id"],
                            "movement_type": "income",
                            "amount": round(part_amount, 2),
                            "payment_method": part_method,
                            "category": "rental",
                            "concept": f"Alquiler #{rental_id[:8]} - {customer['name']} ({part_method})",
                            "reference_id": rental_id,
                            "customer_name": customer["name"],
                            "notes": f"Alquiler {days} días ({rental.start_date} a {rental.end_date}) — Pago mixto",
                            "created_at": datetime.now(timezone.utc).isoformat(),
                            "created_by": current_user.username,
                            "rental_items": rental_items_for_ticket,
                            "rental_days": days,
                            "rental_start_date": rental.start_date,
                            "rental_end_date": rental.end_date
                        })
            else:
                # Single payment method
                await db.cash_movements.insert_one({
                    "id": str(uuid.uuid4()),
                    "store_id": current_user.store_id,
                    "operation_number": operation_number,
                    "session_id": active_session["id"],
                    "movement_type": "income",
                    "amount": actual_paid,
                    "payment_method": rental.payment_method,
                    "category": "rental",
                    "concept": f"Alquiler #{rental_id[:8]} - {customer['name']}",
                    "reference_id": rental_id,
                    "customer_name": customer["name"],
                    "notes": f"Alquiler {days} días ({rental.start_date} a {rental.end_date})",
                    "created_at": datetime.now(timezone.utc).isoformat(),
                    "created_by": current_user.username,
                    "rental_items": rental_items_for_ticket,
                    "rental_days": days,
                    "rental_start_date": rental.start_date,
                    "rental_end_date": rental.end_date
                })
        
        # Register deposit separately if > 0
        if rental.deposit > 0:
            deposit_method = rental.payment_method if rental.payment_method != "mixed" else "cash"
            await db.cash_movements.insert_one({
                "id": str(uuid.uuid4()),
                "store_id": current_user.store_id,
                "operation_number": operation_number,
                "session_id": active_session["id"],
                "movement_type": "income",
                "amount": rental.deposit,
                "payment_method": deposit_method,
                "category": "deposit",
                "concept": f"Depósito #{rental_id[:8]} - {customer['name']}",
                "reference_id": rental_id,
                "customer_name": customer["name"],
                "notes": f"Depósito/Fianza para alquiler {days} días",
                "created_at": datetime.now(timezone.utc).isoformat(),
                "created_by": current_user.username
            })
        
        # Store operation_number in rental for ticket reference
        await db.rentals.update_one({**current_user.get_store_filter(), "id": rental_id}, {"$set": {"operation_number": operation_number}})
        
        # Add operation_number to response
        doc["operation_number"] = operation_number
    
    return RentalResponse(**doc)

@router.get("/rentals", response_model=List[RentalResponse])
async def get_rentals(
    status: Optional[str] = None,
    customer_id: Optional[str] = None,
    current_user: CurrentUser = Depends(get_current_user)
):
    query = {**current_user.get_store_filter()}
    if status:
        # When querying "active", also include "partial" (partially returned)
        if status == "active":
            query["status"] = {"$in": ["active", "partial"]}
        else:
            query["status"] = status
    if customer_id:
        query["customer_id"] = customer_id
    
    rentals = await db.rentals.find(query, {"_id": 0}).sort("created_at", -1).to_list(200)
    
    # Enrich items with internal_code from items collection
    all_barcodes = []
    for rental in rentals:
        for item in rental.get("items", []):
            if item.get("barcode"):
                all_barcodes.append(item.get("barcode"))
    
    items_map = {}
    if all_barcodes:
        items_cursor = await db.items.find(
            {**current_user.get_store_filter(), "barcode": {"$in": all_barcodes}},
            {"_id": 0, "barcode": 1, "internal_code": 1}
        ).to_list(10000)
        for item in items_cursor:
            items_map[item["barcode"]] = item.get("internal_code", "")
    
    # Update items with internal_code
    for rental in rentals:
        for item in rental.get("items", []):
            if item.get("barcode") and item.get("barcode") in items_map:
                item["internal_code"] = items_map[item["barcode"]]
    
    return [RentalResponse(**r) for r in rentals]

@router.get("/rentals/{rental_id}", response_model=RentalResponse)
async def get_rental(rental_id: str, current_user: CurrentUser = Depends(get_current_user)):
    rental = await db.rentals.find_one({**current_user.get_store_filter(), **{"id": rental_id}}, {"_id": 0})
    if not rental:
        raise HTTPException(status_code=404, detail="Rental not found")
    
    # Enrich items with internal_code from items collection
    barcodes = [item.get("barcode") for item in rental.get("items", []) if item.get("barcode")]
    if barcodes:
        items_cursor = await db.items.find(
            {**current_user.get_store_filter(), "barcode": {"$in": barcodes}},
            {"_id": 0, "barcode": 1, "internal_code": 1}
        ).to_list(1000)
        items_map = {item["barcode"]: item.get("internal_code", "") for item in items_cursor}
        
        for item in rental.get("items", []):
            if item.get("barcode") and item["barcode"] in items_map:
                item["internal_code"] = items_map[item["barcode"]]
    
    return RentalResponse(**rental)

@router.get("/rentals/barcode/{barcode}")
async def get_rental_by_barcode(barcode: str, current_user: CurrentUser = Depends(get_current_user)):
    """
    Search for active rental by item barcode, internal_code, or item_id.
    This enables scanner-friendly workflow with any type of code.
    """
    code = barcode.strip()
    code_upper = code.upper()
    
    # Search by barcode OR internal_code OR item_id (case-insensitive for codes)
    rental = await db.rentals.find_one(
        {
            "status": {"$in": ["active", "partial"]},
            "$or": [
                {"items.barcode": {"$regex": f"^{code}$", "$options": "i"}},
                {"items.internal_code": {"$regex": f"^{code}$", "$options": "i"}},
                {"items.item_id": code}
            ]
        },
        {"_id": 0}
    )
    if not rental:
        raise HTTPException(status_code=404, detail="No active rental found for this item")
    
    # Enrich items with internal_code from items collection
    barcodes = [item.get("barcode") for item in rental.get("items", []) if item.get("barcode")]
    if barcodes:
        items_cursor = await db.items.find(
            {**current_user.get_store_filter(), "barcode": {"$in": barcodes}},
            {"_id": 0, "barcode": 1, "internal_code": 1}
        ).to_list(1000)
        items_map = {item["barcode"]: item.get("internal_code", "") for item in items_cursor}
        
        for item in rental.get("items", []):
            if item.get("barcode") and item["barcode"] in items_map:
                item["internal_code"] = items_map[item["barcode"]]
    
    return RentalResponse(**rental)

@router.get("/rentals/pending/returns")
async def get_pending_returns(current_user: CurrentUser = Depends(get_current_user)):
    """Get all rentals with pending returns, grouped by date
    Multi-tenant: Filters by store_id
    """
    today = datetime.now(timezone.utc).date().isoformat()
    
    # Get all active and partial rentals - Multi-tenant: Filter by store
    rentals = await db.rentals.find(
        {**current_user.get_store_filter(), "status": {"$in": ["active", "partial"]}},
        {"_id": 0}
    ).sort("end_date", 1).to_list(200)
    
    # Get item details for item_type AND internal_code
    all_item_ids = []
    all_barcodes = []
    for rental in rentals:
        for item in rental.get("items", []):
            all_item_ids.append(item.get("item_id"))
            all_barcodes.append(item.get("barcode"))
    
    items_map = {}
    if all_item_ids or all_barcodes:
        # Multi-tenant: Filter items by store - get internal_code too
        items_cursor = await db.items.find(
            {
                **current_user.get_store_filter(), 
                "$or": [
                    {"id": {"$in": all_item_ids}},
                    {"barcode": {"$in": all_barcodes}}
                ]
            },
            {"_id": 0, "id": 1, "barcode": 1, "item_type": 1, "internal_code": 1}
        ).to_list(10000)
        for item in items_cursor:
            items_map[item["id"]] = {
                "item_type": item.get("item_type", "unknown"),
                "internal_code": item.get("internal_code", "")
            }
            # Also map by barcode
            if item.get("barcode"):
                items_map[item["barcode"]] = {
                    "item_type": item.get("item_type", "unknown"),
                    "internal_code": item.get("internal_code", "")
                }
    
    today_returns = []
    other_returns = []
    
    # Pre-fetch grace hour setting (once, outside the loop)
    store_settings = await db.stores.find_one(
        {"store_id": current_user.store_id}, 
        {"_id": 0, "settings.return_grace_hour": 1}
    )
    grace_hour_str = (store_settings or {}).get("settings", {}).get("return_grace_hour", "10:00")
    grace_h, grace_m = map(int, grace_hour_str.split(":"))
    grace_minutes = grace_h * 60 + grace_m
    now_utc = datetime.now(timezone.utc)
    current_minutes = now_utc.hour * 60 + now_utc.minute
    today_dt = datetime.fromisoformat(today)
    
    # Apply grace hour: if before grace time, effective date is yesterday
    effective_today_dt = today_dt - timedelta(days=1) if current_minutes < grace_minutes else today_dt
    effective_today_str = effective_today_dt.strftime("%Y-%m-%d")
    
    for rental in rentals:
        end_date = rental["end_date"].split("T")[0]  # Get just the date part
        pending_items = []
        for i in rental["items"]:
            if not i.get("returned", False):
                # Get item info from map by item_id or barcode
                item_info = items_map.get(i.get("item_id")) or items_map.get(i.get("barcode")) or {"item_type": "unknown", "internal_code": ""}
                item_with_type = {
                    **i, 
                    "item_type": item_info.get("item_type", i.get("item_type", "unknown")),
                    "internal_code": item_info.get("internal_code", i.get("internal_code", ""))
                }
                pending_items.append(item_with_type)
        
        if not pending_items:
            continue
        
        # Get all item types in this rental
        rental_item_types = list(set(p.get("item_type") for p in pending_items))
            
        rental_info = {
            "id": rental["id"],
            "customer_name": rental["customer_name"],
            "customer_dni": rental["customer_dni"],
            "customer_phone": rental.get("customer_phone", ""),
            "customer_email": rental.get("customer_email", ""),
            "customer_hotel": rental.get("customer_hotel", "") or rental.get("hotel", ""),
            "customer_id": rental.get("customer_id", ""),
            "end_date": end_date,
            "start_date": rental.get("start_date", ""),
            "days": rental.get("days", 1),
            "total_amount": rental.get("total_amount", 0),
            "pending_items": pending_items,
            "pending_amount": rental["pending_amount"],
            "days_overdue": 0,
            "items": [{"item_type": t} for t in rental_item_types]  # For filtering
        }
        
        # Calculate overdue days (respecting grace hour)
        end_dt = datetime.fromisoformat(end_date)
        days_diff = (effective_today_dt - end_dt).days
        
        if days_diff > 0:
            rental_info["days_overdue"] = days_diff
        
        # Classify as "today" if end_date matches effective today or actual today
        if end_date == today or end_date == effective_today_str:
            today_returns.append(rental_info)
        else:
            other_returns.append(rental_info)
    
    return {
        "today": today_returns,
        "other_days": other_returns
    }

# =================== RECENT RETURNS HISTORY (Last 12 hours) ====================
@router.get("/rentals/recent/completed")
async def get_recent_completed_returns(current_user: CurrentUser = Depends(get_current_user)):
    """
    Get rentals that were returned/completed in the last 12 hours.
    Used for the undo feature in the Returns page.
    """
    # Calculate 12 hours ago
    twelve_hours_ago = (datetime.now(timezone.utc) - timedelta(hours=12)).isoformat()
    
    # Find rentals with status "returned" and actual_return_date in last 12 hours
    rentals = await db.rentals.find(
        {
            **current_user.get_store_filter(),
            "status": "returned",
            "actual_return_date": {"$gte": twelve_hours_ago}
        },
        {"_id": 0}
    ).sort("actual_return_date", -1).to_list(50)
    
    result = []
    for rental in rentals:
        # Check for cash movements related to this rental (deposit return, refunds, etc.)
        cash_movements = await db.cash_movements.find(
            {
                **current_user.get_store_filter(),
                "reference_id": rental["id"]
            },
            {"_id": 0}
        ).to_list(100)
        
        has_cash_movement = len(cash_movements) > 0
        cash_movement_total = sum(m.get("amount", 0) for m in cash_movements)
        
        result.append({
            **rental,
            "has_cash_movement": has_cash_movement,
            "cash_movement_total": cash_movement_total,
            "cash_movements_count": len(cash_movements)
        })
    
    return result


# =================== UNDO RETURN (Reactivate Rental) ====================
@router.post("/rentals/{rental_id}/undo-return")
async def undo_rental_return(
    rental_id: str,
    undo_input: UndoReturnInput,
    current_user: CurrentUser = Depends(get_current_user)
):
    """
    Undo a recent return - reactivate the rental.
    Checks if all items are still available before proceeding.
    """
    # Find the rental
    rental = await db.rentals.find_one(
        {**current_user.get_store_filter(), "id": rental_id},
        {"_id": 0}
    )
    
    if not rental:
        raise HTTPException(status_code=404, detail="Alquiler no encontrado")
    
    if rental["status"] != "returned":
        raise HTTPException(status_code=400, detail="Solo se pueden deshacer devoluciones completadas")
    
    # Check if return was within last 12 hours
    actual_return = rental.get("actual_return_date")
    if actual_return:
        return_time = datetime.fromisoformat(actual_return.replace('Z', '+00:00'))
        hours_since = (datetime.now(timezone.utc) - return_time).total_seconds() / 3600
        if hours_since > 12:
            raise HTTPException(
                status_code=400, 
                detail=f"Solo se pueden deshacer devoluciones de las últimas 12 horas (esta fue hace {hours_since:.1f}h)"
            )
    
    # Check for cash movements
    cash_movements = await db.cash_movements.find(
        {**current_user.get_store_filter(), "reference_id": rental_id}
    ).to_list(100)
    
    if cash_movements and not undo_input.confirm_cash_adjustment:
        raise HTTPException(
            status_code=400,
            detail="CASH_MOVEMENT_WARNING"  # Special code for frontend to show confirmation
        )
    
    # CRITICAL: Check if ALL items are available
    items_to_reactivate = []
    unavailable_items = []
    
    for item in rental.get("items", []):
        barcode = item.get("barcode")
        if not barcode:
            continue
            
        db_item = await db.items.find_one(
            {**current_user.get_store_filter(), "barcode": barcode},
            {"_id": 0}
        )
        
        if not db_item:
            unavailable_items.append({"barcode": barcode, "reason": "No encontrado en inventario"})
            continue
            
        if db_item.get("status") != "available":
            unavailable_items.append({
                "barcode": barcode, 
                "reason": f"Estado actual: {db_item.get('status')}",
                "item_name": db_item.get("name", barcode)
            })
            continue
            
        items_to_reactivate.append(barcode)
    
    if unavailable_items:
        raise HTTPException(
            status_code=400,
            detail={
                "code": "ITEMS_UNAVAILABLE",
                "message": "No se puede deshacer: algunos artículos ya no están disponibles",
                "items": unavailable_items
            }
        )
    
    # All items available - proceed with reactivation
    # 1. Mark all items as rented again
    for barcode in items_to_reactivate:
        await db.items.update_one(
            {**current_user.get_store_filter(), "barcode": barcode},
            {"$set": {"status": "rented"}}
        )
    
    # 2. Update rental: reactivate and clear return data
    update_fields = {
        "status": "active",
        "actual_return_date": None,
        "deposit_status": "held" if rental.get("deposit", 0) > 0 else None,
        "deposit_returned_at": None
    }
    
    # Reset all items as not returned
    updated_items = []
    for item in rental.get("items", []):
        item["returned"] = False
        item["returned_quantity"] = 0 if "returned_quantity" in item else None
        updated_items.append(item)
    update_fields["items"] = updated_items
    
    await db.rentals.update_one(
        {**current_user.get_store_filter(), "id": rental_id},
        {"$set": update_fields}
    )
    
    # Log the undo action
    log_entry = {
        "id": str(uuid.uuid4()),
        "store_id": current_user.store_id,
        "rental_id": rental_id,
        "action": "undo_return",
        "performed_by": current_user.username,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "had_cash_movements": len(cash_movements) > 0,
        "items_reactivated": items_to_reactivate
    }
    await db.rental_audit_log.insert_one(log_entry)
    
    return {
        "success": True,
        "message": f"Devolución deshecha. Alquiler #{rental_id[:8]} reactivado.",
        "items_reactivated": len(items_to_reactivate),
        "had_cash_movements": len(cash_movements) > 0,
        "customer_name": rental.get("customer_name")
    }


@router.post("/rentals/{rental_id}/return")
async def process_return(rental_id: str, return_input: ReturnInput, current_user: CurrentUser = Depends(get_current_user)):
    rental = await db.rentals.find_one({**current_user.get_store_filter(), **{"id": rental_id}}, {"_id": 0})
    if not rental:
        raise HTTPException(status_code=404, detail="Rental not found")
    
    # CRITICAL: Require open cash session for ALL returns
    date = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    active_session = await db.cash_sessions.find_one({**current_user.get_store_filter(), **{"date": date, "status": "open"}})
    if not active_session:
        raise HTTPException(
            status_code=400,
            detail="No hay sesión de caja activa. Abre la caja primero desde 'Gestión de Caja'."
        )
    
    returned_items = []
    pending_items = []
    days = rental["days"]
    quantities_map = return_input.quantities or {}
    
    for item in rental["items"]:
        if item["barcode"] in return_input.barcodes:
            # Get the item document to check if it's generic
            item_doc = await db.items.find_one({**current_user.get_store_filter(), "barcode": item["barcode"]})
            
            if item_doc and item_doc.get("is_generic"):
                # GENERIC ITEM with PARTIAL RETURN support
                total_qty = item.get("quantity", 1)
                already_returned = item.get("returned_quantity", 0)
                pending_qty = total_qty - already_returned
                
                # Get quantity to return from request (default to pending qty = full return)
                qty_to_return = quantities_map.get(item["barcode"], pending_qty)
                qty_to_return = min(qty_to_return, pending_qty)  # Can't return more than pending
                
                if qty_to_return <= 0:
                    # Skip if no quantity to return
                    continue
                
                # Update returned quantity tracking
                new_returned_qty = already_returned + qty_to_return
                item["returned_quantity"] = new_returned_qty
                
                # Mark as fully returned only if all units are returned
                if new_returned_qty >= total_qty:
                    item["returned"] = True
                    item["return_date"] = datetime.now(timezone.utc).isoformat()
                    returned_items.append(item)
                else:
                    # Partial return - item stays in pending
                    pending_items.append(item)
                
                # Return stock to inventory
                current_available = item_doc.get("stock_available", 0)
                total_stock = item_doc.get("stock_total", 0)
                new_available = min(current_available + qty_to_return, total_stock)
                
                await db.items.update_one(
                    {**current_user.get_store_filter(), "barcode": item["barcode"]},
                    {"$set": {"stock_available": new_available}}
                )
            else:
                # REGULAR ITEM: Full return only (no partial)
                item["returned"] = True
                item["return_date"] = datetime.now(timezone.utc).isoformat()
                returned_items.append(item)
                
                # Update status and days used
                await db.items.update_one(
                    {**current_user.get_store_filter(), "barcode": item["barcode"]},
                    {"$set": {"status": "available"}, "$inc": {"days_used": days}}
                )
                # Update amortization for regular items
                if item_doc:
                    # Get tariff (within same store)
                    tariff = await db.tariffs.find_one({**current_user.get_store_filter(), "item_type": item_doc.get("item_type")})
                    if tariff:
                        daily_rate = tariff.get("day_1") or tariff.get("days_1") or 0
                        if daily_rate:
                            days_used = item_doc.get("days_used", 0) or 0
                            amortization = days_used * daily_rate
                            await db.items.update_one(
                                {**current_user.get_store_filter(), "barcode": item["barcode"]},
                                {"$set": {"amortization": amortization}}
                            )
        elif not item.get("returned", False):
            pending_items.append(item)
    
    # Update rental status
    new_status = "returned" if len(pending_items) == 0 else "partial"
    
    update_fields = {"items": rental["items"], "status": new_status}
    # Add actual_return_date when fully returned
    if new_status == "returned":
        update_fields["actual_return_date"] = datetime.now(timezone.utc).isoformat()
        # Clear pending_refund (credit already applied in settlement)
        if rental.get("pending_refund", 0) > 0:
            update_fields["pending_refund"] = 0
    
    # ============ GESTIÓN DE DEPÓSITO ============
    deposit_amount = rental.get("deposit", 0)
    deposit_returned = False
    deposit_forfeited = False
    
    if new_status == "returned" and deposit_amount > 0:
        # Solo procesar depósito cuando la devolución está completa
        deposit_action = return_input.deposit_action or "return"
        
        # Validar sesión de caja activa
        date = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        active_session = await db.cash_sessions.find_one({**current_user.get_store_filter(), **{"date": date, "status": "open"}})
        
        if not active_session:
            raise HTTPException(
                status_code=400,
                detail="No hay sesión de caja activa. Abre la caja para procesar la devolución/incautación del depósito."
            )
        
        operation_number = await get_next_operation_number(current_user.store_id)
        customer = await db.customers.find_one({**current_user.get_store_filter(), **{"id": rental.get("customer_id")}})
        customer_name = customer.get("name", rental.get("customer_name", "Cliente")) if customer else rental.get("customer_name", "Cliente")
        
        if deposit_action == "return":
            # DEVOLVER DEPÓSITO AL CLIENTE
            cash_movement_id = str(uuid.uuid4())
            cash_doc = {
                "id": cash_movement_id,
                "store_id": current_user.store_id,  # CRITICAL: Multi-tenant isolation
                "operation_number": operation_number,
                "session_id": active_session["id"],
                "movement_type": "expense",  # Salida de caja
                "amount": deposit_amount,
                "payment_method": rental.get("payment_method", "cash"),
                "category": "deposit_return",
                "concept": f"Devolución Depósito #{rental_id[:8]} - {customer_name}",
                "reference_id": rental_id,
                "customer_name": customer_name,
                "notes": "Depósito devuelto - Material en buen estado",
                "created_at": datetime.now(timezone.utc).isoformat(),
                "created_by": current_user.username
            }
            await db.cash_movements.insert_one(cash_doc)
            deposit_returned = True
            update_fields["deposit_status"] = "returned"
            update_fields["deposit_returned_at"] = datetime.now(timezone.utc).isoformat()
            
        elif deposit_action == "forfeit":
            # INCAUTAR DEPÓSITO (pasa a ingreso extra)
            cash_movement_id = str(uuid.uuid4())
            forfeit_reason = return_input.forfeit_reason or "Material dañado"
            cash_doc = {
                "id": cash_movement_id,
                "store_id": current_user.store_id,  # CRITICAL: Multi-tenant isolation
                "operation_number": operation_number,
                "session_id": active_session["id"],
                "movement_type": "income",  # Ingreso (ya no se devuelve)
                "amount": deposit_amount,
                "payment_method": rental.get("payment_method", "cash"),
                "category": "deposit_forfeited",  # Categoría especial para reportes
                "concept": f"Depósito Incautado #{rental_id[:8]} - {customer_name}",
                "reference_id": rental_id,
                "customer_name": customer_name,
                "notes": f"Depósito incautado: {forfeit_reason}",
                "created_at": datetime.now(timezone.utc).isoformat(),
                "created_by": current_user.username
            }
            await db.cash_movements.insert_one(cash_doc)
            deposit_forfeited = True
            update_fields["deposit_status"] = "forfeited"
            update_fields["deposit_forfeited_at"] = datetime.now(timezone.utc).isoformat()
            update_fields["deposit_forfeit_reason"] = forfeit_reason
    
    await db.rentals.update_one(
        {"id": rental_id},
        {"$set": update_fields}
    )
    
    return {
        "message": "Return processed",
        "returned_items": returned_items,
        "pending_items": pending_items,
        "status": new_status,
        "pending_amount": rental["pending_amount"],
        "operation_number": rental.get("operation_number", rental_id[:8].upper()),
        "deposit_amount": deposit_amount,
        "deposit_returned": deposit_returned,
        "deposit_forfeited": deposit_forfeited
    }


# =================== ADD ITEMS TO EXISTING RENTAL ====================
@router.post("/rentals/{rental_id}/add-items")
async def add_items_to_rental(
    rental_id: str, 
    add_items_input: AddItemsToRentalInput, 
    current_user: CurrentUser = Depends(get_current_user)
):
    """
    Añade artículos nuevos a un alquiler activo.
    Calcula precio proporcional basado en días restantes.
    Opcionalmente cobra el importe adicional.
    """
    # Validar que el alquiler existe y está activo
    rental = await db.rentals.find_one({**current_user.get_store_filter(), **{"id": rental_id}})
    if not rental:
        raise HTTPException(status_code=404, detail="Alquiler no encontrado")
    
    if rental["status"] not in ["active", "partial"]:
        raise HTTPException(status_code=400, detail="Solo se pueden añadir artículos a alquileres activos")
    
    # Validar límite del plan
    plan_status_response = await get_plan_status(current_user)
    current_items = plan_status_response.current_items
    max_items = plan_status_response.max_items
    
    new_items_count = len(add_items_input.items)
    if current_items + new_items_count > max_items:
        raise HTTPException(
            status_code=400,
            detail=f"Límite de artículos alcanzado. Plan actual: {current_items}/{max_items}. No se pueden añadir {new_items_count} artículos más."
        )
    
    # Calcular días para los nuevos artículos
    if add_items_input.days:
        days = add_items_input.days
    else:
        # Usar días restantes del alquiler original
        end_date = datetime.fromisoformat(rental["end_date"].replace('Z', '+00:00'))
        start_date_new = datetime.now(timezone.utc)
        days = max(1, (end_date - start_date_new).days + 1)
    
    # Fecha de fin para nuevos items
    end_date_new_items = add_items_input.end_date or rental["end_date"]
    
    # Procesar nuevos artículos
    new_items_processed = []
    additional_rental_amount = 0
    additional_deposit = 0
    
    for item_input in add_items_input.items:
        # Verificar que el artículo existe y está disponible
        item = await db.items.find_one({**current_user.get_store_filter(), **{"barcode": item_input.barcode}})
        if not item:
            raise HTTPException(status_code=404, detail=f"Artículo {item_input.barcode} no encontrado")
        
        if item["status"] != "available":
            raise HTTPException(status_code=400, detail=f"Artículo {item_input.barcode} no está disponible")
        
        # Marcar como alquilado
        await db.items.update_one(
            {**current_user.get_store_filter(), **{"barcode": item_input.barcode}},
            {"$set": {"status": "rented"}}
        )
        
        # Calcular precio usando unit_price o 0 (solo para guardar en el item)
        item_price = item_input.unit_price or 0
        
        # Agregar al array de items del rental
        new_item_entry = {
            "barcode": item_input.barcode,
            "name": item.get("name", "Artículo"),
            "item_type": item.get("item_type", ""),
            "size": item.get("size", ""),
            "person_name": item_input.person_name or "",
            "unit_price": item_price,
            "returned": False,
            "return_date": None,
            "end_date": end_date_new_items,  # Puede ser diferente
            "days": days
        }
        new_items_processed.append(new_item_entry)
    
    # CORRECCIÓN: Usar calculated_total del frontend si está disponible (incluye lógica de packs)
    # Si no, usar la suma de unit_price (legacy)
    if add_items_input.calculated_total is not None:
        additional_rental_amount = add_items_input.calculated_total
    else:
        # Fallback: sumar precios individuales
        additional_rental_amount = sum(item["unit_price"] for item in new_items_processed)
    
    # CRITICAL: Validate cash session BEFORE any data changes if charging now
    if add_items_input.charge_now and additional_rental_amount > 0:
        date = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        active_session = await db.cash_sessions.find_one({**current_user.get_store_filter(), **{"date": date, "status": "open"}})
        if not active_session:
            raise HTTPException(
                status_code=400,
                detail="No hay sesión de caja activa. Abre la caja para registrar el cobro."
            )
    
    # Actualizar el alquiler con los nuevos items y montos
    rental["items"].extend(new_items_processed)
    new_total = rental["total_amount"] + additional_rental_amount
    new_deposit = rental.get("deposit", 0) + additional_deposit
    
    await db.rentals.update_one(
        {**current_user.get_store_filter(), **{"id": rental_id}},
        {"$set": {
            "items": rental["items"],
            "total_amount": new_total,
            "deposit": new_deposit
        }}
    )
    
    # Si se cobra ahora, registrar en caja (session already validated above)
    if add_items_input.charge_now and additional_rental_amount > 0:
        date = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        active_session = await db.cash_sessions.find_one({**current_user.get_store_filter(), **{"date": date, "status": "open"}})
        
        # Obtener datos del cliente
        customer = await db.customers.find_one({**current_user.get_store_filter(), **{"id": rental.get("customer_id")}})
        customer_name = customer.get("name", rental.get("customer_name", "Cliente")) if customer else rental.get("customer_name", "Cliente")
        
        # Registrar movimiento de ampliación
        operation_number = await get_next_operation_number(current_user.store_id)
        cash_movement_id = str(uuid.uuid4())
        cash_doc = {
            "id": cash_movement_id,
            "store_id": current_user.store_id,
            "operation_number": operation_number,
            "session_id": active_session["id"],
            "movement_type": "income",
            "amount": additional_rental_amount,
            "payment_method": add_items_input.payment_method,
            "category": "rental_extension",
            "concept": f"Ampliación de material #{rental_id[:8]} - {customer_name}",
            "reference_id": rental_id,
            "customer_name": customer_name,
            "notes": f"Ampliación: {len(new_items_processed)} artículo(s) por {days} día(s)",
            "created_at": datetime.now(timezone.utc).isoformat(),
            "created_by": current_user.username
        }
        await db.cash_movements.insert_one(cash_doc)
        
        # Actualizar paid_amount del rental
        await db.rentals.update_one(
            {**current_user.get_store_filter(), **{"id": rental_id}},
            {"$set": {"paid_amount": rental["paid_amount"] + additional_rental_amount}}
        )
    else:
        # Si no se cobra ahora, sumar al pendiente
        new_pending = rental.get("pending_amount", 0) + additional_rental_amount
        await db.rentals.update_one(
            {**current_user.get_store_filter(), **{"id": rental_id}},
            {"$set": {"pending_amount": new_pending}}
        )
    
    return {
        "message": "Artículos añadidos exitosamente",
        "items_added": len(new_items_processed),
        "additional_amount": additional_rental_amount,
        "additional_deposit": additional_deposit,
        "new_total": new_total,
        "charged_now": add_items_input.charge_now
    }



@router.post("/rentals/{rental_id}/payment")
async def process_payment(rental_id: str, payment: PaymentRequest, current_user: CurrentUser = Depends(get_current_user)):
    """
    Procesar un pago adicional para un alquiler existente.
    SIEMPRE crea un movimiento de caja vinculado a la sesión activa.
    """
    rental = await db.rentals.find_one({**current_user.get_store_filter(), **{"id": rental_id}})
    if not rental:
        raise HTTPException(status_code=404, detail="Rental not found")
    
    # Validate active cash session
    date = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    active_session = await db.cash_sessions.find_one({**current_user.get_store_filter(), **{"date": date, "status": "open"}})
    
    if not active_session:
        raise HTTPException(
            status_code=400,
            detail="No hay sesión de caja activa. Abre la caja primero desde 'Gestión de Caja'."
        )
    
    new_paid = rental["paid_amount"] + payment.amount
    new_pending = rental["total_amount"] - new_paid
    
    # Determine payment status
    payment_status = "paid" if new_pending <= 0 else "partial"
    
    await db.rentals.update_one(
        {"id": rental_id},
        {"$set": {
            "paid_amount": new_paid, 
            "pending_amount": max(0, new_pending),
            "payment_method": payment.payment_method,  # Update payment method
            "payment_status": payment_status
        }}
    )
    
    # CREATE CASH MOVEMENT - Mixed payment support
    operation_number = await get_next_operation_number(current_user.store_id)
    customer = await db.customers.find_one({**current_user.get_store_filter(), **{"id": rental.get("customer_id")}})
    customer_name = customer.get("name", rental.get("customer_name", "Cliente")) if customer else rental.get("customer_name", "Cliente")

    payment_detail = payment.payment_detail or {}
    cash_part = payment_detail.get("cash", 0) if payment.payment_method == "mixed" else 0
    card_part = payment_detail.get("card", 0) if payment.payment_method == "mixed" else 0

    if payment.payment_method == "mixed" and (cash_part > 0 or card_part > 0):
        for part_amount, part_method in [(cash_part, "cash"), (card_part, "card")]:
            if part_amount > 0:
                await db.cash_movements.insert_one({
                    "id": str(uuid.uuid4()),
                    "store_id": current_user.store_id,
                    "operation_number": operation_number,
                    "session_id": active_session["id"],
                    "movement_type": "income",
                    "amount": round(part_amount, 2),
                    "payment_method": part_method,
                    "category": "rental_payment",
                    "concept": f"Pago adicional #{rental_id[:8]} - {customer_name} ({part_method})",
                    "reference_id": f"{rental_id}_pay",
                    "customer_name": customer_name,
                    "notes": f"Pago mixto €{payment.amount:.2f} — parte {part_method}: €{part_amount:.2f}",
                    "created_at": datetime.now(timezone.utc).isoformat(),
                    "created_by": current_user.username
                })
    else:
        await db.cash_movements.insert_one({
            "id": str(uuid.uuid4()),
            "store_id": current_user.store_id,
            "operation_number": operation_number,
            "session_id": active_session["id"],
            "movement_type": "income",
            "amount": payment.amount,
            "payment_method": payment.payment_method,
            "category": "rental_payment",
            "concept": f"Pago adicional Alquiler #{rental_id[:8]} - {customer_name}",
            "reference_id": f"{rental_id}_pay",
            "customer_name": customer_name,
            "notes": f"Pago de €{payment.amount:.2f} sobre deuda pendiente",
            "created_at": datetime.now(timezone.utc).isoformat(),
            "created_by": current_user.username
        })
    
    return {
        "message": "Payment processed",
        "paid_amount": new_paid,
        "pending_amount": max(0, new_pending),
        "operation_number": operation_number
    }

# ==================== CENTRALIZED SWAP/CAMBIOS ENDPOINT ====================

@router.post("/rentals/{rental_id}/central-swap")
async def central_swap_item(rental_id: str, data: CentralSwapRequest, current_user: CurrentUser = Depends(get_current_user)):
    """
    CENTRALIZED SWAP: Intelligent item replacement with automatic detection.
    
    Flow:
    1. Validates rental is active
    2. Finds old item in rental by barcode/internal_code
    3. Validates new item is available
    4. Updates inventory (old → maintenance, new → rented)
    5. Updates rental items array
    6. Creates cash movement for price difference
    7. Returns swap ticket data
    """
    # Get rental
    rental = await db.rentals.find_one({**current_user.get_store_filter(), **{"id": rental_id}})
    if not rental:
        raise HTTPException(status_code=404, detail="Alquiler no encontrado")
    
    if rental.get("status") == "returned":
        raise HTTPException(status_code=400, detail="El alquiler ya está cerrado")
    
    # Find the old item in the rental by barcode OR internal_code
    old_item_index = None
    old_item_data = None
    for i, item in enumerate(rental["items"]):
        item_barcode = item.get("barcode", "").upper()
        item_internal = item.get("internal_code", "").upper()
        search_code = data.old_item_barcode.upper()
        
        if item_barcode == search_code or item_internal == search_code:
            if not item.get("returned"):  # Only match non-returned items
                old_item_index = i
                old_item_data = item
                break
    
    if old_item_index is None:
        raise HTTPException(status_code=404, detail=f"Artículo '{data.old_item_barcode}' no encontrado en el alquiler activo")
    
    # Get old item from inventory (for updating status)
    old_inventory_item = await db.items.find_one({
        "$or": [
            {"barcode": {"$regex": f"^{data.old_item_barcode}$", "$options": "i"}},
            {"internal_code": {"$regex": f"^{data.old_item_barcode}$", "$options": "i"}}
        ]
    })
    
    # Get new item from inventory
    new_item = await db.items.find_one({
        "$or": [
            {"barcode": {"$regex": f"^{data.new_item_barcode}$", "$options": "i"}},
            {"internal_code": {"$regex": f"^{data.new_item_barcode}$", "$options": "i"}}
        ]
    })
    
    if not new_item:
        raise HTTPException(status_code=404, detail=f"Nuevo artículo '{data.new_item_barcode}' no encontrado en inventario")
    
    if new_item.get("status") == "rented":
        raise HTTPException(status_code=400, detail="El nuevo artículo ya está alquilado por otro cliente")
    
    if new_item.get("status") not in ["available", "dirty"]:
        raise HTTPException(status_code=400, detail=f"El nuevo artículo no está disponible (estado: {new_item.get('status')})")
    
    # CRITICAL: Same item type = free swap (size change, defective item, etc.)
    old_type = (old_item_data.get("item_type") or "").lower().strip()
    new_type = (new_item.get("item_type") or "").lower().strip()
    is_same_type = old_type and new_type and old_type == new_type
    if is_same_type:
        data.delta_amount = 0
    
    # CRITICAL: Validate cash session BEFORE making any changes if there's a price delta
    if data.delta_amount != 0:
        date = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        swap_session = await db.cash_sessions.find_one({**current_user.get_store_filter(), **{"date": date, "status": "open"}})
        if not swap_session:
            raise HTTPException(
                status_code=400,
                detail="No hay sesión de caja activa. Abre la caja primero desde 'Gestión de Caja'."
            )
    
    # Calculate days used by old item
    start_date_str = rental.get("start_date", "")
    try:
        if 'Z' in start_date_str:
            start_date = datetime.fromisoformat(start_date_str.replace('Z', '+00:00'))
        elif 'T' in start_date_str:
            start_date = datetime.fromisoformat(start_date_str)
        else:
            start_date = datetime.strptime(start_date_str, "%Y-%m-%d")
        if start_date.tzinfo is None:
            start_date = start_date.replace(tzinfo=timezone.utc)
    except:
        start_date = datetime.now(timezone.utc)
    
    now = datetime.now(timezone.utc)
    days_used = max(1, (now - start_date).days + 1)
    
    # UPDATE INVENTORY: Old item goes to maintenance
    if old_inventory_item:
        await db.items.update_one(
            {"id": old_inventory_item["id"]},
            {"$set": {"status": "maintenance"}, "$inc": {"days_used": days_used}}
        )
    
    # UPDATE INVENTORY: New item becomes rented
    await db.items.update_one(
        {"id": new_item["id"]},
        {"$set": {"status": "rented"}}
    )
    
    # Create new item entry for rental (replacing old)
    if is_same_type:
        # Same type swap: preserve ALL metadata from old item (pack, price, category, person)
        # Only update the physical item identifiers
        new_item_entry = {
            **old_item_data,
            "item_id": new_item["id"],
            "barcode": new_item.get("barcode", ""),
            "internal_code": new_item.get("internal_code", ""),
            "brand": new_item.get("brand", ""),
            "model": new_item.get("model", ""),
            "size": new_item.get("size", ""),
            "returned": False,
            "swapped_from": data.old_item_barcode,
            "swapped_at": datetime.now(timezone.utc).isoformat()
        }
        # Remove old swap/return metadata that doesn't apply to the new item
        new_item_entry.pop("returned_at", None)
        new_item_entry.pop("swapped_to", None)
        new_item_entry.pop("swap_reason", None)
    else:
        # Different type swap: create fresh entry with new item's type
        new_item_entry = {
            "item_id": new_item["id"],
            "barcode": new_item.get("barcode", ""),
            "internal_code": new_item.get("internal_code", ""),
            "item_type": new_item.get("item_type", ""),
            "brand": new_item.get("brand", ""),
            "model": new_item.get("model", ""),
            "size": new_item.get("size", ""),
            "category": old_item_data.get("category") or "STANDARD",
            "unit_price": old_item_data.get("unit_price", 0) + data.delta_amount,
            "person_name": old_item_data.get("person_name", ""),
            "returned": False,
            "swapped_from": data.old_item_barcode,
            "swapped_at": datetime.now(timezone.utc).isoformat()
        }
    
    # Mark old item as returned/swapped
    rental["items"][old_item_index] = {
        **old_item_data,
        "returned": True,
        "returned_at": datetime.now(timezone.utc).isoformat(),
        "swapped_to": data.new_item_barcode,
        "swap_reason": "central_swap"
    }
    
    # Add new item to rental
    rental["items"].append(new_item_entry)
    
    # Create swap history record
    swap_record = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "old_item_barcode": data.old_item_barcode,
        "old_item_type": old_item_data.get("item_type"),
        "new_item_barcode": data.new_item_barcode,
        "new_item_type": new_item.get("item_type"),
        "days_remaining": data.days_remaining,
        "delta_amount": data.delta_amount,
        "payment_method": data.payment_method,
        "performed_by": current_user.username
    }
    
    swap_history = rental.get("swap_history", [])
    swap_history.append(swap_record)
    
    # Update totals if there's a price difference
    new_total = rental.get("total_amount", 0) + data.delta_amount
    new_pending = rental.get("pending_amount", 0)
    
    # If upgrade (delta > 0), add to pending unless paid
    # If downgrade (delta < 0), this is a refund
    if data.delta_amount > 0:
        new_pending += data.delta_amount
    
    # Update rental in database
    await db.rentals.update_one(
        {"id": rental_id},
        {"$set": {
            "items": rental["items"],
            "total_amount": new_total,
            "pending_amount": max(0, new_pending),
            "swap_history": swap_history,
            "updated_at": datetime.now(timezone.utc).isoformat()
        }}
    )
    
    # Create cash movement for price difference
    operation_number = None
    if data.delta_amount != 0:
        date = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        active_session = await db.cash_sessions.find_one({**current_user.get_store_filter(), **{"date": date, "status": "open"}})
        
        if not active_session:
            raise HTTPException(
                status_code=400,
                detail="No hay sesión de caja activa. Abre la caja primero desde 'Gestión de Caja'."
            )
        
        operation_number = await get_next_operation_number(current_user.store_id)
        
        if data.delta_amount > 0:
            # Supplement (upgrade) - income
            movement_type = "income"
            category = "swap_supplement"
            concept = f"Suplemento cambio: {data.old_item_barcode} → {data.new_item_barcode}"
        else:
            # Refund (downgrade)
            movement_type = "refund"
            category = "swap_refund"
            concept = f"Abono cambio: {data.old_item_barcode} → {data.new_item_barcode}"
        
        # SEGURIDAD: Forzar método de pago original del alquiler para evitar descuadres
        original_payment_method = rental.get("payment_method", "cash")
        if data.payment_method != original_payment_method:
            logger.warning(f"[SWAP] Corrección: método de pago cambiado de {data.payment_method} a {original_payment_method} (original del alquiler)")
        
        cash_doc = {
            "id": str(uuid.uuid4()),
            "store_id": current_user.store_id,
            "session_id": active_session["id"],
            "movement_type": movement_type,
            "category": category,
            "amount": abs(data.delta_amount),
            "concept": concept,
            "payment_method": original_payment_method,
            "reference_id": rental_id,
            "customer_name": rental.get("customer_name"),
            "created_at": datetime.now(timezone.utc).isoformat(),
            "created_by": current_user.username,
            "operation_number": operation_number
        }
        await db.cash_movements.insert_one(cash_doc)
        
        # If upgrade was paid, update pending
        if data.delta_amount > 0:
            await db.rentals.update_one(
                {"id": rental_id},
                {"$set": {"pending_amount": max(0, new_pending - data.delta_amount)}}
            )
    
    return {
        "success": True,
        "message": "Cambio realizado correctamente",
        "old_item": {
            "barcode": data.old_item_barcode,
            "type": old_item_data.get("item_type")
        },
        "new_item": {
            "barcode": data.new_item_barcode,
            "type": new_item.get("item_type")
        },
        "delta_amount": data.delta_amount,
        "operation_number": operation_number,
        "swap_record": swap_record
    }

@router.patch("/rentals/{rental_id}/modify-duration")
async def modify_rental_duration(rental_id: str, data: ModifyDurationRequest, current_user: CurrentUser = Depends(get_current_user)):
    """
    Modify rental duration with support for deferred refunds (days to discount).
    
    When discount_days > 0 and defer_refund=True:
    - The refund is NOT processed immediately
    - It's stored as pending_refund (credit for the customer)
    - The credit will be applied during the final return
    
    This allows staff to register discounts (e.g., bad weather, illness) without
    having to process the refund immediately.
    """
    rental = await db.rentals.find_one({**current_user.get_store_filter(), **{"id": rental_id}})
    if not rental:
        raise HTTPException(status_code=404, detail="Rental not found")
    
    if rental["status"] not in ["active", "partial"]:
        raise HTTPException(status_code=400, detail="Cannot modify closed rental")
    
    old_days = rental["days"]
    old_total = rental["total_amount"]
    old_end_date = rental["end_date"]
    
    # Calculate new end date
    start_date = datetime.fromisoformat(rental["start_date"].replace('Z', '+00:00'))
    
    if data.new_days == 0:
        # Same day return - close the rental
        new_end_date = start_date
        new_status = "returned"
    else:
        new_end_date = start_date + timedelta(days=data.new_days - 1)
        new_status = rental["status"]
    
    # Calculate financial adjustment
    is_refund = data.difference_amount < 0

    # ── HARD CAP: refund can NEVER exceed what the customer actually paid ─────
    old_paid = float(rental.get("paid_amount", 0) or 0)
    if is_refund:
        max_refund = old_paid
        if abs(data.difference_amount) > max_refund + 0.01:
            data.difference_amount = -round(max_refund, 2)
    # Also cap any explicit refund_amount
    if data.refund_amount and data.refund_amount > old_paid:
        data.refund_amount = round(old_paid, 2)
    # ─────────────────────────────────────────────────────────────────────────
    
    # ========== DEFERRED REFUND LOGIC (Días a descontar) ==========
    deferred_refund_amount = 0
    create_cash_movement = True
    
    if data.discount_days and data.discount_days > 0 and data.defer_refund:
        deferred_refund_amount = data.refund_amount or 0
        if deferred_refund_amount > 0:
            create_cash_movement = False
    
    # CRITICAL: Validate cash session BEFORE any data changes if a movement is needed
    if data.difference_amount != 0 and create_cash_movement:
        date_check = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        session_check = await db.cash_sessions.find_one({**current_user.get_store_filter(), **{"date": date_check, "status": "open"}})
        if not session_check:
            raise HTTPException(
                status_code=400,
                detail="No hay sesión de caja activa. Abre la caja primero desde 'Gestión de Caja'."
            )
    
    # Update rental fields
    # CRITICAL FIX: If it's an extension (difference_amount > 0), register it as paid
    # to prevent staff from collecting the same amount again via "Quick Payment"
    # old_paid already defined above (used for hard cap)
    if data.difference_amount > 0:
        # Extension: charge was collected → update paid_amount
        new_paid = round(old_paid + data.difference_amount, 2)
    else:
        # Refund or no change: paid_amount stays the same (refund reduces total, not paid)
        new_paid = old_paid
    
    new_pending = data.new_total - new_paid
    
    update_fields = {
        "days": data.new_days,
        "end_date": new_end_date.isoformat(),
        "total_amount": data.new_total,
        "paid_amount": new_paid,
        "pending_amount": max(0, new_pending)
    }
    
    # Store deferred refund info on the rental for later settlement
    if deferred_refund_amount > 0:
        update_fields["pending_refund"] = deferred_refund_amount
        update_fields["discount_days"] = data.discount_days
        update_fields["discount_reason"] = f"Ajuste de {data.discount_days} día(s) a descontar"
        update_fields["discount_date"] = datetime.now(timezone.utc).isoformat()
        # Store chargeable days for reference
        if data.chargable_days is not None:
            update_fields["chargable_days"] = data.chargable_days
    elif data.discount_days and data.discount_days > 0:
        # Discount days applied but refund processed immediately (not deferred)
        update_fields["pending_refund"] = 0  # Ensure no pending refund
        update_fields["discount_days"] = data.discount_days
        update_fields["discount_reason"] = f"Ajuste de {data.discount_days} día(s) - abonado inmediatamente"
        update_fields["discount_date"] = datetime.now(timezone.utc).isoformat()
        if data.chargable_days is not None:
            update_fields["chargable_days"] = data.chargable_days
    
    # If 0 days (same day return), mark all items as returned and update inventory
    if data.new_days == 0:
        update_fields["status"] = "returned"
        update_fields["actual_return_date"] = datetime.now(timezone.utc).isoformat()
        
        # Mark all items as returned
        returned_items = []
        for item in rental.get("items", []):
            item["returned"] = True
            item["return_date"] = datetime.now(timezone.utc).isoformat()
            returned_items.append(item)
            
            # Update item status in inventory
            item_id = item.get("id") or item.get("item_id")
            if item_id:
                await db.items.update_one(
                    {"id": item_id},
                    {"$set": {"status": "available"}}
                )
        update_fields["items"] = returned_items
    
    await db.rentals.update_one(
        {"id": rental_id},
        {"$set": update_fields}
    )
    
    # Create cash movement ONLY if:
    # 1. There's a price change AND
    # 2. We're NOT deferring the refund (or it's an extension/charge)
    cash_movement_id = None
    operation_number = None
    
    if data.difference_amount != 0 and create_cash_movement:
        # Validate active cash session FIRST
        date = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        active_session = await db.cash_sessions.find_one({**current_user.get_store_filter(), **{"date": date, "status": "open"}})
        
        if not active_session:
            raise HTTPException(
                status_code=400,
                detail="No hay sesión de caja activa. Abre la caja primero desde 'Gestión de Caja'."
            )
        
        customer_name = rental.get("customer_name", "Cliente")
        
        # Determine movement type
        movement_type = "refund" if is_refund else "income"
        
        # Create appropriate concept
        if is_refund:
            concept = f"Devolución ajuste Alquiler ID: {rental_id[:8].upper()} (De {old_days} a {data.new_days} días)"
        else:
            concept = f"Ampliación Alquiler ID: {rental_id[:8].upper()} (De {old_days} a {data.new_days} días)"
        
        cash_movement_id = str(uuid.uuid4())
        operation_number = await get_next_operation_number(current_user.store_id)
        dedup_key = f"adj_{rental_id}_{old_days}_{data.new_days}_{round(abs(data.difference_amount), 2)}"
        existing = await db.cash_movements.find_one({"dedup_key": dedup_key, "store_id": current_user.store_id})
        if existing:
            cash_movement_id = existing["id"]
            operation_number = existing.get("operation_number")
        else:
            cash_doc = {
                "id": cash_movement_id,
                "store_id": current_user.store_id,
                "operation_number": operation_number,
                "session_id": active_session["id"],
                "movement_type": movement_type,
                "amount": abs(data.difference_amount),
                "payment_method": data.payment_method,
                "category": "rental_adjustment",
                "concept": concept,
                "reference_id": f"{rental_id}_adj_{cash_movement_id[:8]}",
                "notes": f"Modificación de duración: {old_days}→{data.new_days} días. Total: €{old_total:.2f}→€{data.new_total:.2f}",
                "rental_id": rental_id,
                "customer_name": customer_name,
                "dedup_key": dedup_key,
                "created_by": current_user.username,
                "created_at": datetime.now(timezone.utc).isoformat()
            }
            await db.cash_movements.insert_one(cash_doc)
    
    updated = await db.rentals.find_one({**current_user.get_store_filter(), **{"id": rental_id}}, {"_id": 0})
    
    return {
        "rental": RentalResponse(**updated),
        "operation_number": operation_number,
        "old_days": old_days,
        "new_days": data.new_days,
        "old_total": old_total,
        "new_total": data.new_total,
        "difference": data.difference_amount,
        "is_refund": is_refund,
        # Deferred refund info
        "deferred_refund": deferred_refund_amount > 0,
        "pending_refund_amount": deferred_refund_amount,
        "discount_days": data.discount_days or 0
    }


# =================== EXTEND ITEMS (Item-Level Extension with Tariff Calculation) ====================


def _calculate_price_from_ticket(items: list, days: int, packs: list, tariffs: list) -> float:
    """
    TICKET-FAITHFUL pricing: Calculate total price for a list of rental items for `days` days.

    Logic:
    1. Items with pack_instance_id + pack_id → priced as ONE pack using stored pack_id
    2. Items with unit_price stored → use (unit_price / original_item_days) * days for proportional calc
    3. Items without either → fall back to individual tariff by item_type
    
    This respects the pack choice and price made at sale time, not the current DB state.
    """
    if not items or not days or days <= 0:
        return 0

    packs_by_id = {p["id"]: p for p in (packs or []) if p.get("id")}

    total = 0.0
    processed_instance_ids = set()

    for item in items:
        instance_id = item.get("pack_instance_id")
        pack_id = item.get("pack_id")
        unit_price = item.get("unit_price") or 0
        item_days = item.get("item_days") or item.get("days") or 1

        if instance_id and pack_id:
            # Only process each pack instance once
            if instance_id in processed_instance_ids:
                continue
            processed_instance_ids.add(instance_id)

            pack = packs_by_id.get(pack_id)
            if pack:
                total += _get_pack_price(pack, days)
            else:
                # Pack deleted from DB — use stored unit_price for all items in this instance
                for i in items:
                    if i.get("pack_instance_id") == instance_id:
                        i_price = i.get("unit_price") or 0
                        i_days = i.get("item_days") or i.get("days") or 1
                        if i_price > 0 and i_days > 0:
                            # Proportional: daily rate * new days
                            daily_rate = i_price / i_days
                            total += daily_rate * days
                        else:
                            total += _get_tariff_price(tariffs, i.get("item_type", ""), days)
        else:
            # Loose item (no pack)
            # First try to use stored unit_price for proportional calculation
            if unit_price > 0 and item_days > 0:
                daily_rate = unit_price / item_days
                total += daily_rate * days
            else:
                # Fall back to tariff
                total += _get_tariff_price(tariffs, item.get("item_type", ""), days)

    return round(total, 2)


@router.post("/rentals/{rental_id}/extend-items")
async def extend_rental_items(rental_id: str, data: ExtendItemsRequest, current_user: CurrentUser = Depends(get_current_user)):
    """
    Extend specific items in a rental with tariff-based price recalculation.
    
    Flow:
    1. Get all item_types in the rental (including already returned and pending)
    2. Calculate price for OLD days using tariff table
    3. Calculate price for NEW days using tariff table
    4. Difference = new_price - old_price = amount to charge
    5. Update rental end_date, days, total_amount
    6. Create cash movement for the difference
    """
    try:
        rental = await db.rentals.find_one({**current_user.get_store_filter(), "id": rental_id}, {"_id": 0})
        if not rental:
            raise HTTPException(status_code=404, detail="Alquiler no encontrado")
        
        if rental["status"] not in ["active", "partial"]:
            raise HTTPException(status_code=400, detail="Solo se pueden extender alquileres activos")
        
        # Verify requested barcodes are actually in the rental and not returned
        pending_barcodes = [i["barcode"] for i in rental["items"] if not i.get("returned", False)]
        for bc in data.barcodes:
            if bc not in pending_barcodes:
                raise HTTPException(status_code=400, detail=f"Artículo {bc} no está pendiente en este alquiler")
        
        old_days = rental["days"]
        old_total = rental["total_amount"]
        paid_amount = float(rental.get("paid_amount", 0) or 0)

        # ──────────────────────────────────────────────────────────────────────────
        # TICKET-FAITHFUL PRICING: use pack_id and unit_price stored IN the ticket.
        # Never re-evaluate item composition against DB packs.
        # This ensures manually-modified packs (e.g. ski swaps) are priced correctly.
        # ──────────────────────────────────────────────────────────────────────────
        store_filter = current_user.get_store_filter()
        packs   = await db.packs.find(store_filter, {"_id": 0}).to_list(100)
        tariffs = await db.tariffs.find(store_filter, {"_id": 0}).to_list(100)

        # Step 1 – Isolate ACTIVE items (ignore returned ones)
        all_items    = rental.get("items", [])
        active_items = [i for i in all_items if not i.get("returned", False)]

        # Step 2 – Calculate tariff prices for OLD days (needed for logging and proportional calc)
        price_old_days = _calculate_price_from_ticket(active_items, old_days, packs, tariffs)
        
        # Step 3 – New theoretical cost for active items at the NEW total days
        price_new_days = _calculate_price_from_ticket(active_items, data.new_days, packs, tariffs)

        # Step 4 – "Already paid for active items" (proportional to their tariff share)
        #
        # If some items were returned + refunded, rental.paid_amount reflects only
        # what was actually collected. We need to isolate the portion that corresponds
        # to the ACTIVE items using the ratio of their tariff cost vs the full ticket.
        #
        #   active_ratio  = tariff(active_items, old_days) / tariff(all_items, old_days)
        #   paid_for_active = paid_amount × active_ratio
        #
        # If tariff data is unavailable (deleted packs/tariffs), fall back to
        # using paid_amount directly (conservative: treats everything as "active").
        price_all_old = _calculate_price_from_ticket(all_items, old_days, packs, tariffs)

        if price_all_old and price_all_old > 0:
            active_ratio = price_old_days / price_all_old
            paid_for_active = round(paid_amount * active_ratio, 2)
        else:
            # Fallback: no tariff data → use paid_amount as-is
            paid_for_active = paid_amount

        # Step 5 – Delta to charge (Extension can only ADD days, never refund)
        # The customer owes: new_cost_for_active_items - what_they_already_paid_for_active_items
        difference = round(max(0.0, price_new_days - paid_for_active), 2)
        
        # Log calculation details for debugging
        logger.info(f"[EXTEND] rental={rental_id[:8]}, old_days={old_days}, new_days={data.new_days}")
        logger.info(f"[EXTEND] active_items={len(active_items)}, all_items={len(all_items)}")
        logger.info(f"[EXTEND] price_old_days={price_old_days}, price_new_days={price_new_days}")
        logger.info(f"[EXTEND] price_all_old={price_all_old}, paid_amount={paid_amount}")
        logger.info(f"[EXTEND] active_ratio={price_old_days/price_all_old if price_all_old else 'N/A'}, paid_for_active={paid_for_active}")
        logger.info(f"[EXTEND] difference_to_charge={difference}")
        
        # CRITICAL: Validate cash session BEFORE making any changes if there's a charge
        if difference > 0:
            date = datetime.now(timezone.utc).strftime("%Y-%m-%d")
            active_session = await db.cash_sessions.find_one({**store_filter, "date": date, "status": "open"})
            if not active_session:
                raise HTTPException(
                    status_code=400,
                    detail="No hay sesión de caja activa. Abre la caja primero."
                )
        
        # Update rental
        start_date = datetime.fromisoformat(rental["start_date"].replace('Z', '+00:00'))
        new_end_date = start_date + timedelta(days=data.new_days - 1)
        
        # New total = old total + the extension charge
        new_total = round(old_total + difference, 2)
        
        # CRITICAL FIX: When the extension is paid, update paid_amount too.
        # Without this, paid_amount stays the same → pending_amount shows the extension
        # as still owed → staff collects again → duplicate cash movement.
        new_paid = round(rental["paid_amount"] + max(0, difference), 2)
        new_pending = max(0, round(new_total - new_paid, 2))
        
        update_fields = {
            "days": data.new_days,
            "end_date": new_end_date.isoformat(),
            "total_amount": new_total,
            "paid_amount": new_paid,
            "pending_amount": new_pending
        }
        
        await db.rentals.update_one({"id": rental_id}, {"$set": update_fields})
        
        # Create cash movement for the difference if > 0
        cash_movement_id = None
        operation_number = None
        
        if difference > 0:
            date = datetime.now(timezone.utc).strftime("%Y-%m-%d")
            active_session = await db.cash_sessions.find_one({**store_filter, "date": date, "status": "open"})
            
            if not active_session:
                raise HTTPException(
                    status_code=400,
                    detail="No hay sesión de caja activa. Abre la caja primero."
                )
            
            customer_name = rental.get("customer_name", "Cliente")
            operation_number = await get_next_operation_number(current_user.store_id)
            cash_movement_id = str(uuid.uuid4())
            
            extended_items_str = ", ".join(data.barcodes[:3])
            if len(data.barcodes) > 3:
                extended_items_str += f" +{len(data.barcodes)-3}"
            
            # Dedup key: prevents duplicate movements if endpoint called twice for same extension
            dedup_key = f"ext_{rental_id}_{data.new_days}_{round(difference, 2)}"
            existing = await db.cash_movements.find_one({"dedup_key": dedup_key, "store_id": current_user.store_id})
            if existing:
                # Already recorded – skip to avoid duplicate
                cash_movement_id = existing["id"]
                operation_number = existing.get("operation_number")
            else:
                payment_detail = data.payment_detail or {}
                cash_part = payment_detail.get("cash", 0) if data.payment_method == "mixed" else 0
                card_part = payment_detail.get("card", 0) if data.payment_method == "mixed" else 0

                if data.payment_method == "mixed" and (cash_part > 0 or card_part > 0):
                    # MIXED: create two movements
                    for part_amount, part_method in [(cash_part, "cash"), (card_part, "card")]:
                        if part_amount > 0:
                            await db.cash_movements.insert_one({
                                "id": str(uuid.uuid4()),
                                "store_id": current_user.store_id,
                                "operation_number": operation_number,
                                "session_id": active_session["id"],
                                "movement_type": "income",
                                "amount": round(part_amount, 2),
                                "payment_method": part_method,
                                "category": "rental_extension",
                                "concept": f"Ampliación #{rental_id[:8].upper()} ({extended_items_str}) - {old_days}→{data.new_days} días ({part_method})",
                                "reference_id": rental_id,
                                "customer_name": customer_name,
                                "notes": f"Extensión {len(data.barcodes)} artículo(s): {old_days}→{data.new_days} días — Pago mixto",
                                "rental_id": rental_id,
                                "dedup_key": f"{dedup_key}_{part_method}",
                                "created_by": current_user.username,
                                "created_at": datetime.now(timezone.utc).isoformat()
                            })
                else:
                    cash_doc = {
                        "id": cash_movement_id,
                        "store_id": current_user.store_id,
                        "operation_number": operation_number,
                        "session_id": active_session["id"],
                        "movement_type": "income",
                        "amount": difference,
                        "payment_method": data.payment_method,
                        "category": "rental_extension",
                        "concept": f"Ampliación Items #{rental_id[:8].upper()} ({extended_items_str}) - {old_days}→{data.new_days} días",
                        "reference_id": rental_id,
                        "customer_name": customer_name,
                        "notes": f"Extensión de {len(data.barcodes)} artículo(s): {old_days}→{data.new_days} días. Tarifa: €{price_old_days:.2f}→€{price_new_days:.2f}",
                        "rental_id": rental_id,
                        "dedup_key": dedup_key,
                        "created_by": current_user.username,
                        "created_at": datetime.now(timezone.utc).isoformat()
                    }
                    await db.cash_movements.insert_one(cash_doc)
        
        updated = await db.rentals.find_one({**store_filter, "id": rental_id}, {"_id": 0})
        
        return {
            "rental": RentalResponse(**updated),
            "old_days": old_days,
            "new_days": data.new_days,
            "price_old_days": price_old_days,
            "price_new_days": price_new_days,
            "difference": difference,
            "new_total": new_total,
            "operation_number": operation_number
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"[EXTEND] Error processing extension for rental {rental_id}: {str(e)}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Error interno al procesar extensión: {str(e)}")

# =================== CALCULATE EXTENSION PRICE (Preview without executing) ====================
@router.post("/rentals/{rental_id}/calculate-extension")
async def calculate_extension_price(rental_id: str, data: ExtendItemsRequest, current_user: CurrentUser = Depends(get_current_user)):
    """
    Preview the price difference for extending items without actually processing it.
    
    Uses the same proportional calculation as extend-items to accurately show
    what the customer will be charged, even after partial returns/refunds.
    """
    rental = await db.rentals.find_one({**current_user.get_store_filter(), "id": rental_id}, {"_id": 0})
    if not rental:
        raise HTTPException(status_code=404, detail="Alquiler no encontrado")
    
    # ──────────────────────────────────────────────────────────────────────────
    # TICKET-FAITHFUL PRICING: use pack_id and unit_price stored IN the ticket.
    # Never re-evaluate item composition against DB packs.
    # ──────────────────────────────────────────────────────────────────────────
    store_filter = current_user.get_store_filter()
    packs = await db.packs.find(store_filter, {"_id": 0}).to_list(100)
    tariffs = await db.tariffs.find(store_filter, {"_id": 0}).to_list(100)
    
    old_days = rental["days"]
    paid_amount = float(rental.get("paid_amount", 0) or 0)
    all_items = rental.get("items", [])
    active_items = [i for i in all_items if not i.get("returned", False)]
    
    # Tariff prices
    price_old_days = _calculate_price_from_ticket(active_items, old_days, packs, tariffs)
    price_new_days = _calculate_price_from_ticket(active_items, data.new_days, packs, tariffs)
    price_all_old = _calculate_price_from_ticket(all_items, old_days, packs, tariffs)
    
    # Calculate what was proportionally paid for active items
    if price_all_old and price_all_old > 0:
        active_ratio = price_old_days / price_all_old
        paid_for_active = round(paid_amount * active_ratio, 2)
    else:
        paid_for_active = paid_amount
    
    # The difference to charge is: new_cost - what_was_paid_for_active
    difference = round(max(0.0, price_new_days - paid_for_active), 2)
    
    return {
        "old_days": old_days,
        "new_days": data.new_days,
        "price_old_days": price_old_days,
        "price_new_days": price_new_days,
        "paid_for_active": paid_for_active,
        "difference": difference,
        "current_total": rental["total_amount"],
        "new_total": round(rental["total_amount"] + difference, 2),
        "active_items": len(active_items),
        "total_items": len(all_items)
    }


@router.patch("/rentals/{rental_id}/days")
async def update_rental_days(rental_id: str, update_data: UpdateRentalDaysRequest, current_user: CurrentUser = Depends(get_current_user)):
    rental = await db.rentals.find_one({**current_user.get_store_filter(), **{"id": rental_id}})
    if not rental:
        raise HTTPException(status_code=404, detail="Rental not found")
    
    if rental["status"] not in ["active", "partial"]:
        raise HTTPException(status_code=400, detail="Cannot modify closed rental")
    
    # Calculate new end date
    start_date = datetime.fromisoformat(rental["start_date"].replace('Z', '+00:00'))
    new_end_date = start_date + timedelta(days=update_data.days - 1)
    
    # Calculate difference for cash register
    old_total = rental["total_amount"]
    price_difference = update_data.new_total - old_total
    
    # Update rental
    new_pending = update_data.new_total - rental["paid_amount"]
    await db.rentals.update_one(
        {"id": rental_id},
        {
            "$set": {
                "days": update_data.days,
                "end_date": new_end_date.isoformat(),
                "total_amount": update_data.new_total,
                "pending_amount": new_pending
            }
        }
    )
    
    # Create cash movement if there's a price difference
    if price_difference != 0:
        # Validate active cash session FIRST
        date = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        active_session = await db.cash_sessions.find_one({**current_user.get_store_filter(), **{"date": date, "status": "open"}})
        
        if not active_session:
            raise HTTPException(
                status_code=400,
                detail="No hay sesión de caja activa. Abre la caja primero desde 'Gestión de Caja'."
            )
        
        customer_name = rental.get("customer_name", "Cliente")
        movement_type = "income" if price_difference > 0 else "expense"
        concept = f"Ampliación Alquiler #{rental_id[:8]} - {customer_name}" if price_difference > 0 else f"Reducción Alquiler #{rental_id[:8]} - {customer_name}"
        
        operation_number = await get_next_operation_number(current_user.store_id)
        cash_doc = {
            "id": str(uuid.uuid4()),
            "store_id": current_user.store_id,
            "operation_number": operation_number,
            "session_id": active_session["id"],
            "movement_type": movement_type,
            "notes": f"Modificación de {rental['days']} a {update_data.days} días",
            "rental_id": rental_id,
            "customer_name": customer_name,
            "created_by": current_user.username,
            "created_at": datetime.now(timezone.utc).isoformat()
        }
        await db.cash_movements.insert_one(cash_doc)
    
    updated = await db.rentals.find_one({**current_user.get_store_filter(), **{"id": rental_id}}, {"_id": 0})
    return RentalResponse(**updated)



@router.patch("/rentals/{rental_id}/payment-method")
async def update_rental_payment_method(
    rental_id: str, 
    data: UpdatePaymentMethodRequest, 
    current_user: CurrentUser = Depends(get_current_user)
):
    """
    Update payment method for a rental with automatic financial reconciliation.
    
    RECONCILIATION LOGIC:
    - CASE 1: Income -> Income (e.g., cash -> card): Move amount between cash registers
    - CASE 2: Income -> Debt (e.g., cash -> pending): Remove from cash register (it was an error)
    - CASE 3: Debt -> Income (e.g., pending -> card): Add to cash register (payment received)
    """
    rental = await db.rentals.find_one({**current_user.get_store_filter(), **{"id": rental_id}}, {"_id": 0})
    if not rental:
        raise HTTPException(status_code=404, detail="Rental not found")
    
    old_method = rental.get("payment_method", "cash")
    new_method = data.new_payment_method
    
    # Calculate amount based on the payment method change scenario
    if is_unpaid_method(old_method) and is_paid_method(new_method):
        # Pending -> Paid: Use total_amount (the amount being paid)
        amount = rental.get("total_amount", 0)
    else:
        # Paid -> Paid or Paid -> Pending: Use paid_amount
        amount = rental.get("paid_amount", rental.get("total_amount", 0))
    
    # Validate new payment method
    if new_method not in PAID_METHODS and new_method not in UNPAID_METHODS:
        raise HTTPException(status_code=400, detail=f"Invalid payment method: {new_method}")
    
    # Skip if no change
    if old_method == new_method:
        return {"message": "No changes needed", "rental": rental}
    
    # Determine old and new states
    old_is_paid = is_paid_method(old_method)
    new_is_paid = is_paid_method(new_method)
    old_is_unpaid = is_unpaid_method(old_method)
    new_is_unpaid = is_unpaid_method(new_method)
    
    customer = await db.customers.find_one({**current_user.get_store_filter(), **{"id": rental["customer_id"]}}, {"_id": 0})
    customer_name = customer.get("name", "Cliente") if customer else "Cliente"
    
    reconciliation_action = ""
    
    # Get current active cash session
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    active_session = await db.cash_sessions.find_one({**current_user.get_store_filter(), **{"date": today, "status": "open"}})
    
    if not active_session:
        raise HTTPException(status_code=400, detail="No active cash session. Please open the cash register first.")
    
    session_id = active_session["id"]
    
    # ========== CASE 1: Income -> Income (Move between cash registers) ==========
    if old_is_paid and new_is_paid:
        reconciliation_action = "moved_between_registers"
        
        # Remove from old cash register
        await db.cash_movements.insert_one({"store_id": current_user.store_id, 
            "id": str(uuid.uuid4()),
            "session_id": session_id,  # CRITICAL: Link to cash session
            "date": datetime.now(timezone.utc).isoformat(),
            "movement_type": "adjustment",  # Use movement_type for consistency
            "type": "adjustment",
            "amount": -amount,  # Negative = removal
            "payment_method": old_method,
            "category": "rental",  # Required field
            "concept": f"Corrección método de pago (Alquiler #{rental_id[:8]}) - De {PAYMENT_METHOD_LABELS.get(old_method, old_method)} a {PAYMENT_METHOD_LABELS.get(new_method, new_method)}",
            "reference_id": rental_id,  # Use reference_id instead of rental_id
            "notes": f"Cambio de método de pago: {old_method} → {new_method}",  # Required field
            "created_by": current_user.username,  # Required field
            "user": current_user.username,
            "created_at": datetime.now(timezone.utc).isoformat()
        })
        
        # Add to new cash register
        await db.cash_movements.insert_one({"store_id": current_user.store_id, 
            "id": str(uuid.uuid4()),
            "session_id": session_id,  # CRITICAL: Link to cash session
            "date": datetime.now(timezone.utc).isoformat(),
            "movement_type": "income",  # Use movement_type for consistency
            "type": "income",
            "amount": amount,
            "payment_method": new_method,
            "category": "rental",  # Required field
            "concept": f"Corrección método de pago (Alquiler #{rental_id[:8]}) - De {PAYMENT_METHOD_LABELS.get(old_method, old_method)} a {PAYMENT_METHOD_LABELS.get(new_method, new_method)}",
            "reference_id": rental_id,  # Use reference_id instead of rental_id
            "notes": f"Cambio de método de pago: {old_method} → {new_method}",  # Required field
            "created_by": current_user.username,  # Required field
            "user": current_user.username,
            "created_at": datetime.now(timezone.utc).isoformat()
        })
    
    # ========== CASE 2: Income -> Debt (Remove from cash - it was an error) ==========
    elif old_is_paid and new_is_unpaid:
        reconciliation_action = "removed_from_cash"
        
        # Remove from cash register (negative adjustment)
        await db.cash_movements.insert_one({"store_id": current_user.store_id, 
            "id": str(uuid.uuid4()),
            "session_id": session_id,  # CRITICAL: Link to cash session
            "date": datetime.now(timezone.utc).isoformat(),
            "movement_type": "adjustment",  # Use movement_type for consistency
            "type": "adjustment",
            "amount": -amount,  # Negative = removal
            "payment_method": old_method,
            "category": "rental",  # Required field
            "concept": f"Corrección: Alquiler #{rental_id[:8]} marcado como {PAYMENT_METHOD_LABELS.get(new_method, new_method)} - {customer_name}",
            "reference_id": rental_id,  # Use reference_id instead of rental_id
            "notes": f"Cambio de método de pago: {old_method} → {new_method}",  # Required field
            "created_by": current_user.username,  # Required field
            "user": current_user.username,
            "created_at": datetime.now(timezone.utc).isoformat()
        })
        
        # Update rental to unpaid status
        await db.rentals.update_one(
            {"id": rental_id},
            {"$set": {"pending_amount": amount, "paid_amount": 0}}
        )
    
    # ========== CASE 3: Debt -> Income (Add to cash - payment received) ==========
    elif old_is_unpaid and new_is_paid:
        reconciliation_action = "added_to_cash"
        
        # Add to cash register
        await db.cash_movements.insert_one({"store_id": current_user.store_id, 
            "id": str(uuid.uuid4()),
            "session_id": session_id,  # CRITICAL: Link to cash session
            "date": datetime.now(timezone.utc).isoformat(),
            "movement_type": "income",  # Use movement_type for consistency
            "type": "income",
            "amount": amount,
            "payment_method": new_method,
            "category": "rental",  # Required field
            "concept": f"Cobro de {PAYMENT_METHOD_LABELS.get(old_method, old_method)} - Alquiler #{rental_id[:8]} - {customer_name}",
            "reference_id": rental_id,  # Use reference_id instead of rental_id
            "notes": f"Cambio de método de pago: {old_method} → {new_method}",  # Required field
            "created_by": current_user.username,  # Required field
            "user": current_user.username,
            "created_at": datetime.now(timezone.utc).isoformat()
        })
        
        # Update rental to paid status
        await db.rentals.update_one(
            {"id": rental_id},
            {"$set": {"pending_amount": 0, "paid_amount": amount}}
        )
    
    # Update rental payment method
    await db.rentals.update_one(
        {"id": rental_id},
        {"$set": {"payment_method": new_method}}
    )
    
    # Get updated rental
    updated_rental = await db.rentals.find_one({**current_user.get_store_filter(), **{"id": rental_id}}, {"_id": 0})
    
    return {
        "message": "Payment method updated successfully",
        "rental": updated_rental,
        "reconciliation": {
            "action": reconciliation_action,
            "old_method": PAYMENT_METHOD_LABELS.get(old_method, old_method),
            "new_method": PAYMENT_METHOD_LABELS.get(new_method, new_method),
            "amount": amount
        }
    }

# Refund request model
@router.get("/rentals/{rental_id}/calculate-refund")
async def calculate_refund_preview(
    rental_id: str,
    days_to_refund: int,
    current_user: CurrentUser = Depends(get_current_user)
):
    """
    SERVER-SIDE refund calculation. Returns the mathematically correct refund amount.
    Formula: Refund = paid_amount - (adjusted_cost_for_days_used)
    adjusted_cost respects tariff tiers AND preserves the original discount ratio.
    Hard cap: refund can never exceed paid_amount.
    """
    store_filter = current_user.get_store_filter()
    rental = await db.rentals.find_one({**store_filter, "id": rental_id}, {"_id": 0})
    if not rental:
        raise HTTPException(status_code=404, detail="Alquiler no encontrado")

    paid_amount = float(rental.get("paid_amount", 0) or 0)
    original_days = int(rental.get("days", 1) or 1)
    days_used = max(0, original_days - days_to_refund)

    packs   = await db.packs.find(store_filter, {"_id": 0}).to_list(100)
    tariffs = await db.tariffs.find(store_filter, {"_id": 0}).to_list(100)

    active_items = [i for i in rental.get("items", []) if not i.get("returned", False)]

    # Tariff price for the full original duration (used to derive the discount ratio)
    tariff_full = _calculate_price_from_ticket(active_items, original_days, packs, tariffs)

    # Discount ratio: actual paid vs what the tariff calculates for full duration.
    # If tariff_full == 0 (items deleted, tariff not found, etc.) use proportional fallback.
    if tariff_full and tariff_full > 0:
        discount_ratio = paid_amount / tariff_full
        # Adjusted cost for the days actually used
        if days_used > 0:
            tariff_used = _calculate_price_from_ticket(active_items, days_used, packs, tariffs)
            adjusted_cost = round(tariff_used * discount_ratio, 2)
        else:
            adjusted_cost = 0.0
    else:
        # Fallback: proportional (no tariff data available)
        discount_ratio = 1.0
        if original_days > 0 and days_used > 0:
            adjusted_cost = round(paid_amount * (days_used / original_days), 2)
        else:
            adjusted_cost = 0.0

    # Refund = what was paid - adjusted cost for days actually used
    refund = round(paid_amount - adjusted_cost, 2)

    # ── HARD CAP (absolute financial safety) ─────────────────────────────────
    # Under no circumstances can the refund exceed what was actually paid.
    refund = min(refund, paid_amount)
    refund = max(0.0, refund)
    # ─────────────────────────────────────────────────────────────────────────

    return {
        "refund_amount":   round(refund, 2),
        "adjusted_cost":   adjusted_cost,
        "days_used":       days_used,
        "days_to_refund":  days_to_refund,
        "paid_amount":     paid_amount,
        "discount_ratio":  round(discount_ratio, 4),
    }


@router.post("/rentals/{rental_id}/refund")
async def process_refund(rental_id: str, refund: RefundRequest, current_user: CurrentUser = Depends(get_current_user)):
    """
    Process a partial refund for unused days.
    Recalculates the safe amount SERVER-SIDE and enforces the hard cap,
    regardless of what the frontend sends.
    """
    store_filter = current_user.get_store_filter()
    rental = await db.rentals.find_one({**store_filter, "id": rental_id}, {"_id": 0})
    if not rental:
        raise HTTPException(status_code=404, detail="Rental not found")

    if rental["status"] not in ["active", "partial"]:
        raise HTTPException(status_code=400, detail="No se puede reembolsar un alquiler cerrado")

    if refund.days_to_refund <= 0:
        raise HTTPException(status_code=400, detail="Debe especificar al menos 1 día a reembolsar")

    paid_amount   = float(rental.get("paid_amount", 0) or 0)
    original_days = int(rental.get("days", 1) or 1)
    days_used     = max(0, original_days - refund.days_to_refund)

    # ── SERVER-SIDE recalculation (never trust the client amount) ─────────────
    packs   = await db.packs.find(store_filter, {"_id": 0}).to_list(100)
    tariffs = await db.tariffs.find(store_filter, {"_id": 0}).to_list(100)
    active_items = [i for i in rental.get("items", []) if not i.get("returned", False)]

    tariff_full = _calculate_price_from_ticket(active_items, original_days, packs, tariffs)
    if tariff_full and tariff_full > 0:
        discount_ratio = (paid_amount / tariff_full)
        if days_used > 0:
            tariff_used = _calculate_price_from_ticket(active_items, days_used, packs, tariffs)
            adjusted_cost = round(tariff_used * discount_ratio, 2)
        else:
            adjusted_cost = 0.0
    else:
        # Proportional fallback
        discount_ratio = 1.0
        adjusted_cost = round(paid_amount * (days_used / original_days), 2) if original_days > 0 and days_used > 0 else 0.0

    safe_refund = round(paid_amount - adjusted_cost, 2)

    # ── HARD CAP ─────────────────────────────────────────────────────────────
    safe_refund = min(safe_refund, paid_amount)
    safe_refund = max(0.0, safe_refund)
    # ─────────────────────────────────────────────────────────────────────────

    if safe_refund <= 0:
        raise HTTPException(status_code=400, detail="El importe calculado de reembolso es cero o negativo")

    # Validate active cash session FIRST (before any data changes)
    date = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    active_session = await db.cash_sessions.find_one({**current_user.get_store_filter(), **{"date": date, "status": "open"}})
    
    if not active_session:
        raise HTTPException(
            status_code=400,
            detail="No hay sesión de caja activa. Abre la caja primero desde 'Gestión de Caja'."
        )
    
    # Get customer info
    customer = await db.customers.find_one({**current_user.get_store_filter(), **{"id": rental["customer_id"]}}, {"_id": 0})
    customer_name = customer["name"] if customer else rental.get("customer_name", "Cliente")

    # Calculate new values using safe_refund (server-side calculated)
    new_days = original_days - refund.days_to_refund
    new_total = round(rental["total_amount"] - safe_refund, 2)
    new_paid  = round(rental["paid_amount"]   - safe_refund, 2)
    new_pending = max(0, round(new_total - new_paid, 2))

    # Calculate new end date
    start_date   = datetime.fromisoformat(rental["start_date"].replace('Z', '+00:00'))
    new_end_date = start_date + timedelta(days=new_days - 1) if new_days > 0 else start_date

    # Update rental record
    await db.rentals.update_one(
        {"id": rental_id},
        {
            "$set": {
                "days":            new_days,
                "end_date":        new_end_date.isoformat(),
                "total_amount":    new_total,
                "paid_amount":     new_paid,
                "pending_amount":  new_pending,
            }
        }
    )

    # Create NEGATIVE cash movement (refund) — uses ORIGINAL payment method
    refund_movement_id = str(uuid.uuid4())
    operation_number   = await get_next_operation_number(current_user.store_id)
    original_payment_method = rental.get("payment_method", "cash")
    refund_doc = {
        "id":               refund_movement_id,
        "store_id":         current_user.store_id,
        "operation_number": operation_number,
        "session_id":       active_session["id"],
        "movement_type":    "expense",
        "amount":           safe_refund,           # ← always the capped server-calculated amount
        "payment_method":   original_payment_method,
        "category":         "refund",
        "concept":          f"Reembolso #{rental_id[:8]} - {customer_name} ({refund.days_to_refund} día(s))",
        "reference_id":     rental_id,
        "customer_name":    customer_name,
        "notes":            f"Reembolso {refund.days_to_refund} día(s) no disfrutado(s). {refund.reason}".strip(),
        "created_at":       datetime.now(timezone.utc).isoformat(),
        "created_by":       current_user.username,
    }
    await db.cash_movements.insert_one(refund_doc)
    
    updated_rental = await db.rentals.find_one({**current_user.get_store_filter(), **{"id": rental_id}}, {"_id": 0})
    
    return {
        "message": "Reembolso procesado correctamente",
        "operation_number": operation_number,
        "refund_amount": safe_refund,   # server-side capped amount
        "days_refunded": refund.days_to_refund,
        "new_days":     new_days,
        "new_total":    new_total,
        "rental":       updated_rental,
    }

@router.post("/rentals/{rental_id}/quick-return")
async def quick_return(rental_id: str, current_user: CurrentUser = Depends(get_current_user)):
    """
    Quick return: Mark ALL items as returned with one click
    Perfect for when staff receives all items physically
    """
    rental = await db.rentals.find_one({**current_user.get_store_filter(), **{"id": rental_id}}, {"_id": 0})
    if not rental:
        raise HTTPException(status_code=404, detail="Rental not found")
    
    if rental["status"] == "returned":
        raise HTTPException(status_code=400, detail="Rental already fully returned")
    
    # CRITICAL: Require open cash session for ALL returns
    date = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    active_session = await db.cash_sessions.find_one({**current_user.get_store_filter(), **{"date": date, "status": "open"}})
    if not active_session:
        raise HTTPException(
            status_code=400,
            detail="No hay sesión de caja activa. Abre la caja primero desde 'Gestión de Caja'."
        )
    
    # Mark all items as returned
    for item in rental["items"]:
        if item.get("returned"):
            continue  # Skip already returned items
            
        item["returned"] = True
        item["return_date"] = datetime.now(timezone.utc).isoformat()
        
        # Get the item document to check if it's generic
        item_doc = await db.items.find_one({**current_user.get_store_filter(), **{"id": item.get("item_id")}})
        
        if item_doc and item_doc.get("is_generic"):
            # GENERIC ITEM: Return stock
            quantity_to_return = item.get("quantity", 1)
            current_available = item_doc.get("stock_available", 0)
            total_stock = item_doc.get("stock_total", 0)
            new_available = min(current_available + quantity_to_return, total_stock)
            
            await db.items.update_one(
                {"id": item.get("item_id")},
                {"$set": {"stock_available": new_available}}
            )
        else:
            # REGULAR ITEM: Update status to available
            await db.items.update_one(
                {"barcode": item["barcode"]},
                {"$set": {"status": "available"}}
            )
    
    # Update rental status
    await db.rentals.update_one(
        {"id": rental_id},
        {
            "$set": {
                "items": rental["items"],
                "status": "returned",
                "actual_return_date": datetime.now(timezone.utc).isoformat()
            }
        }
    )
    
    return {"message": "Quick return successful", "items_returned": len(rental["items"])}

