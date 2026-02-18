from fastapi import APIRouter, HTTPException, Depends, Query
from database import db
from models import (
    MaintenanceCreate, MaintenanceResponse,
    ExternalRepairCreate, ExternalRepairResponse,
    DeliverAndChargeRequest
)
from helpers import get_next_operation_number
from multitenant import get_current_user, CurrentUser
import uuid
from datetime import datetime, timezone
from typing import List, Optional

router = APIRouter(prefix="/api")

@router.post("/maintenance", response_model=MaintenanceResponse)
async def create_maintenance(maintenance: MaintenanceCreate, current_user: CurrentUser = Depends(get_current_user)):
    item = await db.items.find_one({**current_user.get_store_filter(), **{"id": maintenance.item_id}}, {"_id": 0})
    if not item:
        raise HTTPException(status_code=404, detail="Item not found")
    
    maintenance_id = str(uuid.uuid4())
    doc = {
        "id": maintenance_id,
        "item_id": maintenance.item_id,
        "item_barcode": item["barcode"],
        "item_description": f"{item['brand']} {item['model']} - {item['size']}",
        "maintenance_type": maintenance.maintenance_type,
        "description": maintenance.description,
        "cost": maintenance.cost,
        "status": "pending",
        "scheduled_date": maintenance.scheduled_date,
        "completed_date": None,
        "created_at": datetime.now(timezone.utc).isoformat()
    }
    
    await db.maintenance.insert_one(doc)
    await db.items.update_one({**current_user.get_store_filter(), "id": maintenance.item_id}, {"$set": {"status": "maintenance"}})
    
    return MaintenanceResponse(**doc)

@router.get("/maintenance", response_model=List[MaintenanceResponse])
async def get_maintenance(
    status: Optional[str] = None,
    current_user: CurrentUser = Depends(get_current_user)
):
    query = {**current_user.get_store_filter()}
    if status:
        query["status"] = status
    
    records = await db.maintenance.find(query, {"_id": 0}).sort("created_at", -1).to_list(5000)
    return [MaintenanceResponse(**r) for r in records]

@router.get("/maintenance/fleet")
async def get_maintenance_fleet(current_user: CurrentUser = Depends(get_current_user)):
    """
    Get ALL items that need maintenance or are currently in maintenance status.
    This endpoint uses the SAME query as the Dashboard for consistency.
    Multi-tenant: Filters by store_id
    
    Returns items that:
    1. Have status 'maintenance' (currently being serviced)
    2. Need maintenance: days_used >= maintenance_interval (and maintenance_interval > 0)
    3. Have status indicating repair: 'repair', 'broken'
    """
    
    # 1. Items currently in maintenance status - Multi-tenant: Filter by store
    in_maintenance = await db.items.find(
        {**current_user.get_store_filter(), "status": {"$in": ["maintenance", "repair", "broken"]}},
        {"_id": 0}
    ).to_list(5000)
    
    # 2. Items that NEED maintenance (same query as Dashboard) - Multi-tenant: Filter by store
    # Exclude items with maintenance_interval <= 0 to avoid false positives with generic items
    needs_maintenance = await db.items.find(
        {
            **current_user.get_store_filter(),
            "$expr": {
                "$and": [
                    {"$gt": ["$maintenance_interval", 0]},
                    {"$gte": ["$days_used", "$maintenance_interval"]}
                ]
            },
            "status": {"$in": ["available", "rented"]}
        },
        {"_id": 0}
    ).to_list(5000)
    
    # 3. Also include generic items with maintenance_interval = 0 that have actual usage.
    # IMPORTANT: Only show if days_used > 0, so that items reset via "complete-maintenance"
    # (which sets days_used=0) correctly disappear from this list. - Multi-tenant: Filter by store
    generic_needs_maint = await db.items.find(
        {
            **current_user.get_store_filter(),
            "is_generic": True,
            "maintenance_interval": 0,
            "days_used": {"$gt": 0},
            "status": {"$in": ["available", "rented"]}
        },
        {"_id": 0}
    ).to_list(5000)
    
    # Combine all, avoiding duplicates
    all_ids = set()
    result = {
        "in_maintenance": [],
        "needs_maintenance": [],
        "summary": {
            "in_maintenance_count": 0,
            "needs_maintenance_count": 0,
            "total": 0
        }
    }
    
    for item in in_maintenance:
        if item["id"] not in all_ids:
            all_ids.add(item["id"])
            result["in_maintenance"].append(item)
    
    for item in needs_maintenance + generic_needs_maint:
        if item["id"] not in all_ids:
            all_ids.add(item["id"])
            # Calculate remaining days
            interval = item.get("maintenance_interval", 30) or 30
            days_used = item.get("days_used", 0)
            remaining = max(0, interval - (days_used % interval)) if interval > 0 else 0
            item["maintenance_remaining_days"] = remaining
            item["maintenance_progress"] = min(100, (days_used / interval * 100)) if interval > 0 else 100
            result["needs_maintenance"].append(item)
    
    result["summary"]["in_maintenance_count"] = len(result["in_maintenance"])
    result["summary"]["needs_maintenance_count"] = len(result["needs_maintenance"])
    result["summary"]["total"] = len(all_ids)
    
    return result

@router.post("/maintenance/{maintenance_id}/complete")
async def complete_maintenance(maintenance_id: str, current_user: CurrentUser = Depends(get_current_user)):
    maintenance = await db.maintenance.find_one({"id": maintenance_id})
    if not maintenance:
        raise HTTPException(status_code=404, detail="Maintenance not found")
    
    await db.maintenance.update_one(
        {"id": maintenance_id},
        {"$set": {"status": "completed", "completed_date": datetime.now(timezone.utc).isoformat()}}
    )
    await db.items.update_one({**current_user.get_store_filter(), "id": maintenance["item_id"]}, {"$set": {"status": "available"}})
    
    return {"message": "Maintenance completed"}

# ==================== EXTERNAL WORKSHOP (TALLER EXTERNO) ROUTES ====================

EXTERNAL_SERVICES = {
    "wax": {"label": "Encerado", "price": 15},
    "sharpen": {"label": "Afilado", "price": 20},
    "patch": {"label": "Parcheado", "price": 25},
    "bindings": {"label": "Montaje fijaciones", "price": 35},
    "base_repair": {"label": "Reparación base", "price": 30},
    "full_tune": {"label": "Puesta a punto completa", "price": 45},
}

@router.post("/external-repairs", response_model=ExternalRepairResponse)
async def create_external_repair(repair: ExternalRepairCreate, current_user: CurrentUser = Depends(get_current_user)):
    repair_id = str(uuid.uuid4())
    
    doc = {
        "id": repair_id,
        "store_id": current_user.store_id,  # CRITICAL: multi-tenant isolation
        "customer_name": repair.customer_name,
        "customer_phone": repair.customer_phone,
        "customer_id": repair.customer_id,
        "equipment_description": repair.equipment_description,
        "services": repair.services,
        "delivery_date": repair.delivery_date,
        "delivery_time": repair.delivery_time,
        "priority": repair.priority,
        "price": repair.price,
        "notes": repair.notes or "",
        "status": "pending",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "completed_at": None,
        "delivered_at": None,
        "payment_method": None
    }
    
    await db.external_repairs.insert_one(doc)
    return ExternalRepairResponse(**doc)

@router.get("/external-repairs", response_model=List[ExternalRepairResponse])
async def get_external_repairs(
    status: Optional[str] = None,
    current_user: CurrentUser = Depends(get_current_user)
):
    query = {**current_user.get_store_filter()}
    if status and status != "all":
        query["status"] = status
    
    repairs = await db.external_repairs.find(query, {"_id": 0}).sort("delivery_date", 1).to_list(200)
    return [ExternalRepairResponse(**r) for r in repairs]

@router.get("/external-repairs/{repair_id}", response_model=ExternalRepairResponse)
async def get_external_repair(repair_id: str, current_user: CurrentUser = Depends(get_current_user)):
    repair = await db.external_repairs.find_one({"id": repair_id}, {"_id": 0})
    if not repair:
        raise HTTPException(status_code=404, detail="Repair not found")
    return ExternalRepairResponse(**repair)

@router.put("/external-repairs/{repair_id}")
async def update_external_repair(repair_id: str, repair: ExternalRepairCreate, current_user: CurrentUser = Depends(get_current_user)):
    existing = await db.external_repairs.find_one({**current_user.get_store_filter(), "id": repair_id}, {"_id": 0})
    if not existing:
        raise HTTPException(status_code=404, detail="Repair not found")
    
    update_data = {
        "customer_name": repair.customer_name,
        "customer_phone": repair.customer_phone,
        "customer_id": repair.customer_id,
        "equipment_description": repair.equipment_description,
        "services": repair.services,
        "delivery_date": repair.delivery_date,
        "delivery_time": repair.delivery_time,
        "priority": repair.priority,
        "price": repair.price,
        "notes": repair.notes or ""
    }
    
    await db.external_repairs.update_one({**current_user.get_store_filter(), "id": repair_id}, {"$set": update_data})
    updated = await db.external_repairs.find_one({**current_user.get_store_filter(), "id": repair_id}, {"_id": 0})
    return ExternalRepairResponse(**updated)

@router.post("/external-repairs/{repair_id}/complete")
async def complete_external_repair(repair_id: str, current_user: CurrentUser = Depends(get_current_user)):
    repair = await db.external_repairs.find_one({**current_user.get_store_filter(), "id": repair_id}, {"_id": 0})
    if not repair:
        raise HTTPException(status_code=404, detail="Repair not found")
    
    await db.external_repairs.update_one(
        {**current_user.get_store_filter(), "id": repair_id},
        {"$set": {"status": "completed", "completed_at": datetime.now(timezone.utc).isoformat()}}
    )
    
    return {"message": "Repair marked as completed"}

@router.post("/external-repairs/{repair_id}/deliver")
async def deliver_external_repair(
    repair_id: str, 
    delivery: DeliverAndChargeRequest,
    current_user: CurrentUser = Depends(get_current_user)
):
    repair = await db.external_repairs.find_one({**current_user.get_store_filter(), "id": repair_id}, {"_id": 0})
    if not repair:
        raise HTTPException(status_code=404, detail="Repair not found")
    
    now = datetime.now(timezone.utc).isoformat()
    
    # CRITICAL: Validate cash session BEFORE any data changes if there's a charge
    operation_number = None
    if repair["price"] > 0:
        date = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        active_session = await db.cash_sessions.find_one({**current_user.get_store_filter(), **{"date": date, "status": "open"}})
        
        if not active_session:
            raise HTTPException(
                status_code=400,
                detail="No hay sesión de caja activa. Abre la caja primero desde 'Gestión de Caja'."
            )
    
    # Update repair status (only after validation passes)
    await db.external_repairs.update_one(
        {**current_user.get_store_filter(), "id": repair_id},
        {"$set": {
            "status": "delivered",
            "delivered_at": now,
            "payment_method": delivery.payment_method
        }}
    )
    
    # Create cash movement (income from workshop)
    if repair["price"] > 0:
        cash_movement_id = str(uuid.uuid4())
        operation_number = await get_next_operation_number(current_user.store_id)
        # Build description from notes or services
        work_desc = repair.get("notes", "") or ", ".join(repair.get("services", ["Reparación"]))
        cash_doc = {
            "id": cash_movement_id,
            "store_id": current_user.store_id,
            "operation_number": operation_number,
            "session_id": active_session["id"],
            "reference_id": repair_id,
            "customer_name": repair["customer_name"],
            "notes": f"{repair['equipment_description']} - {work_desc[:50]}",
            "created_at": now,
            "created_by": current_user.username
        }
        await db.cash_movements.insert_one(cash_doc)
    
    return {"message": "Repair delivered and charged", "amount": repair["price"], "operation_number": operation_number if repair["price"] > 0 else None}

@router.delete("/external-repairs/{repair_id}")
async def delete_external_repair(repair_id: str, current_user: CurrentUser = Depends(get_current_user)):
    result = await db.external_repairs.delete_one({**current_user.get_store_filter(), "id": repair_id})
    if result.deleted_count == 0:
        raise HTTPException(status_code=404, detail="Repair not found")
    return {"message": "Repair deleted"}

@router.get("/external-services")
async def get_external_services(current_user: CurrentUser = Depends(get_current_user)):
    """Returns available services and their default prices"""
    return EXTERNAL_SERVICES

