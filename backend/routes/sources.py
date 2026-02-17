from fastapi import APIRouter, HTTPException, Depends, Query
from database import db
from models import SourceCreate, SourceResponse
from multitenant import get_current_user, CurrentUser
import uuid
from datetime import datetime, timezone
from typing import List, Optional

router = APIRouter(prefix="/api")

@router.post("/sources", response_model=SourceResponse)
async def create_source(source: SourceCreate, current_user: CurrentUser = Depends(get_current_user)):
    # Multi-tenant: Check existing within same store
    existing = await db.sources.find_one({**current_user.get_store_filter(), "name": source.name})
    if existing:
        raise HTTPException(status_code=400, detail="Source already exists")
    
    source_id = str(uuid.uuid4())
    doc = {
        "id": source_id,
        "store_id": current_user.store_id,  # Multi-tenant: Add store_id
        "name": source.name,
        "is_favorite": source.is_favorite,
        "discount_percent": source.discount_percent,
        "commission_percent": source.commission_percent,
        "contact_person": source.contact_person or "",
        "email": source.email or "",
        "phone": source.phone or "",
        "notes": source.notes or "",
        "active": source.active,
        "customer_count": 0,
        "created_at": datetime.now(timezone.utc).isoformat()
    }
    await db.sources.insert_one(doc)
    return SourceResponse(**doc)

@router.get("/sources", response_model=List[SourceResponse])
async def get_sources(current_user: CurrentUser = Depends(get_current_user)):
    # Multi-tenant: Filter by store_id
    sources = await db.sources.find(current_user.get_store_filter(), {"_id": 0}).sort([("is_favorite", -1), ("name", 1)]).to_list(5000)
    
    # Count customers per source (within same store)
    for source in sources:
        count = await db.customers.count_documents({**current_user.get_store_filter(), "source": source["name"]})
        source["customer_count"] = count
    
    return [SourceResponse(**s) for s in sources]

@router.delete("/sources/{source_id}")
async def delete_source(source_id: str, current_user: CurrentUser = Depends(get_current_user)):
    # SEGURIDAD: Solo ADMIN puede eliminar proveedores
    if current_user.role not in ["admin", "super_admin"]:
        raise HTTPException(status_code=403, detail="Solo los administradores pueden eliminar proveedores")
    
    # Multi-tenant: Check source exists in same store
    source = await db.sources.find_one({**current_user.get_store_filter(), "id": source_id})
    if not source:
        raise HTTPException(status_code=404, detail="Proveedor no encontrado")
    
    # INTEGRIDAD: Verificar si hay clientes vinculados
    customer_count = await db.customers.count_documents({**current_user.get_store_filter(), "source": source["name"]})
    if customer_count > 0:
        raise HTTPException(
            status_code=400, 
            detail=f"No se puede eliminar el proveedor porque tiene {customer_count} cliente(s) asociado(s). Reasigna los clientes a otro proveedor primero."
        )
    
    # INTEGRIDAD: Verificar si hay artículos vinculados (por provider_id o source)
    items_by_provider_id = await db.items.count_documents({**current_user.get_store_filter(), "provider_id": source_id})
    items_by_source_name = await db.items.count_documents({**current_user.get_store_filter(), "source": source["name"]})
    total_items = items_by_provider_id + items_by_source_name
    
    if total_items > 0:
        raise HTTPException(
            status_code=400, 
            detail=f"No se puede eliminar el proveedor porque tiene {total_items} artículo(s) asociado(s). Reasigna los artículos a otro proveedor primero."
        )
    
    # Multi-tenant: Delete only from own store
    await db.sources.delete_one({**current_user.get_store_filter(), "id": source_id})
    return {"message": "Proveedor eliminado correctamente"}

@router.put("/sources/{source_id}", response_model=SourceResponse)
async def update_source(source_id: str, source: SourceCreate, current_user: CurrentUser = Depends(get_current_user)):
    # Multi-tenant: Check existing in same store
    existing = await db.sources.find_one({**current_user.get_store_filter(), "id": source_id})
    if not existing:
        raise HTTPException(status_code=404, detail="Source not found")
    
    # Check if name changed and new name exists (within same store)
    if source.name != existing["name"]:
        name_exists = await db.sources.find_one({**current_user.get_store_filter(), "name": source.name, "id": {"$ne": source_id}})
        if name_exists:
            raise HTTPException(status_code=400, detail="Source name already exists")
    
    update_doc = {
        "name": source.name,
        "is_favorite": source.is_favorite,
        "discount_percent": source.discount_percent,
        "commission_percent": source.commission_percent,
        "contact_person": source.contact_person or "",
        "email": source.email or "",
        "phone": source.phone or "",
        "notes": source.notes or "",
        "active": source.active
    }
    # Multi-tenant: Update only in own store
    await db.sources.update_one({**current_user.get_store_filter(), "id": source_id}, {"$set": update_doc})
    
    updated = await db.sources.find_one({**current_user.get_store_filter(), "id": source_id}, {"_id": 0})
    # Count customers from same store
    count = await db.customers.count_documents({**current_user.get_store_filter(), "source": updated["name"]})
    updated["customer_count"] = count
    return SourceResponse(**updated)

@router.get("/sources/{source_id}/stats")
async def get_source_stats(
    source_id: str,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    current_user: CurrentUser = Depends(get_current_user)
):
    """Get statistics for a specific provider/source with optional date filtering"""
    # Multi-tenant: Check source exists in same store
    source = await db.sources.find_one({**current_user.get_store_filter(), "id": source_id}, {"_id": 0})
    if not source:
        raise HTTPException(status_code=404, detail="Source not found")
    
    # Get customers from this source (within same store)
    customers = await db.customers.find({**current_user.get_store_filter(), "source": source["name"]}, {"_id": 0}).to_list(10000)
    customer_ids = [c["id"] for c in customers]
    customer_dnis = [c["dni"].upper() for c in customers if c.get("dni")]
    
    # Build rental query with optional date filters
    rental_query = {
        **current_user.get_store_filter(),
        "$or": [
            {"customer_id": {"$in": customer_ids}},
            {"customer_dni": {"$in": customer_dnis}}
        ]
    }
    
    # Add date filters if provided
    if date_from or date_to:
        date_filter = {}
        if date_from:
            date_filter["$gte"] = date_from
        if date_to:
            date_filter["$lte"] = date_to + "T23:59:59"
        if date_filter:
            rental_query["created_at"] = date_filter
    
    # Get rentals from these customers (within same store)
    rentals = await db.rentals.find(
        rental_query,
        {"_id": 0}
    ).sort("created_at", -1).to_list(10000)
    
    # Calculate statistics
    total_revenue = sum(r.get("total_amount", 0) for r in rentals)
    total_commission = total_revenue * (source.get("commission_percent", 0) / 100)
    average_ticket = total_revenue / len(rentals) if rentals else 0
    
    # Count unique customers in filtered rentals
    unique_customers = set()
    for r in rentals:
        if r.get("customer_id"):
            unique_customers.add(r["customer_id"])
        elif r.get("customer_dni"):
            unique_customers.add(r["customer_dni"].upper())
    
    # Prepare detailed rental list
    rental_details = []
    for rental in rentals:
        commission = rental.get("total_amount", 0) * (source.get("commission_percent", 0) / 100)
        rental_details.append({
            "date": rental.get("created_at", ""),
            "customer_name": rental.get("customer_name", ""),
            "customer_dni": rental.get("customer_dni", ""),
            "amount": rental.get("total_amount", 0),
            "commission": commission,
            "rental_id": rental.get("id", "")
        })
    
    return {
        "source": source,
        "stats": {
            "total_customers": len(unique_customers) if date_from or date_to else len(customers),
            "total_revenue": total_revenue,
            "average_ticket": average_ticket,
            "total_commission": total_commission,
            "total_rentals": len(rentals)
        },
        "rentals": rental_details,
        "date_filter": {
            "from": date_from,
            "to": date_to
        }
    }

