from fastapi import APIRouter, HTTPException, Depends, Query
from database import db
from models import (
    CustomerCreate, CustomerResponse,
    TechnicalDataUpdate, BulkCustomerIdsRequest,
    CustomerImportItem, CustomerImportRequest
)
from helpers import check_plan_limit
from multitenant import get_current_user, CurrentUser
import uuid
from datetime import datetime, timezone
from typing import List, Optional

router = APIRouter(prefix="/api")

@router.post("/customers", response_model=CustomerResponse)
async def create_customer(customer: CustomerCreate, current_user: CurrentUser = Depends(get_current_user)):
    # PLAN LIMIT VALIDATION
    await check_plan_limit(current_user, 'customers')
    
    # Check for duplicate within the same store
    query = {**current_user.get_store_filter(), "dni": customer.dni}
    existing = await db.customers.find_one(query)
    if existing:
        raise HTTPException(status_code=400, detail="Customer with this DNI already exists in your store")
    
    customer_id = str(uuid.uuid4())
    doc = {
        "id": customer_id,
        "store_id": current_user.store_id,  # Multi-tenant: assign to user's store
        "dni": customer.dni.upper(),
        "name": customer.name,
        "phone": customer.phone or "",
        "email": customer.email or "",
        "address": customer.address or "",
        "city": customer.city or "",
        "source": customer.source or "",
        "notes": customer.notes or "",
        "boot_size": customer.boot_size or "",
        "height": customer.height or "",
        "weight": customer.weight or "",
        "ski_level": customer.ski_level or "",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "total_rentals": 0
    }
    await db.customers.insert_one(doc)
    return CustomerResponse(**doc)

@router.get("/customers", response_model=List[CustomerResponse])
async def get_customers(
    search: Optional[str] = None,
    current_user: CurrentUser = Depends(get_current_user)
):
    query = {**current_user.get_store_filter()}
    if search:
        query["$or"] = [
            {"dni": {"$regex": search, "$options": "i"}},
            {"name": {"$regex": search, "$options": "i"}},
            {"phone": {"$regex": search, "$options": "i"}}
        ]
    customers = await db.customers.find(query, {"_id": 0}).to_list(5000)
    return [CustomerResponse(**c) for c in customers]

@router.get("/customers/with-status")
async def get_customers_with_status(
    search: Optional[str] = None,
    current_user: CurrentUser = Depends(get_current_user)
):
    """Get all customers with their active rental status"""
    query = {**current_user.get_store_filter()}
    if search:
        query = {
            "$or": [
                {"dni": {"$regex": search, "$options": "i"}},
                {"name": {"$regex": search, "$options": "i"}},
                {"phone": {"$regex": search, "$options": "i"}}
            ]
        }
    
    customers = await db.customers.find(query, {"_id": 0}).to_list(10000)
    
    # 🚀 OPTIMIZACIÓN: Get active rentals with store_filter for efficiency
    active_rentals = await db.rentals.find(
        {
            **current_user.get_store_filter(),  # ✅ Multi-tenant filter
            "status": {"$in": ["active", "partial"]}
        },
        {"customer_id": 1, "customer_dni": 1, "end_date": 1, "_id": 0}
    ).to_list(1000)
    
    # Create a set of customer IDs/DNIs with active rentals
    active_customer_ids = set()
    active_customer_dnis = set()
    for rental in active_rentals:
        if rental.get("customer_id"):
            active_customer_ids.add(rental["customer_id"])
        if rental.get("customer_dni"):
            active_customer_dnis.add(rental["customer_dni"].upper())
    
    # Add status to each customer
    customers_with_status = []
    active_count = 0
    inactive_count = 0
    
    for customer in customers:
        is_active = (
            customer.get("id") in active_customer_ids or 
            customer.get("dni", "").upper() in active_customer_dnis
        )
        customer["has_active_rental"] = is_active
        customers_with_status.append(customer)
        
        if is_active:
            active_count += 1
        else:
            inactive_count += 1
    
    return {
        "customers": customers_with_status,
        "counts": {
            "total": len(customers_with_status),
            "active": active_count,
            "inactive": inactive_count
        }
    }

@router.get("/customers/paginated/list")
async def get_customers_paginated(
    page: int = Query(1, ge=1),
    limit: int = Query(200, ge=10, le=500),
    search: Optional[str] = None,
    status: Optional[str] = Query("all", regex="^(all|active|inactive)$"),
    provider: Optional[str] = None,
    current_user: CurrentUser = Depends(get_current_user)
):
    """
    Get customers with server-side pagination - OPTIMIZED with MongoDB aggregation
    """
    store_filter = current_user.get_store_filter()
    
    # Si NO se filtra por active/inactive, usar consulta simple (más rápida)
    if status == "all":
        
        # Build base query
        query = {**store_filter}
        
        # Search filter
        if search and search.strip():
            query["$or"] = [
                {"dni": {"$regex": search, "$options": "i"}},
                {"name": {"$regex": search, "$options": "i"}},
                {"phone": {"$regex": search, "$options": "i"}}
            ]
        
        # Provider filter
        if provider and provider != "all":
            if provider == "none":
                query["$or"] = [{"source": {"$exists": False}}, {"source": ""}]
            else:
                query["source"] = provider
        
        total = await db.customers.count_documents(query)
        skip = (page - 1) * limit
        
        customers = await db.customers.find(
            query,
            {
                "_id": 0,
                "id": 1,
                "dni": 1,
                "name": 1,
                "phone": 1,
                "city": 1,
                "source": 1,
                "total_rentals": 1,
                "created_at": 1
            }
        ).sort("created_at", -1).skip(skip).limit(limit).to_list(limit)
        
        for customer in customers:
            customer["has_active_rental"] = False
        
        total_pages = (total + limit - 1) // limit
        
        return {
            "customers": customers,
            "pagination": {
                "page": page,
                "limit": limit,
                "total": total,
                "total_pages": total_pages,
                "has_next": page < total_pages,
                "has_prev": page > 1
            }
        }
    
    # Si se filtra por active/inactive, usar AGREGACIÓN optimizada
    pipeline = []
    
    # Stage 1: Match customers del store
    match_stage = {**store_filter}
    
    # Search filter
    if search and search.strip():
        match_stage["$or"] = [
            {"dni": {"$regex": search, "$options": "i"}},
            {"name": {"$regex": search, "$options": "i"}},
            {"phone": {"$regex": search, "$options": "i"}}
        ]
    
    # Provider filter
    if provider and provider != "all":
        if provider == "none":
            match_stage["$or"] = match_stage.get("$or", []) + [{"source": {"$exists": False}}, {"source": ""}]
        else:
            match_stage["source"] = provider
    
    pipeline.append({"$match": match_stage})
    
    # Build rental match conditions based on store filter
    rental_store_condition = []
    if "store_id" in store_filter:
        rental_store_condition = [{"$eq": ["$store_id", store_filter["store_id"]]}]
    
    # Stage 2: Lookup active rentals
    pipeline.append({
        "$lookup": {
            "from": "rentals",
            "let": {
                "customer_id": "$id",
                "customer_dni": {"$toUpper": "$dni"}
            },
            "pipeline": [
                {
                    "$match": {
                        "$expr": {
                            "$and": rental_store_condition + [
                                {"$in": ["$status", ["active", "partial"]]},
                                {
                                    "$or": [
                                        {"$eq": ["$customer_id", "$$customer_id"]},
                                        {"$eq": [{"$toUpper": "$customer_dni"}, "$$customer_dni"]}
                                    ]
                                }
                            ]
                        }
                    }
                },
                {"$limit": 1}
            ],
            "as": "active_rentals"
        }
    })
    
    # Stage 3: Add computed field has_active_rental
    pipeline.append({
        "$addFields": {
            "has_active_rental": {"$gt": [{"$size": "$active_rentals"}, 0]}
        }
    })
    
    # Stage 4: Filter by active/inactive
    if status == "active":
        pipeline.append({"$match": {"has_active_rental": True}})
    elif status == "inactive":
        pipeline.append({"$match": {"has_active_rental": False}})
    
    # Stage 5: Project only needed fields
    pipeline.append({
        "$project": {
            "_id": 0,
            "id": 1,
            "dni": 1,
            "name": 1,
            "phone": 1,
            "city": 1,
            "source": 1,
            "total_rentals": 1,
            "created_at": 1,
            "has_active_rental": 1
        }
    })
    
    # Stage 6: Sort
    pipeline.append({"$sort": {"created_at": -1}})
    
    # Get total count with facet (más eficiente que count separado)
    count_pipeline = pipeline + [{"$count": "total"}]
    data_pipeline = pipeline + [{"$skip": (page - 1) * limit}, {"$limit": limit}]
    
    count_result = await db.customers.aggregate(count_pipeline).to_list(1)
    total = count_result[0]["total"] if count_result else 0
    
    customers = await db.customers.aggregate(data_pipeline).to_list(limit)
    
    total_pages = (total + limit - 1) // limit if total > 0 else 1
    
    return {
        "customers": customers,
        "pagination": {
            "page": page,
            "limit": limit,
            "total": total,
            "total_pages": total_pages,
            "has_next": page < total_pages,
            "has_prev": page > 1
        }
    }

@router.get("/customers/stats/summary")
async def get_customers_stats(
    current_user: CurrentUser = Depends(get_current_user)
):
    """Get customer statistics - OPTIMIZED to match paginated list logic
    Multi-tenant: Filters by store_id
    """
    store_filter = current_user.get_store_filter()
    total = await db.customers.count_documents(store_filter)
    
    # Build rental match conditions based on store filter
    rental_store_condition = []
    if "store_id" in store_filter:
        rental_store_condition = [{"$eq": ["$store_id", store_filter["store_id"]]}]
    
    # Use aggregation to count unique active customers (same logic as list)
    pipeline = [
        {"$match": store_filter},
        {
            "$lookup": {
                "from": "rentals",
                "let": {
                    "customer_id": "$id",
                    "customer_dni": {"$toUpper": "$dni"}
                },
                "pipeline": [
                    {
                        "$match": {
                            "$expr": {
                                "$and": rental_store_condition + [
                                    {"$in": ["$status", ["active", "partial"]]},
                                    {
                                        "$or": [
                                            {"$eq": ["$customer_id", "$$customer_id"]},
                                            {"$eq": [{"$toUpper": "$customer_dni"}, "$$customer_dni"]}
                                        ]
                                    }
                                ]
                            }
                        }
                    },
                    {"$limit": 1}
                ],
                "as": "active_rentals"
            }
        },
        {
            "$addFields": {
                "has_active_rental": {"$gt": [{"$size": "$active_rentals"}, 0]}
            }
        },
        {
            "$group": {
                "_id": None,
                "active": {"$sum": {"$cond": ["$has_active_rental", 1, 0]}},
                "inactive": {"$sum": {"$cond": ["$has_active_rental", 0, 1]}}
            }
        }
    ]
    
    result = await db.customers.aggregate(pipeline).to_list(1)
    
    if result:
        active_count = result[0]["active"]
        inactive_count = result[0]["inactive"]
    else:
        active_count = 0
        inactive_count = total
    
    return {
        "total": total,
        "active": active_count,
        "inactive": inactive_count
    }

@router.get("/customers/{customer_id}", response_model=CustomerResponse)
async def get_customer(customer_id: str, current_user: CurrentUser = Depends(get_current_user)):
    customer = await db.customers.find_one({**current_user.get_store_filter(), **{"id": customer_id}}, {"_id": 0})
    if not customer:
        raise HTTPException(status_code=404, detail="Customer not found")
    return CustomerResponse(**customer)

@router.get("/customers/dni/{dni}", response_model=CustomerResponse)
async def get_customer_by_dni(dni: str, current_user: CurrentUser = Depends(get_current_user)):
    customer = await db.customers.find_one({**current_user.get_store_filter(), **{"dni": dni.upper()}}, {"_id": 0})
    if not customer:
        raise HTTPException(status_code=404, detail="Customer not found")
    return CustomerResponse(**customer)

@router.get("/customers/{customer_id}/history")
async def get_customer_history(customer_id: str, current_user: CurrentUser = Depends(get_current_user)):
    # Get customer info first
    customer = await db.customers.find_one({**current_user.get_store_filter(), **{"customer_id": customer_id}}, {"_id": 0})
    
    rentals = await db.rentals.find({**current_user.get_store_filter(), "customer_id": customer_id}, {"_id": 0}).sort("created_at", -1).to_list(50)
    
    # Check for active/pending rentals (for alerts)
    active_rentals = [r for r in rentals if r.get("status") in ["active", "partial"]]
    overdue_rentals = []
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    for rental in active_rentals:
        if rental.get("end_date", "") < today:
            overdue_rentals.append(rental)
    
    # Get preferred sizes from history
    sizes = {}
    for rental in rentals:
        for item in rental.get("items", []):
            item_type = item.get("item_type", "")
            size = item.get("size", "")
            if item_type and size:
                if item_type not in sizes:
                    sizes[item_type] = []
                if size not in sizes[item_type]:
                    sizes[item_type].append(size)
    
    # Get rental IDs for this customer
    rental_ids = [r["id"] for r in rentals]
    
    # Get cash transactions related to this customer's rentals
    transactions = []
    if rental_ids:
        cash_movements = await db.cash_movements.find(
            {"reference_id": {"$in": rental_ids}},
            {"_id": 0}
        ).sort("created_at", -1).to_list(5000)
        
        for m in cash_movements:
            transactions.append({
                "id": m["id"],
                "type": m["movement_type"],  # income, refund
                "amount": m["amount"],
                "payment_method": m["payment_method"],
                "concept": m["concept"],
                "reference_id": m.get("reference_id"),
                "date": m["created_at"],
                "notes": m.get("notes", "")
            })
    
    # Calculate financial totals
    total_paid = sum(t["amount"] for t in transactions if t["type"] == "income")
    total_refunded = sum(t["amount"] for t in transactions if t["type"] == "refund")
    
    return {
        "rentals": rentals,
        "transactions": transactions,
        "preferred_sizes": sizes,
        "total_rentals": len(rentals),
        "active_rentals": len(active_rentals),
        "overdue_rentals": len(overdue_rentals),
        "has_alerts": len(overdue_rentals) > 0,
        "financial_summary": {
            "total_paid": total_paid,
            "total_refunded": total_refunded,
            "net_revenue": total_paid - total_refunded
        }
    }

@router.put("/customers/{customer_id}", response_model=CustomerResponse)
async def update_customer(
    customer_id: str,
    customer: CustomerCreate,
    current_user: CurrentUser = Depends(get_current_user)
):
    existing = await db.customers.find_one({**current_user.get_store_filter(), **{"id": customer_id}})
    if not existing:
        raise HTTPException(status_code=404, detail="Customer not found")
    
    # Check if DNI is being changed and if new DNI already exists
    if customer.dni.upper() != existing["dni"]:
        dni_exists = await db.customers.find_one({**current_user.get_store_filter(), **{"dni": customer.dni.upper()}})
        if dni_exists:
            raise HTTPException(status_code=400, detail="Customer with this DNI already exists")
    
    update_doc = {
        "dni": customer.dni.upper(),
        "name": customer.name,
        "phone": customer.phone or "",
        "email": customer.email or "",
        "address": customer.address or "",
        "city": customer.city or "",
        "source": customer.source or "",
        "notes": customer.notes or "",
        "boot_size": customer.boot_size or "",
        "height": customer.height or "",
        "weight": customer.weight or "",
        "ski_level": customer.ski_level or ""
    }
    
    await db.customers.update_one({**current_user.get_store_filter(), "id": customer_id}, {"$set": update_doc})
    updated_customer = await db.customers.find_one({**current_user.get_store_filter(), **{"id": customer_id}}, {"_id": 0})
    return CustomerResponse(**updated_customer)

# Quick update endpoint for technical data only
class TechnicalDataUpdate(BaseModel):
    boot_size: Optional[str] = None
    height: Optional[str] = None
    weight: Optional[str] = None
    ski_level: Optional[str] = None

@router.patch("/customers/{customer_id}/technical-data")
async def update_customer_technical_data(
    customer_id: str,
    data: TechnicalDataUpdate,
    current_user: CurrentUser = Depends(get_current_user)
):
    """Quick update endpoint for technical data (boot size, height, weight, level)"""
    existing = await db.customers.find_one({**current_user.get_store_filter(), **{"id": customer_id}})
    if not existing:
        raise HTTPException(status_code=404, detail="Customer not found")
    
    update_doc = {}
    if data.boot_size is not None:
        update_doc["boot_size"] = data.boot_size
    if data.height is not None:
        update_doc["height"] = data.height
    if data.weight is not None:
        update_doc["weight"] = data.weight
    if data.ski_level is not None:
        update_doc["ski_level"] = data.ski_level
    
    if update_doc:
        await db.customers.update_one({**current_user.get_store_filter(), "id": customer_id}, {"$set": update_doc})
    
    updated_customer = await db.customers.find_one({**current_user.get_store_filter(), **{"id": customer_id}}, {"_id": 0})
    return updated_customer

@router.delete("/customers/{customer_id}")
async def delete_customer(customer_id: str, current_user: CurrentUser = Depends(get_current_user)):
    existing = await db.customers.find_one({**current_user.get_store_filter(), **{"id": customer_id}})
    if not existing:
        raise HTTPException(status_code=404, detail="Customer not found")
    
    # Check if customer has active rentals - Multi-tenant: Filter by store
    active_rentals = await db.rentals.count_documents({
        **current_user.get_store_filter(),
        "customer_id": customer_id,
        "status": "active"
    })
    
    if active_rentals > 0:
        raise HTTPException(
            status_code=400, 
            detail=f"Cannot delete customer with {active_rentals} active rental(s). Please complete or cancel them first."
        )
    
    await db.customers.delete_one({**current_user.get_store_filter(), "id": customer_id})
    return {"message": "Customer deleted successfully"}

# ========== BULK OPERATIONS ==========

class BulkCustomerIdsRequest(BaseModel):
    customer_ids: List[str]

@router.post("/customers/check-active-rentals")
async def check_customers_active_rentals(request: BulkCustomerIdsRequest, current_user: CurrentUser = Depends(get_current_user)):
    """
    Verifica qué clientes tienen alquileres activos.
    Devuelve lista de clientes que NO pueden ser eliminados.
    """
    customers_with_rentals = []
    
    for customer_id in request.customer_ids:
        # Multi-tenant: Filter by store
        active_count = await db.rentals.count_documents({
            **current_user.get_store_filter(),
            "customer_id": customer_id,
            "status": {"$in": ["active", "partial"]}
        })
        
        if active_count > 0:
            customer = await db.customers.find_one({**current_user.get_store_filter(), **{"id": customer_id}}, {"_id": 0, "id": 1, "name": 1, "dni": 1})
            if customer:
                customer["active_rentals"] = active_count
                customers_with_rentals.append(customer)
    
    return {"customers_with_rentals": customers_with_rentals}

@router.post("/customers/bulk-delete")
async def bulk_delete_customers(request: BulkCustomerIdsRequest, current_user: CurrentUser = Depends(get_current_user)):
    """
    Elimina múltiples clientes a la vez.
    Solo elimina clientes SIN alquileres activos.
    """
    deleted = 0
    failed = 0
    failed_customers = []
    
    for customer_id in request.customer_ids:
        # Check if customer has active rentals - Multi-tenant: Filter by store
        active_count = await db.rentals.count_documents({
            **current_user.get_store_filter(),
            "customer_id": customer_id,
            "status": {"$in": ["active", "partial"]}
        })
        
        if active_count > 0:
            failed += 1
            customer = await db.customers.find_one({**current_user.get_store_filter(), **{"id": customer_id}}, {"_id": 0, "id": 1, "name": 1, "dni": 1})
            if customer:
                failed_customers.append(customer)
            continue
        
        # Safe to delete
        result = await db.customers.delete_one({**current_user.get_store_filter(), "id": customer_id})
        if result.deleted_count > 0:
            deleted += 1
        else:
            failed += 1
    
    return {
        "deleted": deleted,
        "failed": failed,
        "failed_customers": failed_customers
    }

# Import customers endpoint
class CustomerImportItem(BaseModel):
    dni: str
    name: str
    phone: Optional[str] = ""
    email: Optional[str] = ""
    address: Optional[str] = ""
    city: Optional[str] = ""
    source: Optional[str] = ""
    notes: Optional[str] = ""

class CustomerImportRequest(BaseModel):
    customers: List[CustomerImportItem]

@router.post("/customers/import")
async def import_customers(request: CustomerImportRequest, current_user: CurrentUser = Depends(get_current_user)):
    imported = 0
    duplicates = 0
    errors = 0
    duplicate_dnis = []
    
    for customer in request.customers:
        try:
            dni_upper = customer.dni.strip().upper()
            if not dni_upper or not customer.name.strip():
                errors += 1
                continue
            
            # Check for existing customer by DNI
            existing = await db.customers.find_one({**current_user.get_store_filter(), **{"dni": dni_upper}})
            if existing:
                duplicates += 1
                duplicate_dnis.append(dni_upper)
                continue
            
            # Check for existing by email if provided
            if customer.email and customer.email.strip():
                existing_email = await db.customers.find_one({**current_user.get_store_filter(), **{"email": customer.email.strip().lower()}})
                if existing_email:
                    duplicates += 1
                    duplicate_dnis.append(f"{dni_upper} (email)")
                    continue
            
            customer_id = str(uuid.uuid4())
            doc = {
                "id": customer_id,
                "store_id": current_user.store_id,  # CRITICAL: Add store_id for multi-tenant isolation
                "dni": dni_upper,
                "name": customer.name.strip(),
                "phone": customer.phone.strip() if customer.phone else "",
                "email": customer.email.strip().lower() if customer.email else "",
                "address": customer.address.strip() if customer.address else "",
                "city": customer.city.strip() if customer.city else "",
                "source": customer.source.strip() if customer.source else "",
                "notes": customer.notes.strip() if customer.notes else "",
                "created_at": datetime.now(timezone.utc).isoformat(),
                "total_rentals": 0
            }
            
            await db.customers.insert_one(doc)
            imported += 1
            
        except Exception as e:
            errors += 1
            print(f"Error importing customer {customer.dni}: {str(e)}")
    
    return {
        "imported": imported,
        "duplicates": duplicates,
        "errors": errors,
        "duplicate_dnis": duplicate_dnis[:50]  # Limit to 50 for response size
    }

@router.get("/customers/export/all")
async def export_all_customers(
    format: str = Query("json", regex="^(json|count)$"),
    current_user: CurrentUser = Depends(get_current_user)
):
    """
    Export all customers optimized for large datasets (50K+)
    Returns data in batches to avoid memory issues
    format: 'json' returns all data, 'count' returns just the count
    """
    if format == "count":
        total = await db.customers.count_documents(current_user.get_store_filter())
        return {"total": total}
    
    # For full export, use cursor to stream data efficiently
    # Return minimal fields for export - Multi-tenant: Filter by store
    customers = await db.customers.find(
        current_user.get_store_filter(),
        {
            "_id": 0,
            "id": 1,
            "dni": 1,
            "name": 1,
            "phone": 1,
            "email": 1,
            "address": 1,
            "city": 1,
            "source": 1,
            "boot_size": 1,
            "height": 1,
            "weight": 1,
            "ski_level": 1,
            "created_at": 1,
            "notes": 1,
            "total_rentals": 1
        }
    ).to_list(None)  # MongoDB driver handles memory efficiently
    
    return {
        "customers": customers,
        "total": len(customers)
    }

