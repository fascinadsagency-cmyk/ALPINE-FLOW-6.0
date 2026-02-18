from fastapi import APIRouter, HTTPException, Depends, Query, Body
from database import db
from models import (
    CashMovementCreate, CashMovementResponse,
    CashClosingCreate, CashSessionCreate,
    CashSessionResponse, CashClosingResponse
)
from helpers import (
    get_next_operation_number, get_next_closure_number,
    auto_close_stale_sessions, financial_service
)
from multitenant import get_current_user, CurrentUser, require_admin
import uuid
import logging
from datetime import datetime, timezone
from typing import Optional

router = APIRouter(prefix="/api")
logger = logging.getLogger(__name__)

@router.post("/cash/sessions")
async def create_cash_session(session: CashSessionCreate, current_user: CurrentUser = Depends(get_current_user)):
    """Open a new cash session/shift (simple state change in DB)"""
    date = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    
    # Auto-close stale sessions from previous days for this store before opening
    await auto_close_stale_sessions(store_id=current_user.store_id)
    
    # Check if there's already an open session for today
    existing_open = await db.cash_sessions.find_one({**current_user.get_store_filter(), **{"date": date, "status": "open"}})
    if existing_open:
        # Return existing session instead of error
        return CashSessionResponse(**{k: v for k, v in existing_open.items() if k != '_id'})
    
    # Get next session number for today
    sessions_today = await db.cash_sessions.count_documents({"date": date})
    session_number = sessions_today + 1
    
    session_id = str(uuid.uuid4())
    doc = {
        "id": session_id,
        "store_id": current_user.store_id,  # CRITICAL: Multi-tenant isolation
        "date": date,
        "session_number": session_number,
        "opened_at": datetime.now(timezone.utc).isoformat(),
        "opened_by": current_user.username,
        "opening_balance": session.opening_balance or 0,
        "status": "open",
        "closed_at": None,
        "closure_id": None,
        "notes": ""
    }
    await db.cash_sessions.insert_one(doc)
    return CashSessionResponse(**doc)

@router.post("/cash/sessions/open")
async def open_cash_session(session: CashSessionCreate, current_user: CurrentUser = Depends(get_current_user)):
    """Open a new cash session/shift (alias for compatibility)"""
    return await create_cash_session(session, current_user)

@router.get("/cash/sessions/active")
async def get_active_session(current_user: CurrentUser = Depends(get_current_user)):
    """Get the currently active (open) cash session"""
    date = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    session = await db.cash_sessions.find_one({**current_user.get_store_filter(), **{"date": date, "status": "open"}}, {"_id": 0})
    
    if not session:
        return None
    
    return CashSessionResponse(**session)

@router.get("/cash/sessions")
async def get_cash_sessions(current_user: CurrentUser = Depends(get_current_user)):
    """Get all cash sessions (history)"""
    sessions = await db.cash_sessions.find({**current_user.get_store_filter(), }, {"_id": 0}).sort("opened_at", -1).to_list(5000)
    return [CashSessionResponse(**s) for s in sessions]

# ==================== CASH MOVEMENTS ROUTES ====================

async def get_next_operation_number(store_id: int = None):
    """
    Generate sequential operation number in format AXXXXXX (A + 6 digits).
    Uses MongoDB atomic find_one_and_update with $inc for concurrency safety.
    Counter is PER-STORE: each store has its own independent sequence.
    Even if multiple PCs hit this at the same instant, $inc is atomic — no duplicates.
    """
    counter_id = f"operation_number_store_{store_id}" if store_id else "operation_number"
    counter = await db.counters.find_one_and_update(
        {"_id": counter_id},
        {"$inc": {"sequence": 1}},
        upsert=True,
        return_document=True
    )
    
    sequence = counter.get("sequence", 1)
    return f"A{sequence:06d}"

@router.post("/cash/movements")
async def create_cash_movement(movement: CashMovementCreate, current_user: CurrentUser = Depends(get_current_user)):
    # Check if there's an active session
    date = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    active_session = await db.cash_sessions.find_one({**current_user.get_store_filter(), **{"date": date, "status": "open"}})
    
    if not active_session:
        raise HTTPException(status_code=400, detail="No active cash session. Please open the cash register first.")
    
    movement_id = str(uuid.uuid4())
    operation_number = await get_next_operation_number(current_user.store_id)
    
    doc = {
        "id": movement_id,
        "store_id": current_user.store_id,
        "operation_number": operation_number,
        "session_id": active_session["id"],
        "movement_type": movement.movement_type,
        "amount": movement.amount,
        "payment_method": movement.payment_method,
        "category": movement.category,
        "concept": movement.concept,
        "reference_id": movement.reference_id,
        "notes": movement.notes or "",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "created_by": current_user.username
    }
    await db.cash_movements.insert_one(doc)
    return CashMovementResponse(**doc)

@router.get("/cash/movements")
async def get_cash_movements(
    date: Optional[str] = None,
    movement_type: Optional[str] = None,
    current_user: CurrentUser = Depends(get_current_user)
):
    """Get movements for ACTIVE SESSION only"""
    if not date:
        date = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    
    # Find active session
    active_session = await db.cash_sessions.find_one({**current_user.get_store_filter(), **{"date": date, "status": "open"}})
    
    if not active_session:
        return []  # No active session = no movements to show
    
    # Query movements by session_id
    query = {**current_user.get_store_filter(), "session_id": active_session["id"]}
    if movement_type:
        query["movement_type"] = movement_type
    
    movements = await db.cash_movements.find(query, {"_id": 0}).sort("created_at", -1).to_list(10000)
    # Filter out malformed documents missing required fields
    valid = [m for m in movements if m.get("movement_type") and m.get("payment_method") is not None]
    return [CashMovementResponse(**m) for m in valid]

@router.patch("/cash/movements/{movement_id}")
async def update_cash_movement(
    movement_id: str, 
    update_data: dict, 
    current_user: CurrentUser = Depends(get_current_user)
):
    """Update a cash movement (e.g., change payment method)"""
    # Find the movement
    movement = await db.cash_movements.find_one({**current_user.get_store_filter(), **{"id": movement_id}})
    
    if not movement:
        raise HTTPException(status_code=404, detail="Movement not found")
    
    # Only allow updating payment_method for now
    allowed_fields = {"payment_method"}
    filtered_update = {k: v for k, v in update_data.items() if k in allowed_fields}
    
    if not filtered_update:
        raise HTTPException(status_code=400, detail="No valid fields to update")
    
    # Validate payment_method
    if "payment_method" in filtered_update:
        if filtered_update["payment_method"] not in ["cash", "card"]:
            raise HTTPException(status_code=400, detail="Invalid payment method")
    
    # Update the movement
    await db.cash_movements.update_one(
        {"id": movement_id},
        {"$set": filtered_update}
    )
    
    return {"status": "success", "updated_fields": list(filtered_update.keys())}

@router.get("/cash/summary")
async def get_cash_summary(date: Optional[str] = None, current_user: CurrentUser = Depends(get_current_user)):
    """Get cash summary for ACTIVE SESSION only (not full day)"""
    if not date:
        date = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    
    # Find active session for this date
    active_session = await db.cash_sessions.find_one({**current_user.get_store_filter(), **{"date": date, "status": "open"}})
    
    # If no active session, return zeros
    if not active_session:
        return {
            "date": date,
            "session_id": None,
            "session_active": False,
            "opening_balance": 0,
            "total_income": 0,
            "total_expense": 0,
            "total_refunds": 0,
            "balance": 0,
            "by_payment_method": {},
            "movements_count": 0
        }
    
    # Get movements ONLY for active session
    movements = await db.cash_movements.find(
        {"session_id": active_session["id"]},
        {"_id": 0}
    ).to_list(10000)
    
    total_income = sum(m["amount"] for m in movements if m.get("movement_type") == "income")
    total_expense = sum(m["amount"] for m in movements if m.get("movement_type") == "expense")
    total_refunds = sum(m["amount"] for m in movements if m.get("movement_type") == "refund")
    total_adjustments = sum(m["amount"] for m in movements if m.get("movement_type") == "adjustment")
    
    # Group by payment method
    by_method = {}
    for m in movements:
        method = m.get("payment_method") or "cash"
        if method not in by_method:
            by_method[method] = {"income": 0, "expense": 0, "refund": 0, "adjustment": 0}
        movement_type = m.get("movement_type")
        if movement_type and movement_type in by_method[method]:
            by_method[method][movement_type] += m.get("amount", 0)
    
    # Net balance = Opening balance + Income - Expenses - Refunds + Adjustments
    balance = active_session["opening_balance"] + total_income - total_expense - total_refunds + total_adjustments
    
    return {
        "date": date,
        "session_id": active_session["id"],
        "session_active": True,
        "session_number": active_session.get("session_number", 1),
        "opening_balance": active_session["opening_balance"],
        "total_income": total_income,
        "total_expense": total_expense,
        "total_refunds": total_refunds,
        "total_adjustments": total_adjustments,
        "balance": balance,
        "by_payment_method": by_method,
        "movements_count": len(movements)
    }

@router.post("/cash/audit-sync")
async def audit_and_sync_cash_movements(current_user: CurrentUser = Depends(get_current_user)):
    """
    AUDITORÍA Y SINCRONIZACIÓN FORZADA DE CAJA
    Detecta alquileres/servicios pagados sin movimiento de caja y los crea automáticamente.
    Este endpoint asegura la integridad contable total.
    """
    date = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    
    # Find active session
    active_session = await db.cash_sessions.find_one({**current_user.get_store_filter(), **{"date": date, "status": "open"}})
    if not active_session:
        raise HTTPException(status_code=400, detail="No hay sesión de caja activa. Abre la caja primero.")
    
    session_id = active_session["id"]
    session_opened_at = active_session.get("opened_at", date)
    
    # Get all existing movement reference_ids for this session
    existing_movements = await db.cash_movements.find(
        {"session_id": session_id},
        {"reference_id": 1}
    ).to_list(1000)
    existing_refs = set(m.get("reference_id") for m in existing_movements if m.get("reference_id"))
    
    created_movements = []
    
    # 1. AUDIT RENTALS - Find paid rentals created after session opened without corresponding movement
    rentals_query = {
        "paid_amount": {"$gt": 0},
        "created_at": {"$gte": session_opened_at}
    }
    rentals = await db.rentals.find(rentals_query, {"_id": 0}).to_list(10000)
    
    for rental in rentals:
        if rental["id"] not in existing_refs:
            # Missing movement! Create it
            cash_movement_id = str(uuid.uuid4())
            operation_number = await get_next_operation_number(current_user.store_id)
            cash_doc = {
                "id": cash_movement_id,
                "store_id": current_user.store_id,
                "operation_number": operation_number,
                "session_id": session_id,
                "movement_type": "income",
                "amount": rental["paid_amount"],
                "payment_method": rental.get("payment_method", "cash"),
                "category": "rental",
                "concept": f"[SYNC] Alquiler #{rental['id'][:8]} - {rental.get('customer_name', 'Cliente')}",
                "reference_id": rental["id"],
                "customer_name": rental.get("customer_name", ""),
                "notes": f"Movimiento sincronizado automáticamente. Alquiler del {rental.get('start_date', date)}",
                "created_at": datetime.now(timezone.utc).isoformat(),
                "created_by": current_user.username
            }
            await db.cash_movements.insert_one(cash_doc)
            created_movements.append({
                "type": "rental",
                "operation_number": operation_number,
                "rental_id": rental["id"][:8],
                "amount": rental["paid_amount"],
                "payment_method": rental.get("payment_method", "cash")
            })
    
    # 2. AUDIT WORKSHOP REPAIRS - Find paid repairs without movement
    repairs_query = {
        "status": "delivered",
        "price": {"$gt": 0},
        "delivery_date": {"$gte": session_opened_at}
    }
    repairs = await db.external_repairs.find(repairs_query, {"_id": 0}).to_list(10000)
    
    for repair in repairs:
        if repair["id"] not in existing_refs:
            cash_movement_id = str(uuid.uuid4())
            operation_number = await get_next_operation_number(current_user.store_id)
            cash_doc = {
                "id": cash_movement_id,
                "store_id": current_user.store_id,
                "operation_number": operation_number,
                "session_id": session_id,
                "reference_id": repair["id"],
                "customer_name": repair.get("customer_name", ""),
                "notes": f"Movimiento sincronizado automáticamente. Reparación: {repair.get('description', '')[:50]}",
                "created_at": datetime.now(timezone.utc).isoformat(),
                "created_by": current_user.username
            }
            await db.cash_movements.insert_one(cash_doc)
            created_movements.append({
                "type": "workshop",
                "operation_number": operation_number,
                "repair_id": repair["id"][:8],
                "amount": repair.get("price", 0),
                "payment_method": repair.get("payment_method", "cash")
            })
    
    # Get updated summary
    summary = await get_cash_summary(date, current_user)
    
    return {
        "message": "Auditoría completada",
        "movements_created": len(created_movements),
        "details": created_movements,
        "updated_summary": {
            "total_income": summary["total_income"],
            "total_expense": summary["total_expense"],
            "total_refunds": summary["total_refunds"],
            "balance": summary["balance"],
            "movements_count": summary["movements_count"]
        }
    }

@router.get("/cash/summary/realtime")
async def get_cash_summary_realtime(date: Optional[str] = None, current_user: CurrentUser = Depends(get_current_user)):
    """
    RESUMEN DE CAJA EN TIEMPO REAL - LÓGICA CORREGIDA
    
    Variables maestras:
    A. FONDO_INICIAL: Dinero con el que se abrió la caja
    B. FLUJO_OPERATIVO_HOY: Entradas - Salidas - Devoluciones (Neto Real)
    C. CAJA_ESPERADA: Fondo + Flujo Operativo (solo efectivo para arqueo físico)
    
    Fórmulas:
    - INGRESOS_BRUTOS = SUM(income) donde income > 0
    - TOTAL_SALIDAS = SUM(expense) + SUM(refund)  
    - BALANCE_NETO_DIA = Ingresos Brutos - Total Salidas (SIN fondo inicial)
    - EFECTIVO_ESPERADO = Fondo + (Ingresos Efectivo - Salidas Efectivo)
    - TARJETA_ESPERADA = Ingresos Tarjeta - Salidas Tarjeta
    """
    if not date:
        date = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    
    # Find active session
    active_session = await db.cash_sessions.find_one({**current_user.get_store_filter(), **{"date": date, "status": "open"}})
    
    empty_response = {
        "date": date,
        "session_id": None,
        "session_active": False,
        "opening_balance": 0,
        # KPIs principales (sin fondo)
        "ingresos_brutos": 0,
        "total_salidas": 0,
        "balance_neto_dia": 0,
        # Arqueo por método de pago
        "efectivo_esperado": 0,
        "tarjeta_esperada": 0,
        # Desglose detallado
        "by_payment_method": {
            "cash": {"income": 0, "expense": 0, "refund": 0, "neto": 0},
            "card": {"income": 0, "expense": 0, "refund": 0, "neto": 0}
        },
        "movements_count": 0,
        # Legacy fields for compatibility
        "total_income": 0,
        "total_expense": 0,
        "total_refunds": 0,
        "balance": 0
    }
    
    if not active_session:
        return empty_response
    
    session_id = active_session["id"]
    opening_balance = active_session.get("opening_balance", 0)
    
    # Agregación por tipo de movimiento y método de pago
    pipeline = [
        {"$match": {"session_id": session_id}},
        {"$group": {
            "_id": {
                "movement_type": "$movement_type",
                "payment_method": "$payment_method"
            },
            "total": {"$sum": "$amount"},
            "count": {"$sum": 1}
        }}
    ]
    
    results = await db.cash_movements.aggregate(pipeline).to_list(5000)
    
    # Inicializar acumuladores
    by_method = {
        "cash": {"income": 0, "expense": 0, "refund": 0},
        "card": {"income": 0, "expense": 0, "refund": 0}
    }
    movements_count = 0
    
    # Procesar resultados
    for r in results:
        movement_type = (r["_id"] or {}).get("movement_type")
        payment_method = (r["_id"] or {}).get("payment_method") or "cash"
        if not movement_type:
            continue  # Skip malformed documents without movement_type
        amount = r["total"]
        count = r["count"]
        movements_count += count
        
        # Asegurar que el método existe
        if payment_method not in by_method:
            by_method[payment_method] = {"income": 0, "expense": 0, "refund": 0}
        
        # Acumular por tipo
        if movement_type == "income":
            by_method[payment_method]["income"] += amount
        elif movement_type == "expense":
            by_method[payment_method]["expense"] += amount
        elif movement_type == "refund":
            by_method[payment_method]["refund"] += amount
    
    # ========== CÁLCULOS MAESTROS ==========
    
    # 1. INGRESOS BRUTOS = Todas las entradas positivas
    ingresos_brutos = sum(m["income"] for m in by_method.values())
    
    # 2. TOTAL SALIDAS = Gastos + Devoluciones (todo lo que sale)
    total_gastos = sum(m["expense"] for m in by_method.values())
    total_devoluciones = sum(m["refund"] for m in by_method.values())
    total_salidas = total_gastos + total_devoluciones
    
    # 3. BALANCE NETO DEL DÍA = Ingresos - Salidas (SIN incluir fondo inicial)
    balance_neto_dia = ingresos_brutos - total_salidas
    
    # 4. EFECTIVO ESPERADO EN CAJÓN = Fondo + (Entradas Efectivo - Salidas Efectivo)
    cash_data = by_method.get("cash", {"income": 0, "expense": 0, "refund": 0})
    efectivo_neto = cash_data["income"] - cash_data["expense"] - cash_data["refund"]
    efectivo_esperado = opening_balance + efectivo_neto
    
    # 5. TARJETA ESPERADA = Entradas Tarjeta - Salidas Tarjeta
    card_data = by_method.get("card", {"income": 0, "expense": 0, "refund": 0})
    tarjeta_esperada = card_data["income"] - card_data["expense"] - card_data["refund"]
    
    # Añadir neto a cada método para UI
    for method in by_method:
        m = by_method[method]
        m["neto"] = m["income"] - m["expense"] - m["refund"]
    
    return {
        "date": date,
        "session_id": session_id,
        "session_active": True,
        "session_number": active_session.get("session_number", 1),
        "opening_balance": opening_balance,
        
        # ===== KPIs PRINCIPALES (Panel Superior) =====
        "ingresos_brutos": round(ingresos_brutos, 2),
        "total_salidas": round(total_salidas, 2),
        "balance_neto_dia": round(balance_neto_dia, 2),
        
        # ===== ARQUEO (Panel Secundario) =====
        "efectivo_esperado": round(efectivo_esperado, 2),
        "tarjeta_esperada": round(tarjeta_esperada, 2),
        
        # ===== DESGLOSE DETALLADO =====
        "by_payment_method": by_method,
        "movements_count": movements_count,
        
        # ===== LEGACY (compatibilidad) =====
        "total_income": round(ingresos_brutos, 2),
        "total_expense": round(total_gastos, 2),
        "total_refunds": round(total_devoluciones, 2),
        "balance": round(opening_balance + balance_neto_dia, 2)
    }



@router.post("/cash/close")
async def close_cash_register(closing: CashClosingCreate, current_user: CurrentUser = Depends(get_current_user)):
    """Close the active cash session and create closing record with corrected financial logic"""
    
    # Find active session
    active_session = await db.cash_sessions.find_one({**current_user.get_store_filter(), **{"date": closing.date, "status": "open"}})
    
    if not active_session:
        raise HTTPException(status_code=400, detail="No active cash session found for this date")
    
    # Get realtime summary (corrected logic)
    summary = await get_cash_summary_realtime(closing.date, current_user)
    
    if not summary.get("session_active"):
        raise HTTPException(status_code=400, detail="No active session to close")
    
    # Extract values from corrected summary
    opening_balance = summary.get("opening_balance", 0)
    ingresos_brutos = summary.get("ingresos_brutos", 0)
    total_salidas = summary.get("total_salidas", 0)
    balance_neto_dia = summary.get("balance_neto_dia", 0)
    efectivo_esperado = summary.get("efectivo_esperado", 0)
    tarjeta_esperada = summary.get("tarjeta_esperada", 0)
    
    # Create closing record with corrected fields
    closing_id = str(uuid.uuid4())
    closing_doc = {
        "id": closing_id,
        "store_id": active_session.get("store_id"),
        "date": closing.date,
        "session_id": active_session["id"],
        "opening_balance": opening_balance,
        
        # KPIs principales
        "ingresos_brutos": ingresos_brutos,
        "total_salidas": total_salidas,
        "balance_neto_dia": balance_neto_dia,
        
        # Arqueo esperado vs real
        "expected_cash": efectivo_esperado,
        "expected_card": tarjeta_esperada,
        "physical_cash": closing.physical_cash,
        "card_total": closing.card_total,
        
        # Descuadres
        "discrepancy_cash": closing.discrepancy_cash,
        "discrepancy_card": closing.discrepancy_card,
        "discrepancy_total": closing.discrepancy_total,
        
        # Metadata
        "notes": closing.notes or "",
        "closed_by": current_user.username,
        "closed_at": datetime.now(timezone.utc).isoformat(),
        "movements_count": summary.get("movements_count", 0),
        "by_payment_method": summary.get("by_payment_method", {}),
        "closure_number": active_session.get("session_number", 1),
        
        # Legacy fields for compatibility
        "total_income": ingresos_brutos,
        "total_expense": summary.get("total_expense", 0),
        "total_refunds": summary.get("total_refunds", 0),
        "expected_balance": opening_balance + balance_neto_dia,
        "difference": closing.physical_cash - efectivo_esperado
    }
    await db.cash_closings.insert_one(closing_doc)
    
    # Mark session as closed
    await db.cash_sessions.update_one(
        {"id": active_session["id"]},
        {
            "$set": {
                "status": "closed",
                "closed_at": datetime.now(timezone.utc).isoformat(),
                "closure_id": closing_id
            }
        }
    )
    
    return CashClosingResponse(**closing_doc)

@router.get("/cash/closings")
async def get_cash_closings(current_user: CurrentUser = Depends(get_current_user)):
    closings = await db.cash_closings.find({**current_user.get_store_filter(), }, {"_id": 0}).sort("date", -1).to_list(5000)
    return [CashClosingResponse(**c) for c in closings]

@router.get("/cash/movements/search")
async def search_cash_movements(
    date_from: str = Query(..., description="Fecha inicio YYYY-MM-DD"),
    date_to: str = Query(..., description="Fecha fin YYYY-MM-DD"),
    search: Optional[str] = Query(None, description="Buscar por cliente, ticket ID o concepto"),
    payment_method: Optional[str] = Query(None, description="Filtrar por método de pago"),
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    current_user: CurrentUser = Depends(get_current_user)
):
    """
    Advanced search for cash movements with pagination.
    Searches across all historical data without session restrictions.
    """
    query = {
        "created_at": {
            "$gte": date_from + "T00:00:00",
            "$lte": date_to + "T23:59:59"
        }
    }
    
    # Payment method filter
    if payment_method and payment_method != "all":
        query["payment_method"] = payment_method
    
    # Text search - search in multiple fields
    if search and search.strip():
        search_term = search.strip()
        query["$or"] = [
            {"concept": {"$regex": search_term, "$options": "i"}},
            {"description": {"$regex": search_term, "$options": "i"}},
            {"customer_name": {"$regex": search_term, "$options": "i"}},
            {"operation_number": {"$regex": search_term, "$options": "i"}},
            {"reference_id": {"$regex": search_term, "$options": "i"}},
            {"notes": {"$regex": search_term, "$options": "i"}}
        ]
    
    # Get total count
    total = await db.cash_movements.count_documents(query)
    
    # Get paginated results
    movements = await db.cash_movements.find(
        query, 
        {"_id": 0}
    ).sort("created_at", -1).skip(skip).limit(limit).to_list(limit)
    
    # Enrich with rental/customer data if available
    for mov in movements:
        if mov.get("reference_id") and mov.get("reference_type") == "rental":
            rental = await db.rentals.find_one({**current_user.get_store_filter(), **{"id": mov["reference_id"]}}, {"_id": 0, "customer_name": 1, "customer_dni": 1, "items": 1})
            if rental:
                mov["customer_name"] = rental.get("customer_name", mov.get("customer_name"))
                mov["customer_dni"] = rental.get("customer_dni", "")
                if not mov.get("items"):
                    mov["items"] = rental.get("items", [])
    
    return {
        "results": movements,
        "total": total,
        "page": (skip // limit) + 1,
        "pages": (total + limit - 1) // limit,
        "has_more": skip + limit < total
    }

@router.get("/cash/movements/history")
async def get_cash_movements_history(
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    movement_type: Optional[str] = None,
    search: Optional[str] = None,
    current_user: CurrentUser = Depends(get_current_user)
):
    """Get all cash movements with optional filters for historic view"""
    query = {**current_user.get_store_filter()}
    
    # Date range filter
    if date_from or date_to:
        date_query = {}
        if date_from:
            date_query["$gte"] = date_from + "T00:00:00"
        if date_to:
            date_query["$lte"] = date_to + "T23:59:59"
        if date_query:
            query["created_at"] = date_query
    
    # Movement type filter
    if movement_type and movement_type != "all":
        query["movement_type"] = movement_type
    
    # Search filter
    if search:
        query["$or"] = [
            {"concept": {"$regex": search, "$options": "i"}},
            {"customer_name": {"$regex": search, "$options": "i"}},
            {"notes": {"$regex": search, "$options": "i"}}
        ]
    
    movements = await db.cash_movements.find(query, {"_id": 0}).sort("created_at", -1).to_list(10000)
    return movements

@router.post("/cash/validate-orphans")
async def validate_and_fix_orphan_movements(current_user: CurrentUser = Depends(get_current_user)):
    """
    Validate and fix orphan movements (movements without session_id).
    Links them to the appropriate session or reports them.
    """
    # Find orphan movements from last 24 hours
    yesterday = (datetime.now(timezone.utc) - timedelta(hours=24)).isoformat()
    orphans = await db.cash_movements.find({
        "session_id": {"$exists": False},
        "created_at": {"$gte": yesterday}
    }, {"_id": 0}).to_list(1000)
    
    fixed_count = 0
    errors = []
    
    for movement in orphans:
        try:
            # Get the date of the movement
            movement_date = movement["created_at"][:10]  # YYYY-MM-DD
            
            # Find active session for that date
            session = await db.cash_sessions.find_one({
                "date": movement_date,
                "status": "open"
            })
            
            if session:
                # Link movement to session
                await db.cash_movements.update_one(
                    {"id": movement["id"]},
                    {"$set": {"session_id": session["id"]}}
                )
                fixed_count += 1
            else:
                # No session found - movement is truly orphan
                errors.append({
                    "movement_id": movement["id"],
                    "date": movement_date,
                    "amount": movement["amount"],
                    "concept": movement["concept"],
                    "reason": "No active session found for this date"
                })
        except Exception as e:
            errors.append({
                "movement_id": movement["id"],
                "reason": str(e)
            })
    
    return {
        "total_orphans_found": len(orphans),
        "fixed_count": fixed_count,
        "orphans_remaining": len(errors),
        "errors": errors
    }

@router.delete("/cash/closings/{closing_id}")
async def revert_cash_closing(closing_id: str, current_user: CurrentUser = Depends(get_current_user)):
    """Revert/delete a specific cash closing to allow a new closure"""
    existing = await db.cash_closings.find_one({**current_user.get_store_filter(), **{"id": closing_id}})
    if not existing:
        raise HTTPException(status_code=404, detail="Cash closing not found")
    
    await db.cash_closings.delete_one({**current_user.get_store_filter(), "id": closing_id})
    return {"message": "Cash closing has been reverted", "id": closing_id}

