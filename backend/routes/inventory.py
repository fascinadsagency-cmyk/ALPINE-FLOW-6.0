from fastapi import APIRouter, HTTPException, Depends, Query, UploadFile, File
from database import db
from models import (
    ItemCreate, ItemResponse, BulkItemCreate, GenerateBarcodeRequest,
    TariffCreate, TariffResponse,
    PackCreate, PackResponse,
    ItemTypeCreate, ItemTypeResponse,
    ItemImportItem, ItemImportRequest
)
from helpers import (
    check_plan_limit, normalize_type_name, format_type_label,
    ensure_type_and_tariff_exist, auto_cleanup_empty_type,
    sync_item_types_from_inventory, get_plan_limits
)
from multitenant import get_current_user, CurrentUser, require_admin
import uuid
import csv
import io
import logging
from datetime import datetime, timezone
from typing import List, Optional

router = APIRouter(prefix="/api")
logger = logging.getLogger(__name__)

@router.post("/items", response_model=ItemResponse)
async def create_item(item: ItemCreate, current_user: CurrentUser = Depends(get_current_user)):
    # PLAN LIMIT VALIDATION
    await check_plan_limit(current_user, 'items')
    
    # For generic items, generate auto ID and skip duplicate checks for barcode/internal_code
    if item.is_generic:
        # Validate required fields for generic items
        if not item.name:
            raise HTTPException(status_code=400, detail="El nombre es obligatorio para artículos genéricos")
        if not item.item_type:
            raise HTTPException(status_code=400, detail="El tipo es obligatorio")
        if item.stock_total < 1:
            raise HTTPException(status_code=400, detail="El stock debe ser al menos 1")
        
        item_id = str(uuid.uuid4())
        auto_code = f"GEN-{item_id[:8].upper()}"
        
        # ⚠️  CRITICAL: Normalize item_type to prevent duplicates
        normalized_item_type = normalize_type_name(item.item_type)
        if not normalized_item_type:
            raise HTTPException(status_code=400, detail="El tipo de artículo no puede estar vacío")
        
        doc = {
            "id": item_id,
            "store_id": current_user.store_id,  # ✅ Multi-tenant: assign to user's store
            "barcode": auto_code,  # Auto-generated for generic
            "internal_code": auto_code,
            "serial_number": "",
            "item_type": normalized_item_type,  # ✅ NORMALIZED
            "brand": item.brand or "",
            "model": item.model or "",
            "size": item.size or "",
            "binding": "",
            "status": "available",
            "purchase_price": item.purchase_price or 0,
            "purchase_date": item.purchase_date or datetime.now(timezone.utc).strftime("%Y-%m-%d"),
            "location": item.location or "",
            "category": "STANDARD",  # All individual items are STANDARD
            "maintenance_interval": 0,
            "days_used": 0,
            "amortization": 0,
            "created_at": datetime.now(timezone.utc).isoformat(),
            # Generic item specific fields
            "is_generic": True,
            "name": item.name,
            "stock_total": item.stock_total,
            "stock_available": item.stock_total,  # Initially all available
            "rental_price": item.rental_price or item.purchase_price or 0
        }
        await db.items.insert_one(doc)
        return ItemResponse(**doc)
    
    # Regular item logic (with traceability)
    if not item.internal_code:
        raise HTTPException(status_code=400, detail="El código interno es obligatorio para artículos con trazabilidad")
    if not item.barcode:
        raise HTTPException(status_code=400, detail="El código de barras es obligatorio para artículos con trazabilidad")
    
    # Check for duplicate internal_code (primary identifier)
    # IMPORTANT: Exclude soft-deleted items (deleted_at != null).
    # If the duplicate is a ghost/soft-deleted item, purge it and allow re-creation.
    existing_internal = await db.items.find_one({
        **current_user.get_store_filter(),
        "internal_code": item.internal_code
    })
    if existing_internal:
        is_soft_deleted = existing_internal.get("deleted_at") is not None
        if is_soft_deleted:
            # Ghost item — remove permanently so the new item can be created cleanly
            await db.items.delete_one({"id": existing_internal["id"]})
        else:
            raise HTTPException(status_code=400, detail=f"Ya existe un artículo con código interno '{item.internal_code}'")
    
    # Check for duplicate barcode
    existing_barcode = await db.items.find_one({
        **current_user.get_store_filter(),
        "barcode": item.barcode
    })
    if existing_barcode:
        is_soft_deleted = existing_barcode.get("deleted_at") is not None
        if is_soft_deleted:
            # Ghost item — remove permanently so the barcode can be reused
            await db.items.delete_one({"id": existing_barcode["id"]})
        else:
            raise HTTPException(status_code=400, detail=f"Ya existe un artículo con código '{item.barcode}'")
    
    item_id = str(uuid.uuid4())
    
    # ⚠️  CRITICAL: Normalize item_type to prevent duplicates
    normalized_item_type = normalize_type_name(item.item_type)
    if not normalized_item_type:
        raise HTTPException(status_code=400, detail="El tipo de artículo no puede estar vacío")
    
    doc = {
        "id": item_id,
        "store_id": current_user.store_id,  # ✅ Multi-tenant: assign to user's store
        "barcode": item.barcode,
        "barcode_2": item.barcode_2 or "",  # Secondary barcode
        "internal_code": item.internal_code,
        "serial_number": item.serial_number or "",
        "item_type": normalized_item_type,  # ✅ NORMALIZED
        "brand": item.brand or "",
        "model": item.model or "",
        "size": item.size or "",
        "binding": item.binding or "",
        "status": "available",
        "purchase_price": item.purchase_price or 0,
        "purchase_date": item.purchase_date or "",
        "location": item.location or "",
        "category": "STANDARD",  # All individual items are STANDARD
        "maintenance_interval": item.maintenance_interval or 30,
        "days_used": 0,
        "amortization": 0,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "is_generic": False,
        "name": "",
        "stock_total": 0,
        "stock_available": 0,
        "rental_price": None
    }
    await db.items.insert_one(doc)
    return ItemResponse(**doc)

@router.get("/items", response_model=List[ItemResponse])
async def get_items(
    status: Optional[str] = None,
    item_type: Optional[str] = None,
    category: Optional[str] = None,
    search: Optional[str] = None,
    limit: int = Query(None, ge=1, le=500, description="Max results (default: unlimited, max: 500)"),
    include_deleted: bool = Query(False),
    current_user: CurrentUser = Depends(get_current_user)
):
    query = {**current_user.get_store_filter()}
    
    # CRITICAL: Always exclude deleted items unless explicitly requested
    if not include_deleted:
        query["status"] = {"$nin": ["deleted"]}
    
    # Apply status filter (only if not "all")
    if status and status != "all":
        # Override the $nin query with specific status
        query["status"] = status
    
    if item_type:
        query["item_type"] = item_type
    if category:
        query["category"] = category
    if search:
        # Sanitize search term
        clean_search = search.strip()
        if clean_search:
            # Search by internal_code, barcode, barcode_2, serial_number, brand, model, size, name, item_type
            search_conditions = [
                {"internal_code": {"$regex": clean_search, "$options": "i"}},
                {"barcode": {"$regex": clean_search, "$options": "i"}},
                {"barcode_2": {"$regex": clean_search, "$options": "i"}},  # Secondary barcode search
                {"serial_number": {"$regex": clean_search, "$options": "i"}},
                {"brand": {"$regex": clean_search, "$options": "i"}},
                {"model": {"$regex": clean_search, "$options": "i"}},
                {"size": {"$regex": clean_search, "$options": "i"}},
                {"name": {"$regex": clean_search, "$options": "i"}},
                {"item_type": {"$regex": clean_search, "$options": "i"}}  # AÑADIDO: Buscar por tipo de artículo
            ]
            # If we have other conditions, we need to combine with $and
            if query:
                existing_query = dict(query)
                query = {"$and": [existing_query, {"$or": search_conditions}]}
            else:
                query["$or"] = search_conditions
    
    # OPTIMIZACIÓN: Aplicar límite para rendimiento (default: sin límite para compatibilidad)
    max_results = limit if limit else None
    items = await db.items.find(query, {"_id": 0}).to_list(max_results)
    return [ItemResponse(**i) for i in items]

@router.get("/items/by-barcodes")
async def get_items_by_barcodes(
    barcodes: str = Query(..., description="Comma-separated list of barcodes"),
    current_user: CurrentUser = Depends(get_current_user)
):
    """
    Get items by their barcodes - used to enrich rental items with internal_code
    """
    barcode_list = [b.strip() for b in barcodes.split(',') if b.strip()]
    if not barcode_list:
        return []
    
    query = {
        **current_user.get_store_filter(),
        "barcode": {"$in": barcode_list}
    }
    
    items = await db.items.find(query, {
        "_id": 0,
        "barcode": 1,
        "internal_code": 1,
        "item_type": 1,
        "brand": 1,
        "model": 1
    }).to_list(None)
    
    return items

@router.get("/items/paginated/list")
async def get_items_paginated(
    page: int = Query(1, ge=1),
    limit: int = Query(500, ge=10, le=1000),
    status: Optional[str] = None,
    item_type: Optional[str] = None,
    category: Optional[str] = None,
    search: Optional[str] = None,
    include_deleted: bool = Query(False),
    current_user: CurrentUser = Depends(get_current_user)
):
    """
    Get items with server-side pagination for handling large inventories (50K+ items)
    Optimized for scroll-infinite pattern with minimal data transfer
    """
    query = {**current_user.get_store_filter()}
    
    # CRITICAL: Always exclude deleted items unless explicitly requested
    if not include_deleted:
        query["status"] = {"$nin": ["deleted"]}
    
    # Apply status filter
    if status and status != "all":
        query["status"] = status
    
    if item_type and item_type != "all":
        query["item_type"] = item_type
        
    if category and category != "all":
        query["category"] = category
    
    # Search filter
    if search and search.strip():
        search_conditions = [
            {"internal_code": {"$regex": search, "$options": "i"}},
            {"barcode": {"$regex": search, "$options": "i"}},
            {"barcode_2": {"$regex": search, "$options": "i"}},
            {"serial_number": {"$regex": search, "$options": "i"}},
            {"brand": {"$regex": search, "$options": "i"}},
            {"model": {"$regex": search, "$options": "i"}},
            {"size": {"$regex": search, "$options": "i"}},
            {"name": {"$regex": search, "$options": "i"}}
        ]
        if query:
            existing_query = dict(query)
            query = {"$and": [existing_query, {"$or": search_conditions}]}
        else:
            query["$or"] = search_conditions
    
    # Calculate total count
    total = await db.items.count_documents(query)
    
    # Get paginated items with minimal fields for list view
    skip = (page - 1) * limit
    items = await db.items.find(
        query,
        {
            "_id": 0,
            "id": 1,
            "internal_code": 1,
            "barcode": 1,
            "barcode_2": 1,
            "serial_number": 1,
            "item_type": 1,
            "brand": 1,
            "model": 1,
            "size": 1,
            "status": 1,
            "category": 1,
            "days_used": 1,
            "maintenance_interval": 1,
            "is_generic": 1,
            "name": 1,
            "stock_total": 1,
            "stock_available": 1
        }
    ).sort("created_at", -1).skip(skip).limit(limit).to_list(limit)
    
    total_pages = (total + limit - 1) // limit
    
    return {
        "items": items,
        "pagination": {
            "page": page,
            "limit": limit,
            "total": total,
            "total_pages": total_pages,
            "has_next": page < total_pages,
            "has_prev": page > 1
        }
    }

@router.get("/items/stats/summary")
async def get_items_stats(
    current_user: CurrentUser = Depends(get_current_user)
):
    """Get inventory statistics without loading all records - optimized for large datasets
    Multi-tenant: Filters by store_id
    """
    store_filter = current_user.get_store_filter()
    total = await db.items.count_documents({**store_filter, "status": {"$nin": ["deleted"]}})
    available = await db.items.count_documents({**store_filter, "status": "available"})
    rented = await db.items.count_documents({**store_filter, "status": "rented"})
    maintenance = await db.items.count_documents({**store_filter, "status": "maintenance"})
    retired = await db.items.count_documents({**store_filter, "status": "retired"})
    
    return {
        "total": total,
        "available": available,
        "rented": rented,
        "maintenance": maintenance,
        "retired": retired
    }

@router.get("/items/generic")
async def get_generic_items(
    item_type: Optional[str] = None,
    current_user: CurrentUser = Depends(get_current_user)
):
    """Get all generic items with available stock"""
    query = {**current_user.get_store_filter(), "is_generic": True, "stock_available": {"$gt": 0}}
    if item_type:
        query["item_type"] = item_type
    
    items = await db.items.find(query, {"_id": 0}).to_list(5000)
    return [ItemResponse(**i) for i in items]


@router.get("/items/quick-add")
async def get_quick_add_items(current_user: CurrentUser = Depends(get_current_user)):
    """Get all items marked for quick add (Añadir Rápido) section"""
    query = {
        **current_user.get_store_filter(),
        "is_quick_add": True,
        "$or": [
            # Generic items with available stock
            {"is_generic": True, "stock_available": {"$gt": 0}},
            # Individual items that are available
            {"is_generic": {"$ne": True}, "status": "available"}
        ]
    }
    
    items = await db.items.find(query, {"_id": 0}).to_list(50)  # Limit to 50 quick add items
    return [ItemResponse(**i) for i in items]


@router.patch("/items/{item_id}/quick-add")
async def toggle_quick_add(
    item_id: str, 
    is_quick_add: bool,
    current_user: CurrentUser = Depends(get_current_user)
):
    """Toggle quick add status for an item"""
    result = await db.items.update_one(
        {**current_user.get_store_filter(), "id": item_id},
        {"$set": {"is_quick_add": is_quick_add}}
    )
    
    if result.matched_count == 0:
        raise HTTPException(status_code=404, detail="Artículo no encontrado")
    
    return {"message": f"Acceso rápido {'activado' if is_quick_add else 'desactivado'}", "is_quick_add": is_quick_add}


@router.post("/items/{item_id}/adjust-stock")
async def adjust_generic_stock(
    item_id: str,
    adjustment: int,  # positive to add, negative to subtract
    current_user: CurrentUser = Depends(get_current_user)
):
    """Adjust stock for a generic item"""
    item = await db.items.find_one({**current_user.get_store_filter(), **{"id": item_id}})
    if not item:
        raise HTTPException(status_code=404, detail="Artículo no encontrado")
    
    if not item.get("is_generic"):
        raise HTTPException(status_code=400, detail="Este artículo no es genérico")
    
    new_available = item.get("stock_available", 0) + adjustment
    new_total = item.get("stock_total", 0)
    
    # If adding stock, also increase total
    if adjustment > 0:
        new_total += adjustment
    
    # Can't go below 0
    if new_available < 0:
        raise HTTPException(status_code=400, detail=f"Stock insuficiente. Disponible: {item.get('stock_available', 0)}")
    
    await db.items.update_one(
        {"id": item_id},
        {"$set": {"stock_available": new_available, "stock_total": new_total}}
    )
    
    return {"stock_available": new_available, "stock_total": new_total}

@router.post("/items/generic/rent")
async def rent_generic_item(
    item_id: str,
    quantity: int = 1,
    current_user: CurrentUser = Depends(get_current_user)
):
    """Rent units from a generic item (decreases available stock)"""
    item = await db.items.find_one({**current_user.get_store_filter(), **{"id": item_id}})
    if not item:
        raise HTTPException(status_code=404, detail="Artículo no encontrado")
    
    if not item.get("is_generic"):
        raise HTTPException(status_code=400, detail="Este artículo no es genérico")
    
    available = item.get("stock_available", 0)
    if available < quantity:
        raise HTTPException(status_code=400, detail=f"Stock insuficiente. Disponible: {available}, Solicitado: {quantity}")
    
    new_available = available - quantity
    await db.items.update_one(
        {"id": item_id},
        {"$set": {"stock_available": new_available}}
    )
    
    return {"rented": quantity, "stock_available": new_available}

@router.post("/items/generic/return")
async def return_generic_item(
    item_id: str,
    quantity: int = 1,
    current_user: CurrentUser = Depends(get_current_user)
):
    """Return units to a generic item (increases available stock)"""
    item = await db.items.find_one({**current_user.get_store_filter(), **{"id": item_id}})
    if not item:
        raise HTTPException(status_code=404, detail="Artículo no encontrado")
    
    if not item.get("is_generic"):
        raise HTTPException(status_code=400, detail="Este artículo no es genérico")
    
    available = item.get("stock_available", 0)
    total = item.get("stock_total", 0)
    new_available = min(available + quantity, total)  # Can't exceed total
    
    await db.items.update_one(
        {"id": item_id},
        {"$set": {"stock_available": new_available}}
    )
    
    return {"returned": quantity, "stock_available": new_available}

@router.get("/items/with-profitability")
async def get_items_with_profitability(
    status: Optional[str] = None,
    item_type: Optional[str] = None,
    category: Optional[str] = None,
    search: Optional[str] = None,
    sort_by: Optional[str] = None,  # "profit", "revenue", "amortization"
    start_date: Optional[str] = None,  # Filter rentals by date range
    end_date: Optional[str] = None,
    current_user: CurrentUser = Depends(get_current_user)
):
    """Get all items with profitability metrics calculated from closed rentals"""
    query = {**current_user.get_store_filter()}
    
    # CRITICAL: Always exclude deleted items
    query["status"] = {"$nin": ["deleted"]}
    
    if status and status != "all":
        query["status"] = status
    if item_type:
        query["item_type"] = item_type
    if category:
        query["category"] = category
    if search:
        search_conditions = [
            {"internal_code": {"$regex": search, "$options": "i"}},
            {"barcode": {"$regex": search, "$options": "i"}},
            {"brand": {"$regex": search, "$options": "i"}},
            {"model": {"$regex": search, "$options": "i"}},
            {"size": {"$regex": search, "$options": "i"}},
            {"name": {"$regex": search, "$options": "i"}}
        ]
        if query:
            existing_query = dict(query)
            query = {"$and": [existing_query, {"$or": search_conditions}]}
        else:
            query["$or"] = search_conditions
    
    items = await db.items.find(query, {"_id": 0}).to_list(10000)
    
    # Build rental query with date filter if provided
    rental_query = {
        **current_user.get_store_filter(),  # CRITICAL: Multi-tenant filter
        "status": "returned"
    }
    if start_date or end_date:
        date_conditions = {}
        if start_date:
            date_conditions["$gte"] = start_date
        if end_date:
            date_conditions["$lte"] = end_date
        if date_conditions:
            # Use end_date field for filtering returned rentals
            rental_query["end_date"] = date_conditions
    
    # Get all closed rentals to calculate revenue per item (FILTERED by date and store)
    closed_rentals = await db.rentals.find(
        rental_query,
        {"items": 1, "total_amount": 1, "days": 1, "end_date": 1, "_id": 0}
    ).to_list(10000)
    
    # Calculate revenue per item (by barcode or id)
    item_revenue = {}
    for rental in closed_rentals:
        rental_items = rental.get("items", [])
        if not rental_items:
            continue
        # Distribute revenue equally among items in the rental
        revenue_per_item = rental.get("total_amount", 0) / len(rental_items)
        for item in rental_items:
            item_id = item.get("id") or item.get("item_id")
            barcode = item.get("barcode")
            # Use barcode as key for matching
            if barcode:
                if barcode not in item_revenue:
                    item_revenue[barcode] = 0
                item_revenue[barcode] += revenue_per_item
            if item_id:
                if item_id not in item_revenue:
                    item_revenue[item_id] = 0
                item_revenue[item_id] += revenue_per_item
    
    # Add profitability data to each item
    items_with_profit = []
    total_revenue_all = 0
    total_profit_all = 0
    total_cost_all = 0
    amortized_count = 0
    
    for item in items:
        # Get revenue from either barcode or id match
        revenue = item_revenue.get(item.get("barcode"), 0)
        if item.get("id") in item_revenue:
            revenue = max(revenue, item_revenue.get(item.get("id"), 0))
        
        # Use acquisition_cost if set, otherwise fall back to purchase_price
        acquisition_cost = item.get("acquisition_cost") or item.get("purchase_price", 0)
        
        # Calculate metrics
        net_profit = revenue - acquisition_cost if acquisition_cost > 0 else revenue
        amortization_percent = (revenue / acquisition_cost * 100) if acquisition_cost > 0 else (100 if revenue > 0 else 0)
        
        item["total_revenue"] = round(revenue, 2)
        item["acquisition_cost"] = acquisition_cost
        item["net_profit"] = round(net_profit, 2)
        item["amortization_percent"] = round(amortization_percent, 1)
        
        items_with_profit.append(item)
        
        # Aggregate stats
        total_revenue_all += revenue
        total_cost_all += acquisition_cost
        total_profit_all += net_profit
        if amortization_percent >= 100:
            amortized_count += 1
    
    # Sort if requested
    if sort_by == "profit":
        items_with_profit.sort(key=lambda x: x.get("net_profit", 0), reverse=True)
    elif sort_by == "revenue":
        items_with_profit.sort(key=lambda x: x.get("total_revenue", 0), reverse=True)
    elif sort_by == "amortization":
        items_with_profit.sort(key=lambda x: x.get("amortization_percent", 0), reverse=True)
    elif sort_by == "profit_asc":
        items_with_profit.sort(key=lambda x: x.get("net_profit", 0))
    
    return {
        "items": items_with_profit,
        "summary": {
            "total_items": len(items_with_profit),
            "total_revenue": round(total_revenue_all, 2),
            "total_cost": round(total_cost_all, 2),
            "total_profit": round(total_profit_all, 2),
            "amortized_count": amortized_count,
            "amortized_percent": round(amortized_count / len(items_with_profit) * 100, 1) if items_with_profit else 0
        }
    }

@router.get("/items/{item_id}/profitability")
async def get_item_profitability(item_id: str, current_user: CurrentUser = Depends(get_current_user)):
    """
    Get detailed profitability data for a specific item.
    
    Calculates:
    - Total revenue from all rentals
    - Net profit (revenue - purchase price)
    - Amortization percentage
    - Rental history summary
    """
    # Get the item
    item = await db.items.find_one({**current_user.get_store_filter(), **{"id": item_id}}, {"_id": 0})
    if not item:
        raise HTTPException(status_code=404, detail="Artículo no encontrado")
    
    # Get purchase price (cost of investment)
    purchase_price = item.get("acquisition_cost") or item.get("purchase_price", 0)
    
    # Find ALL rentals that include this item (by barcode or internal_code)
    item_barcode = item.get("barcode")
    item_internal_code = item.get("internal_code")
    
    # Build query to find rentals with this item
    rental_query = {"$or": []}
    if item_barcode:
        rental_query["$or"].append({"items.barcode": item_barcode})
    if item_internal_code:
        rental_query["$or"].append({"items.internal_code": item_internal_code})
    
    # If no identifiers, try item_id directly
    if not rental_query["$or"]:
        rental_query = {"items.item_id": item_id}
    
    # Get all rentals containing this item
    rentals = await db.rentals.find(rental_query).to_list(1000)
    
    # Calculate total revenue from this specific item
    total_revenue = 0
    rental_count = 0
    rental_history = []
    
    for rental in rentals:
        for rental_item in rental.get("items", []):
            # Check if this is our item
            item_match = (
                (item_barcode and rental_item.get("barcode") == item_barcode) or
                (item_internal_code and rental_item.get("internal_code") == item_internal_code) or
                (rental_item.get("item_id") == item_id)
            )
            if item_match:
                item_revenue = rental_item.get("subtotal", 0)
                total_revenue += item_revenue
                rental_count += 1
                rental_history.append({
                    "rental_id": rental.get("id"),
                    "date": rental.get("start_date"),
                    "customer": rental.get("customer_name"),
                    "days": rental.get("days", 1),
                    "revenue": item_revenue,
                    "status": rental.get("status")
                })
    
    # Calculate metrics
    net_profit = total_revenue - purchase_price
    amortization_percent = (total_revenue / purchase_price * 100) if purchase_price > 0 else (100 if total_revenue > 0 else 0)
    is_amortized = amortization_percent >= 100
    
    return {
        "item_id": item_id,
        "item_name": f"{item.get('brand', '')} {item.get('model', '')}".strip() or item.get('name', 'Artículo'),
        "internal_code": item_internal_code,
        "purchase_price": round(purchase_price, 2),
        "total_revenue": round(total_revenue, 2),
        "net_profit": round(net_profit, 2),
        "amortization_percent": round(min(amortization_percent, 999), 1),  # Cap at 999%
        "rental_count": rental_count,
        "is_amortized": is_amortized,
        "rental_history": rental_history[-10:],  # Last 10 rentals
        "has_purchase_price": purchase_price > 0
    }

@router.get("/items/barcode/{barcode}", response_model=ItemResponse)
async def get_item_by_barcode(barcode: str, current_user: CurrentUser = Depends(get_current_user)):
    """
    Búsqueda multi-campo optimizada para mostrador/escáner.
    Busca en: internal_code, barcode, barcode_2, serial_number
    Con sanitización automática de entrada.
    """
    import re
    
    # SANITIZACIÓN: Limpiar entrada
    clean_code = barcode.strip()
    if not clean_code:
        raise HTTPException(status_code=404, detail="Item not found")
    
    # Variantes para búsqueda flexible (con y sin ceros a la izquierda)
    search_variants = [clean_code]
    
    # Sin ceros a la izquierda
    code_no_leading_zeros = clean_code.lstrip('0')
    if code_no_leading_zeros and code_no_leading_zeros != clean_code:
        search_variants.append(code_no_leading_zeros)
    
    # Con ceros a la izquierda (hasta 10 dígitos)
    if clean_code.isdigit():
        for padding in [4, 6, 8, 10, 12, 13]:  # Common barcode lengths
            padded = clean_code.zfill(padding)
            if padded not in search_variants:
                search_variants.append(padded)
    
    store_filter = current_user.get_store_filter()
    
    # Búsqueda en todos los campos de identificación
    for variant in search_variants:
        # Try exact match first (fastest)
        item = await db.items.find_one(
            {**store_filter, "internal_code": variant}, 
            {"_id": 0}
        )
        if item:
            return ItemResponse(**item)
        
        item = await db.items.find_one(
            {**store_filter, "barcode": variant}, 
            {"_id": 0}
        )
        if item:
            return ItemResponse(**item)
        
        item = await db.items.find_one(
            {**store_filter, "barcode_2": variant}, 
            {"_id": 0}
        )
        if item:
            return ItemResponse(**item)
        
        item = await db.items.find_one(
            {**store_filter, "serial_number": variant}, 
            {"_id": 0}
        )
        if item:
            return ItemResponse(**item)
    
    # Case-insensitive fallback search
    regex_pattern = {"$regex": f"^{re.escape(clean_code)}$", "$options": "i"}
    item = await db.items.find_one(
        {**store_filter, "$or": [
            {"internal_code": regex_pattern},
            {"barcode": regex_pattern},
            {"barcode_2": regex_pattern},
            {"serial_number": regex_pattern}
        ]},
        {"_id": 0}
    )
    if item:
        return ItemResponse(**item)
    
    raise HTTPException(status_code=404, detail="Item not found")


@router.get("/items/check-barcode/{barcode}")
async def check_barcode_exists(barcode: str, current_user: CurrentUser = Depends(get_current_user)):
    """
    Check if a barcode/internal_code already exists. Returns the item if found, or null if not.
    Used for scanner quick-entry mode to avoid duplicates and open existing items.
    """
    barcode = barcode.strip()
    if not barcode:
        return {"exists": False, "item": None}
    
    # Search in all barcode fields
    item = await db.items.find_one({**current_user.get_store_filter(), **{"internal_code": barcode}}, {"_id": 0})
    if not item:
        item = await db.items.find_one({**current_user.get_store_filter(), **{"barcode": barcode}}, {"_id": 0})
    if not item:
        item = await db.items.find_one({**current_user.get_store_filter(), **{"barcode_2": barcode}}, {"_id": 0})
    
    if item:
        return {"exists": True, "item": ItemResponse(**item)}
    return {"exists": False, "item": None}


@router.put("/items/{item_id}", response_model=ItemResponse)
async def update_item(item_id: str, item: ItemCreate, current_user: CurrentUser = Depends(get_current_user)):
    existing = await db.items.find_one({**current_user.get_store_filter(), **{"id": item_id}})
    if not existing:
        raise HTTPException(status_code=404, detail="Item not found")
    
    # Check if internal_code changed and new code exists
    if item.internal_code != existing.get("internal_code", ""):
        code_exists = await db.items.find_one({**current_user.get_store_filter(), **{"internal_code": item.internal_code, "id": {"$ne": item_id}}})
        if code_exists:
            raise HTTPException(status_code=400, detail=f"Internal code '{item.internal_code}' already exists")
    
    # Check if barcode changed and new barcode exists
    if item.barcode != existing["barcode"]:
        barcode_exists = await db.items.find_one({**current_user.get_store_filter(), **{"barcode": item.barcode, "id": {"$ne": item_id}}})
        if barcode_exists:
            raise HTTPException(status_code=400, detail="Barcode already exists")
    
    # ⚠️  CRITICAL: Normalize item_type to prevent duplicates
    normalized_item_type = normalize_type_name(item.item_type)
    if not normalized_item_type:
        raise HTTPException(status_code=400, detail="El tipo de artículo no puede estar vacío")
    
    update_doc = {
        "barcode": item.barcode,
        "barcode_2": item.barcode_2 or "",  # Secondary barcode
        "internal_code": item.internal_code,
        "serial_number": item.serial_number or "",
        "item_type": normalized_item_type,  # ✅ NORMALIZED
        "brand": item.brand,
        "model": item.model,
        "size": item.size,
        "binding": item.binding or "",
        "purchase_price": item.purchase_price,
        "rental_price": item.rental_price,  # Rental price per day
        "purchase_date": item.purchase_date,
        "location": item.location or "",
        "category": "STANDARD",  # All individual items are STANDARD
        "maintenance_interval": item.maintenance_interval or 30
    }
    # Only update status if explicitly provided (manual override)
    if item.status and item.status in ["available", "rented", "maintenance", "retired"]:
        update_doc["status"] = item.status
    # Update quick add flag if provided
    if item.is_quick_add is not None:
        update_doc["is_quick_add"] = item.is_quick_add
    await db.items.update_one({**current_user.get_store_filter(), "id": item_id}, {"$set": update_doc})
    
    updated = await db.items.find_one({**current_user.get_store_filter(), **{"id": item_id}}, {"_id": 0})
    return ItemResponse(**updated)

@router.delete("/items/{item_id}")
async def delete_item(item_id: str, force: bool = Query(False), current_user: CurrentUser = Depends(get_current_user)):
    """Delete an item permanently or mark as deleted if has history"""
    item = await db.items.find_one({**current_user.get_store_filter(), **{"id": item_id}})
    if not item:
        raise HTTPException(status_code=404, detail="Item not found")
    
    # Check if item is currently rented
    if item.get("status") == "rented":
        raise HTTPException(status_code=400, detail="No se puede eliminar un artículo alquilado")
    
    item_type = item.get("item_type", "")
    
    # Check if item has rental history
    rental_history = await db.rentals.count_documents({
        "items.item_id": item_id
    })
    
    # Also check by barcode for legacy rentals
    if rental_history == 0 and item.get("barcode"):
        rental_history = await db.rentals.count_documents({
            "items.barcode": item.get("barcode")
        })
    
    if rental_history > 0 and not force:
        # Item has history - mark as deleted (soft delete) instead of physical delete
        await db.items.update_one(
            {"id": item_id}, 
            {"$set": {
                "status": "deleted",
                "deleted_at": datetime.now(timezone.utc).isoformat()
            }}
        )
        # AUTO-CLEANUP: Check if type should be removed
        await auto_cleanup_empty_type(current_user.store_id, item_type)
        return {"message": "Artículo dado de baja (tiene historial)", "action": "soft_delete", "deleted": True}
    
    # No history or force=True - physical delete
    result = await db.items.delete_one({**current_user.get_store_filter(), "id": item_id})
    
    if result.deleted_count == 0:
        raise HTTPException(status_code=500, detail="Error al eliminar el artículo")
    
    # AUTO-CLEANUP: Check if type should be removed after deletion
    await auto_cleanup_empty_type(current_user.store_id, item_type)
    
    return {"message": "Artículo eliminado permanentemente", "action": "hard_delete", "deleted": True}



# ==================== ITEM TYPES ROUTES ====================

@router.get("/item-types", response_model=List[ItemTypeResponse])
async def get_item_types(current_user: CurrentUser = Depends(get_current_user)):
    """
    Get all item types combining two sources:
    1. Explicitly created types in the item_types table (even if no items use them yet)
    2. Types discovered from existing inventory items (items.distinct)
    Both sources are merged, deduplicated and sorted.
    """
    store_filter = current_user.get_store_filter()

    # --- Source 1: Explicitly created types in item_types table ---
    type_docs = await db.item_types.find(store_filter, {"_id": 0}).to_list(5000)
    # Exclude soft-deleted records
    type_docs = [t for t in type_docs if not t.get("deleted_at")]

    # Build lookup maps from the table
    type_labels = {t["value"]: t["label"] for t in type_docs if "value" in t and "label" in t}
    type_created_at = {t["value"]: t.get("created_at", "") for t in type_docs if "value" in t}
    explicit_values = {t["value"] for t in type_docs if "value" in t}

    # --- Source 2: Types in use by actual inventory items ---
    distinct_types = await db.items.distinct("item_type", store_filter)
    distinct_types = [t for t in distinct_types if t and t.strip()]

    # --- Merge both sources ---
    all_values = list(explicit_values | set(distinct_types))
    all_values.sort()

    # Deduplicate by normalized value (handles "bota snowboard" vs "bota_snowboard")
    normalized_map = {}  # normalized -> original (prefer explicit table value)
    # Process explicit values first so they take priority
    for v in all_values:
        norm = normalize_type_name(v)
        if norm not in normalized_map:
            normalized_map[norm] = v

    deduplicated = sorted(normalized_map.values())

    logger.info(f"[ITEM TYPES] Explicit: {len(explicit_values)}, Inventory distinct: {len(distinct_types)}, Merged: {len(deduplicated)}")

    result = []
    for type_value in deduplicated:
        result.append(ItemTypeResponse(
            id=type_value,
            value=type_value,
            label=type_labels.get(type_value, type_value.replace('_', ' ').title()),
            is_default=False,
            created_at=type_created_at.get(type_value, datetime.now(timezone.utc).isoformat())
        ))

    return result

@router.post("/item-types/sync")
async def sync_item_types(current_user: CurrentUser = Depends(get_current_user)):
    """
    🔄 SELF-HEALING: Sincroniza la tabla item_types con el inventario real.
    
    Escanea todos los tipos que existen en artículos pero no tienen ficha en item_types,
    y los crea automáticamente con sus tarifas (precio 0 por defecto).
    
    Ejecutar después de importaciones o cuando los filtros no muestren todos los tipos.
    """
    try:
        sync_result = await sync_item_types_from_inventory(current_user.store_id)
        
        if sync_result["created_count"] > 0:
            return {
                "message": f"✅ Sincronización completada: {sync_result['created_count']} tipos creados",
                "stats": sync_result
            }
        else:
            return {
                "message": "✅ Sincronización completada: Todo estaba al día",
                "stats": sync_result
            }
    except Exception as e:
        logger.error(f"Error syncing item types: {e}")
        raise HTTPException(status_code=500, detail=f"Error al sincronizar tipos: {str(e)}")

@router.post("/item-types", response_model=ItemTypeResponse)
async def create_item_type(item_type: ItemTypeCreate, current_user: CurrentUser = Depends(get_current_user)):
    """Create a new custom item type"""
    normalized_value = item_type.value.strip()
    store_filter = current_user.get_store_filter()

    # CRITICAL: The GET /item-types endpoint derives its list from items.distinct("item_type"),
    # NOT from the item_types table. We must validate against the SAME source of truth.
    #
    # A type is considered "existing" only if actual inventory items are using it.
    # An orphan record in item_types (no items linked) must NOT block re-creation.
    items_using_type = await db.items.count_documents({
        **store_filter,
        "item_type": normalized_value
    })

    if items_using_type > 0:
        raise HTTPException(status_code=400, detail="Este tipo ya existe y tiene artículos en el inventario")

    # Purge any orphan item_types records with this value before inserting cleanly
    await db.item_types.delete_many({**store_filter, "value": normalized_value})

    type_id = str(uuid.uuid4())
    doc = {
        "id": type_id,
        "store_id": current_user.store_id,
        "value": normalized_value,
        "label": item_type.label,
        "is_default": False,
        "created_at": datetime.now(timezone.utc).isoformat()
    }

    await db.item_types.insert_one(doc)
    return ItemTypeResponse(**doc)

@router.delete("/item-types/{type_id}")
async def delete_item_type(
    type_id: str, 
    force: bool = Query(False, description="Forzar eliminación incluyendo artículos archivados/retirados"),
    reassign_to: str = Query(None, description="Reasignar artículos activos a este tipo antes de eliminar"),
    current_user: CurrentUser = Depends(get_current_user)
):
    """Delete a custom item type with smart handling of linked items"""
    # NOTE: The frontend sends the type's `value` (e.g. "test_ski") as the type_id,
    # because GET /item-types returns `id = value` for compatibility.
    # We must look up by BOTH `id` (UUID) and `value` to handle both cases.
    store_filter = current_user.get_store_filter()
    
    item_type = await db.item_types.find_one({
        **store_filter,
        "$or": [{"id": type_id}, {"value": type_id}]
    })
    
    if not item_type:
        # Type only exists in items collection (no item_types record), still allow the flow
        # by treating type_id as the value directly
        type_value = type_id
        real_type_id = None
    else:
        type_value = item_type["value"]
        real_type_id = item_type["id"]
    
    # Count items by status (within same store)
    total_items = await db.items.count_documents({**store_filter, "item_type": type_value})
    active_items = await db.items.count_documents({
        **store_filter,
        "item_type": type_value,
        "status": {"$in": ["available", "rented", "maintenance"]}
    })
    ghost_items = await db.items.count_documents({
        **store_filter,
        "item_type": type_value,
        "status": {"$in": ["retired", "deleted", "archived"]},
    })
    soft_deleted = await db.items.count_documents({
        **store_filter,
        "item_type": type_value,
        "deleted_at": {"$exists": True, "$ne": None}
    })
    
    # Helper to delete the item_type record (by real_type_id if known, else by value)
    async def _delete_type_record():
        if real_type_id:
            await db.item_types.delete_one({**store_filter, "id": real_type_id})
        else:
            await db.item_types.delete_many({**store_filter, "value": type_value})
    
    # Case 1: No items at all - delete directly
    if total_items == 0:
        await _delete_type_record()
        # Also delete associated tariff (within same store)
        await db.tariffs.delete_one({**store_filter, "item_type": type_value})
        return {"message": "Tipo eliminado correctamente", "deleted_tariff": True}
    
    # Case 2: Only ghost/retired items and force=True - clean them up
    if force and active_items == 0 and ghost_items > 0:
        # Delete ghost items permanently (within same store)
        await db.items.delete_many({
            **store_filter,
            "item_type": type_value,
            "status": {"$in": ["retired", "deleted", "archived"]}
        })
        # Delete soft-deleted items (within same store)
        await db.items.delete_many({
            **store_filter,
            "item_type": type_value,
            "deleted_at": {"$exists": True, "$ne": None}
        })
        # Now delete the type
        await _delete_type_record()
        await db.tariffs.delete_one({**store_filter, "item_type": type_value})
        return {
            "message": f"Tipo eliminado. Se eliminaron {ghost_items + soft_deleted} artículos fantasma.",
            "deleted_ghost_items": ghost_items + soft_deleted
        }
    
    # Case 3: Active items exist but reassign_to is provided
    if active_items > 0 and reassign_to:
        # Verify target type exists (within same store)
        target_type = await db.item_types.find_one({**store_filter, "value": reassign_to})
        if not target_type:
            raise HTTPException(status_code=400, detail=f"El tipo de destino '{reassign_to}' no existe")
        
        # Reassign active items (within same store)
        await db.items.update_many(
            {**store_filter, "item_type": type_value, "status": {"$in": ["available", "rented", "maintenance"]}},
            {"$set": {"item_type": reassign_to}}
        )
        
        # Delete ghost items if force=True (within same store)
        if force:
            await db.items.delete_many({
                **store_filter,
                "item_type": type_value,
                "status": {"$in": ["retired", "deleted", "archived"]}
            })
        
        # Delete the type
        await _delete_type_record()
        await db.tariffs.delete_one({**store_filter, "item_type": type_value})
        return {
            "message": f"Tipo eliminado. {active_items} artículos reasignados a '{reassign_to}'.",
            "reassigned": active_items
        }
    
    # Case 4: Active items exist and no reassignment - block with detailed info
    if active_items > 0:
        raise HTTPException(
            status_code=400,
            detail={
                "error": f"No se puede eliminar: hay {active_items} artículos activos usando este tipo.",
                "total_items": total_items,
                "active_items": active_items,
                "ghost_items": ghost_items,
                "soft_deleted": soft_deleted,
                "suggestion": "Usa ?force=true para eliminar artículos fantasma, o ?reassign_to=OTRO_TIPO para reasignar los activos."
            }
        )
    
    # Case 5: Only ghost items but force=False - require confirmation
    raise HTTPException(
        status_code=400,
        detail={
            "error": f"Hay {ghost_items + soft_deleted} artículos archivados/eliminados usando este tipo.",
            "ghost_items": ghost_items,
            "soft_deleted": soft_deleted,
            "suggestion": "Usa ?force=true para eliminarlos automáticamente."
        }
    )

@router.post("/item-types/{type_id}/cleanup")
async def cleanup_item_type(type_id: str, current_user: CurrentUser = Depends(get_current_user)):
    """Clean up ghost items for a type (retired, deleted, archived, soft-deleted)
    Multi-tenant: Filters by store_id
    """
    store_filter = current_user.get_store_filter()
    item_type = await db.item_types.find_one({**store_filter, "id": type_id})
    if not item_type:
        raise HTTPException(status_code=404, detail="Tipo de artículo no encontrado")
    
    type_value = item_type["value"]
    
    # Delete ghost items - Multi-tenant: Filter by store
    result1 = await db.items.delete_many({
        **store_filter,
        "item_type": type_value,
        "status": {"$in": ["retired", "deleted", "archived"]}
    })
    
    # Delete soft-deleted items - Multi-tenant: Filter by store
    result2 = await db.items.delete_many({
        **store_filter,
        "item_type": type_value,
        "deleted_at": {"$exists": True, "$ne": None}
    })
    
    total_deleted = result1.deleted_count + result2.deleted_count
    
    return {
        "message": f"Limpieza completada. {total_deleted} artículos fantasma eliminados.",
        "deleted_retired": result1.deleted_count,
        "deleted_soft": result2.deleted_count
    }

@router.post("/items/cleanup-orphans")
async def cleanup_orphan_items(current_user: CurrentUser = Depends(get_current_user)):
    """Find and clean up items with types that no longer exist
    Multi-tenant: Filters by store_id
    """
    store_filter = current_user.get_store_filter()
    # Get all valid type values for this store
    valid_types = await db.item_types.distinct("value", store_filter)
    
    # Find items with invalid types - Multi-tenant: Filter by store
    orphan_items = await db.items.find(
        {**store_filter, "item_type": {"$nin": valid_types}},
        {"_id": 0, "id": 1, "item_type": 1, "barcode": 1, "status": 1}
    ).to_list(1000)
    
    if not orphan_items:
        return {"message": "No se encontraron artículos huérfanos.", "orphans": []}
    
    # Get unique orphan types
    orphan_types = list(set(i["item_type"] for i in orphan_items if i.get("item_type")))
    
    return {
        "message": f"Encontrados {len(orphan_items)} artículos huérfanos con {len(orphan_types)} tipos inválidos.",
        "orphan_types": orphan_types,
        "orphan_count": len(orphan_items),
        "sample_items": orphan_items[:10]
    }

@router.post("/item-types/migrate-legacy")
async def migrate_legacy_types(current_user: CurrentUser = Depends(get_current_user)):
    """Migrate items with legacy hardcoded types to 'sin_categoria' or create new custom types
    Multi-tenant: Filters by store_id
    """
    store_filter = current_user.get_store_filter()
    legacy_types = ["ski", "snowboard", "boots", "helmet", "poles", "goggles"]
    legacy_labels = {
        "ski": "Esquís", "snowboard": "Snowboard", "boots": "Botas",
        "helmet": "Casco", "poles": "Bastones", "goggles": "Máscara"
    }
    
    migrated = []
    
    for legacy_type in legacy_types:
        # Count items with this legacy type - Multi-tenant: Filter by store
        count = await db.items.count_documents({**store_filter, "item_type": legacy_type})
        if count > 0:
            # Check if custom type already exists for this store
            existing = await db.item_types.find_one({**store_filter, "value": legacy_type})
            if not existing:
                # Create custom type to preserve the data - Multi-tenant: Add store_id
                type_id = str(uuid.uuid4())
                doc = {
                    "id": type_id,
                    "store_id": current_user.store_id,
                    "value": legacy_type,
                    "label": legacy_labels.get(legacy_type, legacy_type.capitalize()),
                    "is_default": False,
                    "created_at": datetime.now(timezone.utc).isoformat()
                }
                await db.item_types.insert_one(doc)
                migrated.append({"type": legacy_type, "items_count": count, "action": "created_custom_type"})
            else:
                migrated.append({"type": legacy_type, "items_count": count, "action": "already_exists"})
    
    return {"migrated": migrated, "message": "Migración completada"}

@router.post("/item-types/reassign")
async def reassign_item_types(
    old_type: str,
    new_type: str,
    current_user: CurrentUser = Depends(get_current_user)
):
    """Reassign all items from one type to another
    Multi-tenant: Filters by store_id
    """
    store_filter = current_user.get_store_filter()
    # Verify new type exists for this store
    new_type_doc = await db.item_types.find_one({**store_filter, "value": new_type})
    if not new_type_doc:
        raise HTTPException(status_code=404, detail="El tipo de destino no existe")
    
    # Update all items for this store
    result = await db.items.update_many(
        {**store_filter, "item_type": old_type},
        {"$set": {"item_type": new_type}}
    )
    
    return {"updated_count": result.modified_count, "message": f"{result.modified_count} artículos reasignados"}

@router.put("/items/{item_id}/status")
async def update_item_status(item_id: str, status: str = Query(...), current_user: CurrentUser = Depends(get_current_user)):
    result = await db.items.update_one({**current_user.get_store_filter(), "id": item_id}, {"$set": {"status": status}})
    if result.modified_count == 0:
        raise HTTPException(status_code=404, detail="Item not found")
    return {"message": "Status updated"}

@router.post("/items/{item_id}/complete-maintenance")
async def complete_item_maintenance(item_id: str, current_user: CurrentUser = Depends(get_current_user)):
    """
    Complete maintenance for an item - RESETS ALL USAGE COUNTERS
    
    This endpoint:
    1. Resets days_used to 0
    2. Sets status to 'available'
    3. Records the maintenance completion
    
    Returns the updated item data.
    """
    # Find the item
    item = await db.items.find_one({**current_user.get_store_filter(), **{"id": item_id}})
    if not item:
        raise HTTPException(status_code=404, detail="Artículo no encontrado")
    
    # Get current values for logging
    old_days_used = item.get("days_used", 0)
    old_status = item.get("status", "unknown")
    
    # Update the item: RESET ALL COUNTERS
    update_doc = {
        "days_used": 0,  # CRITICAL: Reset usage counter to 0
        "status": "available",  # Set status to available
        "last_maintenance_date": datetime.now(timezone.utc).isoformat(),
        "last_maintenance_by": current_user.username
    }
    
    result = await db.items.update_one({**current_user.get_store_filter(), "id": item_id}, {"$set": update_doc})
    
    if result.modified_count == 0:
        raise HTTPException(status_code=500, detail="Error al actualizar el artículo")
    
    # Get the updated item
    updated_item = await db.items.find_one({**current_user.get_store_filter(), **{"id": item_id}}, {"_id": 0})
    
    return {
        "success": True,
        "message": "Mantenimiento completado. Contadores reseteados a 0.",
        "item": updated_item,
        "reset_info": {
            "previous_days_used": old_days_used,
            "previous_status": old_status,
            "new_days_used": 0,
            "new_status": "available"
        }
    }

@router.post("/items/bulk")
async def create_items_bulk(data: BulkItemCreate, current_user: CurrentUser = Depends(get_current_user)):
    """Create multiple items at once"""
    await check_plan_limit(current_user, 'items')
    created = []
    errors = []
    
    for item in data.items:
        existing = await db.items.find_one({**current_user.get_store_filter(), **{"barcode": item.barcode}})
        if existing:
            errors.append({"barcode": item.barcode, "error": "Already exists"})
            continue
        
        item_id = str(uuid.uuid4())
        
        # ⚠️  CRITICAL: Normalize item_type to prevent duplicates
        normalized_item_type = normalize_type_name(item.item_type)
        if not normalized_item_type:
            errors.append({"barcode": item.barcode, "error": "Empty item_type"})
            continue
        
        doc = {
            "id": item_id,
            "barcode": item.barcode,
            "item_type": normalized_item_type,  # ✅ NORMALIZED
            "brand": item.brand,
            "model": item.model,
            "size": item.size,
            "status": "available",
            "purchase_price": item.purchase_price,
            "purchase_date": item.purchase_date,
            "location": item.location or "",
            "maintenance_interval": item.maintenance_interval,
            "days_used": 0,
            "amortization": 0,
            "created_at": datetime.now(timezone.utc).isoformat()
        }
        await db.items.insert_one(doc)
        created.append(doc)
    
    return {"created": len(created), "errors": errors}

@router.post("/items/import-csv")
async def import_items_csv(file: UploadFile = File(...), current_user: CurrentUser = Depends(get_current_user)):
    """Import items from CSV file with automatic type AND tariff creation"""
    await check_plan_limit(current_user, 'items')
    if not file.filename.endswith('.csv'):
        raise HTTPException(status_code=400, detail="File must be CSV")
    
    content = await file.read()
    decoded = content.decode('utf-8')
    reader = csv.DictReader(io.StringIO(decoded))
    
    created = []
    errors = []
    types_created = []
    
    for row in reader:
        try:
            barcode = row.get('barcode', row.get('codigo', '')).strip()
            if not barcode:
                errors.append({"row": row, "error": "Missing barcode"})
                continue
            
            existing = await db.items.find_one({**current_user.get_store_filter(), **{"barcode": barcode}})
            if existing:
                errors.append({"barcode": barcode, "error": "Already exists"})
                continue
            
            # ============ AUTO-CREATE TYPE AND TARIFF (OBLIGATORIO) ============
            raw_item_type = row.get('item_type', row.get('tipo', row.get('type', 'general'))).strip()
            if not raw_item_type:
                raw_item_type = 'general'
            
            # Esta función GARANTIZA que tipo Y tarifa existen, y retorna tariff_id y precio
            type_tariff_data = await ensure_type_and_tariff_exist(current_user.store_id, raw_item_type)
            normalized_type = type_tariff_data["normalized_type"]
            tariff_id = type_tariff_data["tariff_id"]
            daily_rate = type_tariff_data["daily_rate"]
            
            if normalized_type not in types_created:
                type_check = await db.item_types.find_one({
                    "store_id": current_user.store_id, 
                    "value": normalized_type
                })
                if type_check and type_check.get("created_at", "").startswith(datetime.now(timezone.utc).strftime("%Y-%m-%d")):
                    types_created.append(normalized_type)
            # ===================================================================
            
            item_id = str(uuid.uuid4())
            doc = {
                "id": item_id,
                "store_id": current_user.store_id,
                "barcode": barcode,
                "item_type": normalized_type,
                "brand": row.get('brand', row.get('marca', '')).strip(),
                "model": row.get('model', row.get('modelo', '')).strip(),
                "size": row.get('size', row.get('talla', '')).strip(),
                "status": "available",
                "purchase_price": float(row.get('purchase_price', row.get('precio_coste', 0)) or 0),
                "purchase_date": row.get('purchase_date', row.get('fecha_compra', datetime.now().strftime('%Y-%m-%d'))).strip(),
                "location": row.get('location', row.get('ubicacion', '')).strip(),
                "maintenance_interval": int(row.get('maintenance_interval', row.get('mantenimiento_cada', 30)) or 30),
                "days_used": 0,
                "amortization": 0,
                "created_at": datetime.now(timezone.utc).isoformat(),
                # ============ ASIGNACIÓN OBLIGATORIA DE TARIFA ============
                "tariff_id": tariff_id,  # SIEMPRE asignado
                "rental_price": daily_rate  # SIEMPRE asignado (puede ser 0 si tarifa nueva)
                # ==========================================================
            }
            
            await db.items.insert_one(doc)
            created.append({"barcode": barcode, "type": normalized_type})
        except Exception as e:
            errors.append({"barcode": row.get('barcode', 'unknown'), "error": str(e)})
    
    # 🔄 SELF-HEALING: Sincronizar tipos después de la importación
    try:
        await sync_item_types_from_inventory(current_user.store_id)
        logger.info(f"✅ Auto-sync after CSV import for store {current_user.store_id}")
    except Exception as e:
        logger.error(f"Error auto-syncing types after CSV import: {e}")
    
    return {
        "created": len(created), 
        "errors": errors, 
        "total_rows": len(created) + len(errors),
        "types_created": len(set(types_created)),
        "new_types": list(set(types_created))
    }

# Universal import endpoint for inventory (with field mapping)
@router.post("/items/import")
async def import_items(request: ItemImportRequest, current_user: CurrentUser = Depends(get_current_user)):
    """Import items with field mapping support, automatic type creation and tariff assignment"""
    store_filter = current_user.get_store_filter()

    # ── Pre-check plan limit BEFORE inserting (account for batch size) ──
    store = await db.stores.find_one({"store_id": current_user.store_id})
    plan_info = get_plan_limits(store)
    max_items = plan_info["max_items"]
    plan_type = store.get("plan") or store.get("plan_type", "trial")

    if max_items < 999999:
        current_count = await db.items.count_documents(store_filter)
        items_to_import = len(request.items)
        if current_count + items_to_import > max_items:
            remaining = max(0, max_items - current_count)
            raise HTTPException(
                status_code=403,
                detail={
                    "error": "PLAN_LIMIT_EXCEEDED",
                    "limit_type": "items",
                    "current_count": current_count,
                    "max_allowed": max_items,
                    "plan_name": plan_info["name"],
                    "plan_type": plan_type,
                    "message": f"No puedes importar {items_to_import} artículos. Tu plan permite {max_items} en total, ya tienes {current_count} y solo puedes añadir {remaining} más."
                }
            )

    imported = 0
    duplicates = 0
    errors = 0
    duplicate_codes = []
    types_created = []

    # Pre-fetch existing codes in one query to avoid per-item DB calls
    existing_codes = set()
    existing_barcodes = set()
    async for doc in db.items.find(store_filter, {"internal_code": 1, "barcode": 1, "_id": 0}):
        if doc.get("internal_code"):
            existing_codes.add(doc["internal_code"].upper())
        if doc.get("barcode"):
            existing_barcodes.add(doc["barcode"])

    docs_to_insert = []

    for item in request.items:
        try:
            internal_code = item.internal_code.strip().upper()
            if not internal_code or not item.item_type or not item.brand or not item.size:
                errors += 1
                continue

            # Check for duplicate by internal_code (in-memory)
            if internal_code in existing_codes:
                duplicates += 1
                duplicate_codes.append(internal_code)
                continue

            # Check for duplicate barcode if provided (in-memory)
            barcode = item.barcode.strip() if item.barcode and item.barcode.strip() else internal_code
            if barcode in existing_barcodes:
                duplicates += 1
                duplicate_codes.append(f"{internal_code} (barcode)")
                continue

            # ============ AUTO-CREATE TYPE AND TARIFF (OBLIGATORIO) ============
            raw_item_type = item.item_type.strip() if item.item_type else "general"
            type_tariff_data = await ensure_type_and_tariff_exist(current_user.store_id, raw_item_type)
            normalized_type = type_tariff_data["normalized_type"]
            tariff_id = type_tariff_data["tariff_id"]
            daily_rate = type_tariff_data["daily_rate"]

            if normalized_type not in types_created:
                types_created.append(normalized_type)
            # ===================================================================

            item_id = str(uuid.uuid4())
            doc = {
                "id": item_id,
                "store_id": current_user.store_id,
                "internal_code": internal_code,
                "barcode": barcode,
                "serial_number": item.serial_number.strip() if item.serial_number else "",
                "item_type": normalized_type,
                "brand": item.brand.strip(),
                "model": item.model.strip() if item.model else "",
                "size": str(item.size).strip(),
                "binding": item.binding.strip() if item.binding else "",
                "category": "STANDARD",
                "status": "available",
                "purchase_price": float(item.purchase_price) if item.purchase_price else 0,
                "purchase_date": item.purchase_date.strip() if item.purchase_date else datetime.now().strftime('%Y-%m-%d'),
                "location": item.location.strip() if item.location else "",
                "maintenance_interval": 30,
                "days_used": 0,
                "amortization": 0,
                "created_at": datetime.now(timezone.utc).isoformat(),
                "tariff_id": tariff_id,
                "rental_price": daily_rate
            }

            docs_to_insert.append(doc)
            existing_codes.add(internal_code)
            existing_barcodes.add(barcode)
            imported += 1

        except Exception as e:
            errors += 1
            logger.error(f"Error importing item {getattr(item, 'internal_code', '?')}: {str(e)}")

    # Batch insert all valid docs at once
    if docs_to_insert:
        await db.items.insert_many(docs_to_insert, ordered=False)
    
    # 🔄 SELF-HEALING: Sincronizar tipos después de la importación
    try:
        await sync_item_types_from_inventory(current_user.store_id)
        logger.info(f"✅ Auto-sync after items import for store {current_user.store_id}")
    except Exception as e:
        logger.error(f"Error auto-syncing types after import: {e}")
    
    return {
        "imported": imported,
        "duplicates": duplicates,
        "errors": errors,
        "duplicate_codes": duplicate_codes[:50],
        "types_created": len(set(types_created)),
        "new_types": list(set(types_created))
    }

@router.post("/items/generate-barcodes")
async def generate_barcodes(data: GenerateBarcodeRequest, current_user: CurrentUser = Depends(get_current_user)):
    """Generate unique barcodes"""
    barcodes = []
    timestamp = datetime.now().strftime('%y%m%d')
    
    # Get last barcode with prefix
    last = await db.items.find_one(
        {"barcode": {"$regex": f"^{data.prefix}"}},
        sort=[("barcode", -1)]
    )
    
    if last:
        try:
            last_num = int(last["barcode"][-6:])
        except:
            last_num = 0
    else:
        last_num = 0
    
    for i in range(data.count):
        next_num = last_num + i + 1
        barcode = f"{data.prefix}{timestamp}{next_num:06d}"
        barcodes.append(barcode)
    
    return {"barcodes": barcodes}

@router.get("/items/export-csv")
async def export_items_csv(current_user: CurrentUser = Depends(get_current_user)):
    """Export all items as CSV"""
    items = await db.items.find({**current_user.get_store_filter(), }, {"_id": 0}).to_list(10000)
    
    output = io.StringIO()
    fieldnames = ['barcode', 'item_type', 'brand', 'model', 'size', 'status', 
                  'purchase_price', 'purchase_date', 'location', 'maintenance_interval', 
                  'days_used', 'amortization']
    writer = csv.DictWriter(output, fieldnames=fieldnames, extrasaction='ignore')
    writer.writeheader()
    for item in items:
        writer.writerow(item)
    
    from fastapi.responses import Response
    return Response(
        content=output.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=inventario.csv"}
    )

@router.get("/items/stats")
async def get_inventory_stats(current_user: CurrentUser = Depends(get_current_user)):
    """
    Calculate inventory stats with proper business logic:
    - Excludes 'retired', 'deleted', 'lost' (baja/perdido) from rentable total
    - Calculates occupancy_percent based on rentable inventory only
    - Does NOT double-count Pack components (counts real physical units)
    
    Multi-tenant: Filters by store_id
    """
    pipeline = [
        {"$match": current_user.get_store_filter()},  # Multi-tenant: Filter by store
        {"$group": {
            "_id": "$status",
            "count": {"$sum": 1}
        }}
    ]
    stats = await db.items.aggregate(pipeline).to_list(20)
    
    result = {
        "available": 0, 
        "rented": 0, 
        "maintenance": 0, 
        "retired": 0,
        "lost": 0,
        "deleted": 0,
        "total": 0,           # Total bruto (todos los items)
        "rentable_total": 0,  # Total apto para alquilar (excluye retired/lost/deleted)
        "occupancy_percent": 0  # Porcentaje de ocupación sobre el inventario rentable
    }
    
    for s in stats:
        status = s["_id"] or "available"
        count = s["count"]
        
        if status in result:
            result[status] = count
        result["total"] += count
        
        # Rentable = available + rented + maintenance (excluye retired, lost, deleted)
        if status in ["available", "rented", "maintenance"]:
            result["rentable_total"] += count
    
    # Calculate occupancy percentage over RENTABLE inventory only
    # Formula: Stock_Ocupado = rented / (available + rented + maintenance) * 100
    if result["rentable_total"] > 0:
        result["occupancy_percent"] = round(
            (result["rented"] / result["rentable_total"]) * 100, 1
        )
    
    return result


@router.post("/packs", response_model=PackResponse)
async def create_pack(pack: PackCreate, current_user: CurrentUser = Depends(get_current_user)):
    """
    Create a new pack - requires at least one item type to exist in the store
    """
    store_filter = current_user.get_store_filter()
    
    # VALIDATION: Check if store has any items
    items_count = await db.items.count_documents(store_filter)
    if items_count == 0:
        raise HTTPException(
            status_code=400,
            detail="No se pueden crear packs sin artículos. Por favor, añade artículos primero."
        )
    
    # VALIDATION: Check if store has any item types
    item_types = await db.items.distinct("item_type", store_filter)
    if not item_types or len(item_types) == 0:
        raise HTTPException(
            status_code=400,
            detail="No se pueden crear packs sin tipos de artículos. Por favor, añade artículos primero."
        )
    
    pack_id = str(uuid.uuid4())
    doc = {
        "id": pack_id,
        "store_id": current_user.store_id,  # Multi-tenant: Add store_id
        "name": pack.name,
        "description": pack.description or "",
        "category": pack.category,
        "items": pack.items,
        "day_1": pack.day_1,
        "day_2": pack.day_2,
        "day_3": pack.day_3,
        "day_4": pack.day_4,
        "day_5": pack.day_5,
        "day_6": pack.day_6,
        "day_7": pack.day_7,
        "day_8": pack.day_8,
        "day_9": pack.day_9,
        "day_10": pack.day_10,
        "day_11_plus": pack.day_11_plus,
        "created_at": datetime.now(timezone.utc).isoformat()
    }
    await db.packs.insert_one(doc)
    return PackResponse(**doc)

@router.get("/packs", response_model=List[PackResponse])
async def get_packs(current_user: CurrentUser = Depends(get_current_user)):
    # Multi-tenant: Filter by store_id
    packs = await db.packs.find(current_user.get_store_filter(), {"_id": 0}).to_list(50)
    return [PackResponse(**p) for p in packs]

@router.put("/packs/{pack_id}", response_model=PackResponse)
async def update_pack(pack_id: str, pack: PackCreate, current_user: CurrentUser = Depends(get_current_user)):
    """
    Update pack - verifies items still exist in the store
    """
    store_filter = current_user.get_store_filter()
    
    # Multi-tenant: Check pack exists in same store
    existing = await db.packs.find_one({**store_filter, "id": pack_id})
    if not existing:
        raise HTTPException(status_code=404, detail="Pack not found")
    
    # VALIDATION: Check if store still has items
    items_count = await db.items.count_documents(store_filter)
    if items_count == 0:
        raise HTTPException(
            status_code=400,
            detail="No se puede actualizar el pack: la tienda no tiene artículos. El pack debería eliminarse."
        )
    
    update_doc = {
        "name": pack.name,
        "description": pack.description or "",
        "category": pack.category,
        "items": pack.items,
        "day_1": pack.day_1,
        "day_2": pack.day_2,
        "day_3": pack.day_3,
        "day_4": pack.day_4,
        "day_5": pack.day_5,
        "day_6": pack.day_6,
        "day_7": pack.day_7,
        "day_8": pack.day_8,
        "day_9": pack.day_9,
        "day_10": pack.day_10,
        "day_11_plus": pack.day_11_plus
    }
    # Multi-tenant: Update only in own store
    await db.packs.update_one({**store_filter, "id": pack_id}, {"$set": update_doc})
    
    updated = await db.packs.find_one({**store_filter, "id": pack_id}, {"_id": 0})
    return PackResponse(**updated)

@router.delete("/packs/{pack_id}")
async def delete_pack(pack_id: str, current_user: CurrentUser = Depends(get_current_user)):
    # Multi-tenant: Delete only from own store
    result = await db.packs.delete_one({**current_user.get_store_filter(), "id": pack_id})
    if result.deleted_count == 0:
        raise HTTPException(status_code=404, detail="Pack not found")
    return {"message": "Pack deleted"}


# ==================== TARIFFS ENDPOINTS ====================

@router.post("/tariffs", response_model=TariffResponse)
async def create_tariff(tariff: TariffCreate, current_user: CurrentUser = Depends(get_current_user)):
    """Create or update a tariff for an item type"""
    # Multi-tenant: Check existing within same store
    existing = await db.tariffs.find_one({**current_user.get_store_filter(), "item_type": tariff.item_type})
    if existing:
        # Update existing tariff in same store
        await db.tariffs.update_one(
            {**current_user.get_store_filter(), "item_type": tariff.item_type}, 
            {"$set": tariff.model_dump()}
        )
        updated = await db.tariffs.find_one({**current_user.get_store_filter(), "item_type": tariff.item_type}, {"_id": 0})
        return TariffResponse(**updated)
    
    # Create new tariff with store_id
    tariff_id = str(uuid.uuid4())
    doc = {"id": tariff_id, "store_id": current_user.store_id, **tariff.model_dump()}
    await db.tariffs.insert_one(doc)
    return TariffResponse(**doc)

@router.get("/tariffs", response_model=List[TariffResponse])
async def get_tariffs(current_user: CurrentUser = Depends(get_current_user)):
    """Get all tariffs for current store"""
    # Multi-tenant: Filter by store_id
    tariffs = await db.tariffs.find(current_user.get_store_filter(), {"_id": 0}).to_list(100)
    return [TariffResponse(**t) for t in tariffs]

@router.get("/tariffs/{item_type}", response_model=TariffResponse)
async def get_tariff(item_type: str, current_user: CurrentUser = Depends(get_current_user)):
    """Get tariff for specific item type"""
    # Multi-tenant: Filter by store_id
    tariff = await db.tariffs.find_one({**current_user.get_store_filter(), "item_type": item_type}, {"_id": 0})
    if not tariff:
        raise HTTPException(status_code=404, detail="Tariff not found")
    return TariffResponse(**tariff)

@router.delete("/tariffs/{item_type}")
async def delete_tariff(item_type: str, current_user: CurrentUser = Depends(get_current_user)):
    """Delete a tariff by item_type"""
    # Multi-tenant: Delete only from own store
    result = await db.tariffs.delete_one({**current_user.get_store_filter(), "item_type": item_type})
    if result.deleted_count == 0:
        raise HTTPException(status_code=404, detail="Tariff not found")
    return {"status": "success", "deleted": item_type}

@router.put("/tariffs/{tariff_id}")
async def update_tariff(tariff_id: str, tariff: TariffCreate, current_user: CurrentUser = Depends(get_current_user)):
    """
    Update a tariff and PROPAGATE the price to all items with this tariff.
    This ensures items always have the correct rental_price.
    """
    # Find existing tariff
    existing = await db.tariffs.find_one({**current_user.get_store_filter(), "id": tariff_id})
    if not existing:
        raise HTTPException(status_code=404, detail="Tariff not found")
    
    # Update tariff
    update_data = tariff.model_dump()
    await db.tariffs.update_one(
        {"id": tariff_id},
        {"$set": update_data}
    )
    
    # PROPAGATE: Update rental_price in ALL items with this tariff
    # El precio base es day_1 (precio por 1 día)
    new_price = tariff.day_1 if tariff.day_1 is not None else 0.0
    item_type = existing.get("item_type", "")
    
    propagate_result = await db.items.update_many(
        {**current_user.get_store_filter(), "tariff_id": tariff_id},
        {"$set": {"rental_price": new_price}}
    )
    
    logger.info(f"✅ Tariff '{item_type}' updated. Price €{new_price} propagated to {propagate_result.modified_count} items.")
    
    updated = await db.tariffs.find_one({"id": tariff_id}, {"_id": 0})
    return TariffResponse(**updated)


# ==================== INVENTORY STATS ====================

async def get_inventory_stats(current_user: CurrentUser):
    """
    Get inventory statistics - used by dashboard.
    Returns count by status (available, rented, maintenance, retired)
    """
    store_filter = current_user.get_store_filter()
    
    # Count by status
    status_counts = {}
    for status in ["available", "rented", "maintenance", "retired", "lost"]:
        count = await db.items.count_documents({**store_filter, "status": status})
        status_counts[status] = count
    
    # Total rentable inventory (excludes retired/deleted/lost)
    total_rentable = status_counts["available"] + status_counts["rented"] + status_counts["maintenance"]
    
    # Calculate occupancy percentage
    occupancy_percent = 0
    if total_rentable > 0:
        occupancy_percent = round((status_counts["rented"] / total_rentable) * 100, 1)
    
    return {
        "total": sum(status_counts.values()),
        "total_rentable": total_rentable,
        "available": status_counts["available"],
        "rented": status_counts["rented"],
        "maintenance": status_counts["maintenance"],
        "retired": status_counts["retired"],
        "lost": status_counts.get("lost", 0),
        "occupancy_percent": occupancy_percent
    }

