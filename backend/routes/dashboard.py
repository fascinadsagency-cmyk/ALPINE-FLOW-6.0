from fastapi import APIRouter, HTTPException, Depends, Query
from database import db
from multitenant import get_current_user, CurrentUser
from routes.inventory import get_inventory_stats
import logging
from datetime import datetime, timezone, timedelta
from typing import Optional

router = APIRouter(prefix="/api")
logger = logging.getLogger(__name__)

@router.get("/reports/stats")
async def get_stats(current_user: CurrentUser = Depends(get_current_user)):
    """
    Dashboard stats - revenue_today now comes from cash_movements (Single Source of Truth)
    This ensures Dashboard shows same value as Cash Register.
    
    AUDITED METRICS:
    - pending_returns: COUNT rentals pending return (today + overdue)
    - customers_today: COUNT DISTINCT customers with rentals created today (unique clients)
    - occupancy_percent: Calculated over rentable inventory (excludes retired/lost/deleted)
    
    TIMEZONE: Uses Europe/Madrid for consistent date comparison
    """
    import pytz
    
    # Use Europe/Madrid timezone for consistent date handling
    madrid_tz = pytz.timezone('Europe/Madrid')
    today = datetime.now(madrid_tz).strftime("%Y-%m-%d")
    start = f"{today}T00:00:00"
    end = f"{today}T23:59:59"
    
    # Today's rentals count (new contracts) - Multi-tenant: Filter by store
    today_rentals = await db.rentals.count_documents({
        **current_user.get_store_filter(),
        "created_at": {"$gte": start, "$lte": end}
    })
    
    # ========== UNIFIED REVENUE CALCULATION (Single Source of Truth) ==========
    # Revenue today = Sum of all cash movements from today's active session
    # This includes: new rentals + adjustments (extensions/reductions) - refunds
    
    active_session = await db.cash_sessions.find_one({**current_user.get_store_filter(), **{"date": today, "status": "open"}})
    
    if active_session:
        # Use MongoDB aggregation to calculate total revenue from cash movements
        # EXCLUDE unpaid methods: pending
        UNPAID_METHODS = ["pending"]
        
        revenue_pipeline = [
            {"$match": {
                "session_id": active_session["id"],
                "payment_method": {"$nin": UNPAID_METHODS}  # Exclude unpaid methods
            }},
            {"$group": {
                "_id": "$movement_type",
                "total": {"$sum": "$amount"}
            }}
        ]
        revenue_results = await db.cash_movements.aggregate(revenue_pipeline).to_list(10)
        
        total_income = 0
        total_refunds = 0
        
        for r in revenue_results:
            if r["_id"] == "income":
                total_income = r["total"]
            elif r["_id"] == "refund":
                total_refunds = r["total"]
        
        # Net revenue = income - refunds (same formula as cash register balance)
        today_revenue = total_income - total_refunds
        
        # Calculate UNPAID amount separately for display - Multi-tenant: Filter by store
        unpaid_rentals = await db.rentals.find({
            **current_user.get_store_filter(),
            "created_at": {"$gte": start, "$lte": end},
            "payment_method": {"$in": UNPAID_METHODS}
        }, {"_id": 0, "total_amount": 1}).to_list(1000)
        unpaid_amount = sum(r.get("total_amount", 0) for r in unpaid_rentals)
    else:
        # No active session - fallback to rentals created today
        # Also exclude unpaid methods here - Multi-tenant: Filter by store
        UNPAID_METHODS = ["pending"]
        rentals = await db.rentals.find({
            **current_user.get_store_filter(),
            "created_at": {"$gte": start, "$lte": end},
            "payment_method": {"$nin": UNPAID_METHODS}
        }, {"_id": 0, "paid_amount": 1}).to_list(10000)
        today_revenue = sum(r.get("paid_amount", 0) for r in rentals)
        unpaid_amount = 0
    
    # ========== PENDING RETURNS (HOY + ATRASADAS) ==========
    # NEW LOGIC: Count ALL pending returns (today + overdue)
    # - Returns DUE TODAY: end_date = today
    # - Returns OVERDUE: end_date < today
    # - Only rentals with status: active, partial (exclude finalized, returned, cancelled)
    # - Count rentals (not items) that have at least 1 unreturned item
    # This MUST match the count in "Devoluciones" page
    # Multi-tenant: Filter by store
    
    # Find all active/partial rentals with end_date <= today
    # end_date may be stored as "YYYY-MM-DD" or "YYYY-MM-DDT00:00:00Z" - use next_day to cover both
    import pytz as _pytz
    _madrid = _pytz.timezone('Europe/Madrid')
    _tomorrow = (datetime.now(_madrid) + timedelta(days=1)).strftime("%Y-%m-%d")
    rentals_pending_return = await db.rentals.find(
        {
            **current_user.get_store_filter(),
            "status": {"$in": ["active", "partial"]},
            "end_date": {"$lt": _tomorrow}  # Today OR overdue (handles both date-only and datetime strings)
        },
        {"_id": 0, "id": 1, "items": 1, "end_date": 1}
    ).to_list(1000)
    
    # Count rentals that have at least 1 unreturned item
    pending_returns_count = 0
    for rental in rentals_pending_return:
        has_pending_item = False
        for item in rental.get("items", []):
            if not item.get("returned", False):
                has_pending_item = True
                break
        
        if has_pending_item:
            pending_returns_count += 1
    
    # ========== CUSTOMERS TODAY (COUNT DISTINCT customer_id) ==========
    # Count unique customers who had a rental created today
    # This prevents counting the same customer multiple times if they rented multiple times
    # Also excludes cancelled/deleted rentals - Multi-tenant: Filter by store
    customers_pipeline = [
        {
            "$match": {
                **current_user.get_store_filter(),
                "created_at": {"$gte": start, "$lte": end},
                "status": {"$nin": ["cancelled", "deleted"]}  # Exclude cancelled/deleted
            }
        },
        {
            "$group": {
                "_id": "$customer_id"  # Group by unique customer_id
            }
        },
        {
            "$count": "unique_customers"
        }
    ]
    customers_result = await db.rentals.aggregate(customers_pipeline).to_list(1)
    customers_today = customers_result[0]["unique_customers"] if customers_result else 0
    
    # Active rentals - Multi-tenant: Filter by store
    active_rentals = await db.rentals.count_documents({**current_user.get_store_filter(), "status": {"$in": ["active", "partial"]}})
    
    # Separate count for overdue returns (for dashboard alerts)
    # Multi-tenant: Filter by store
    overdue_returns = 0
    rentals_due_today = []
    
    for rental in rentals_pending_return:
        end_date = rental.get("end_date", "").split("T")[0]  # Remove timestamp if present
        has_pending_item = False
        for item in rental.get("items", []):
            if not item.get("returned", False):
                has_pending_item = True
                break
        
        if has_pending_item:
            # DEBUG: Log the comparison
            # print(f"DEBUG: end_date={end_date}, today={today}, comparison={end_date < today}")
            if end_date < today:  # Only overdue (not today)
                overdue_returns += 1
            elif end_date == today:
                rentals_due_today.append(rental)
    
    # Inventory stats (now with proper occupancy calculation)
    inventory = await get_inventory_stats(current_user)
    
    return {
        "today_rentals": today_rentals,
        "revenue_today": today_revenue,  # Unified with cash register - EXCLUDES unpaid
        "unpaid_amount": unpaid_amount,  # NEW: Separate tracking of unpaid (pending + reservations)
        "pending_returns": pending_returns_count,  # TOTAL pending returns (today + overdue)
        "customers_today": customers_today,  # COUNT DISTINCT customers served today
        "active_rentals": active_rentals,
        "overdue_returns": overdue_returns,  # Only overdue (for alerts)
        "inventory": inventory
    }

# ==================== GLOBAL LOOKUP / REVERSE SEARCH ====================

@router.get("/lookup/{code}")
async def global_lookup(code: str, current_user: CurrentUser = Depends(get_current_user)):
    """
    GLOBAL REVERSE LOOKUP - Scan-to-Action
    
    Searches for a code (item barcode/internal_code or customer name) and returns:
    - If it's an item currently rented: returns the rental info + customer + item details
    - If it's a customer name: returns matching customers with their active rentals
    
    This enables the "scan the ski and get the customer" workflow.
    """
    code_upper = code.strip().upper()
    code_lower = code.strip().lower()
    
    results = {
        "found": False,
        "type": None,  # "rented_item", "available_item", "customer", "multiple_customers"
        "rental": None,
        "customer": None,
        "item": None,
        "customers": [],
        "message": ""
    }
    
    # STEP 1: Check if it's an item barcode/internal_code
    # Search in items collection
    item = await db.items.find_one({
        "$or": [
            {"barcode": {"$regex": f"^{code}$", "$options": "i"}},
            {"internal_code": {"$regex": f"^{code}$", "$options": "i"}}
        ]
    }, {"_id": 0})
    
    if item:
        # Found an item - check if it's currently rented
        if item.get("status") == "rented":
            # Find the active rental that contains this item
            rental = await db.rentals.find_one({
                "status": {"$in": ["active", "partial"]},
                "$or": [
                    {"items.barcode": {"$regex": f"^{code}$", "$options": "i"}},
                    {"items.internal_code": {"$regex": f"^{code}$", "$options": "i"}}
                ]
            }, {"_id": 0})
            
            if rental:
                # Find the specific item in the rental
                rented_item = None
                for ri in rental.get("items", []):
                    if not ri.get("returned"):
                        ri_barcode = (ri.get("barcode") or "").upper()
                        ri_internal = (ri.get("internal_code") or "").upper()
                        if ri_barcode == code_upper or ri_internal == code_upper:
                            rented_item = ri
                            break
                
                # Get customer details
                customer = None
                if rental.get("customer_id"):
                    customer = await db.customers.find_one(
                        {"id": rental["customer_id"]}, 
                        {"_id": 0}
                    )
                
                # Calculate days remaining
                try:
                    end_date = datetime.strptime(rental.get("end_date", "")[:10], "%Y-%m-%d")
                    today = datetime.now()
                    days_remaining = max(0, (end_date - today).days + 1)
                except:
                    days_remaining = rental.get("days", 0)
                
                results["found"] = True
                results["type"] = "rented_item"
                results["rental"] = {
                    "id": rental["id"],
                    "customer_name": rental.get("customer_name"),
                    "customer_dni": rental.get("customer_dni"),
                    "customer_phone": rental.get("customer_phone"),
                    "start_date": rental.get("start_date"),
                    "end_date": rental.get("end_date"),
                    "days": rental.get("days"),
                    "days_remaining": days_remaining,
                    "total_amount": rental.get("total_amount"),
                    "pending_amount": rental.get("pending_amount", 0),
                    "items": [i for i in rental.get("items", []) if not i.get("returned")],
                    "item_count": len([i for i in rental.get("items", []) if not i.get("returned")])
                }
                results["customer"] = customer
                results["item"] = {
                    "id": item.get("id"),
                    "barcode": item.get("barcode"),
                    "internal_code": item.get("internal_code"),
                    "item_type": item.get("item_type"),
                    "brand": item.get("brand"),
                    "model": item.get("model"),
                    "size": item.get("size"),
                    "category": item.get("category", "STANDARD"),
                    "rental_item_data": rented_item
                }
                results["message"] = f"Artículo alquilado por {rental.get('customer_name')}"
                return results
        
        # Item exists but is not rented
        results["found"] = True
        results["type"] = "available_item"
        results["item"] = {
            "id": item.get("id"),
            "barcode": item.get("barcode"),
            "internal_code": item.get("internal_code"),
            "item_type": item.get("item_type"),
            "brand": item.get("brand"),
            "model": item.get("model"),
            "size": item.get("size"),
            "status": item.get("status"),
            "category": item.get("category", "STANDARD")
        }
        results["message"] = f"Artículo disponible ({item.get('status')})"
        return results
    
    # STEP 2: Check if it's a customer name/DNI search
    customers = await db.customers.find({
        "$or": [
            {"name": {"$regex": code, "$options": "i"}},
            {"dni": {"$regex": f"^{code}$", "$options": "i"}}
        ]
    }, {"_id": 0}).to_list(10)
    
    if customers:
        # Find active rentals for these customers
        customers_with_rentals = []
        
        for customer in customers:
            # Check for active rentals
            active_rental = await db.rentals.find_one({
                "status": {"$in": ["active", "partial"]},
                "$or": [
                    {"customer_id": customer.get("id")},
                    {"customer_dni": {"$regex": f"^{customer.get('dni')}$", "$options": "i"}}
                ]
            }, {"_id": 0})
            
            if active_rental:
                # Calculate days remaining
                try:
                    end_date = datetime.strptime(active_rental.get("end_date", "")[:10], "%Y-%m-%d")
                    today = datetime.now()
                    days_remaining = max(0, (end_date - today).days + 1)
                except:
                    days_remaining = active_rental.get("days", 0)
                
                customers_with_rentals.append({
                    "customer": customer,
                    "rental": {
                        "id": active_rental["id"],
                        "customer_name": active_rental.get("customer_name"),
                        "customer_dni": active_rental.get("customer_dni"),
                        "start_date": active_rental.get("start_date"),
                        "end_date": active_rental.get("end_date"),
                        "days": active_rental.get("days"),
                        "days_remaining": days_remaining,
                        "total_amount": active_rental.get("total_amount"),
                        "pending_amount": active_rental.get("pending_amount", 0),
                        "items": [i for i in active_rental.get("items", []) if not i.get("returned")],
                        "item_count": len([i for i in active_rental.get("items", []) if not i.get("returned")])
                    }
                })
        
        if len(customers_with_rentals) == 1:
            # Single customer with active rental
            results["found"] = True
            results["type"] = "customer"
            results["customer"] = customers_with_rentals[0]["customer"]
            results["rental"] = customers_with_rentals[0]["rental"]
            results["message"] = f"Cliente encontrado: {customers_with_rentals[0]['customer'].get('name')}"
        elif len(customers_with_rentals) > 1:
            # Multiple customers found
            results["found"] = True
            results["type"] = "multiple_customers"
            results["customers"] = customers_with_rentals
            results["message"] = f"{len(customers_with_rentals)} clientes encontrados con alquileres activos"
        else:
            # Customers found but no active rentals
            results["found"] = True
            results["type"] = "customer_no_rental"
            results["customers"] = [{"customer": c, "rental": None} for c in customers]
            results["message"] = f"{len(customers)} cliente(s) encontrado(s) sin alquileres activos"
        
        return results
    
    # Nothing found
    results["message"] = f"No se encontró ningún artículo ni cliente con '{code}'"
    return results


# ==================== DASHBOARD ROUTES ====================

@router.get("/dashboard")
async def get_dashboard(current_user: CurrentUser = Depends(get_current_user)):
    stats = await get_stats(current_user)
    
    # Recent activity
    recent_rentals = await db.rentals.find({**current_user.get_store_filter(), }, {"_id": 0}).sort("created_at", -1).to_list(10)
    
    # Occupancy by Category (Gama) - EXCLUDING retired/deleted/lost items
    # Only count rentable items: available, rented, maintenance
    # Multi-tenant: Filter by store
    category_stats = await db.items.aggregate([
        {
            "$match": {
                **current_user.get_store_filter(),
                "status": {"$in": ["available", "rented", "maintenance"]}  # Exclude retired/deleted/lost
            }
        },
        {
            "$group": {
                "_id": {
                    "category": {"$ifNull": ["$category", "MEDIA"]},
                    "status": "$status"
                },
                "count": {"$sum": 1}
            }
        }
    ]).to_list(50)
    
    # Process category stats for occupancy calculation
    occupancy_by_category = {
        "SUPERIOR": {"total": 0, "rented": 0, "maintenance": 0, "available": 0, "percentage": 0},
        "ALTA": {"total": 0, "rented": 0, "maintenance": 0, "available": 0, "percentage": 0},
        "MEDIA": {"total": 0, "rented": 0, "maintenance": 0, "available": 0, "percentage": 0}
    }
    
    for stat in category_stats:
        category = stat["_id"].get("category", "MEDIA")
        status = stat["_id"].get("status", "available")
        count = stat["count"]
        
        if category in occupancy_by_category:
            occupancy_by_category[category]["total"] += count
            if status == "rented":
                occupancy_by_category[category]["rented"] += count
            elif status == "maintenance":
                occupancy_by_category[category]["maintenance"] += count
            elif status == "available":
                occupancy_by_category[category]["available"] += count
    
    # Calculate percentages (rented / rentable_total * 100)
    for category in occupancy_by_category:
        total = occupancy_by_category[category]["total"]
        rented = occupancy_by_category[category]["rented"]
        if total > 0:
            occupancy_by_category[category]["percentage"] = round((rented / total) * 100, 1)
    
    # Maintenance Alerts (grouped by category and item type)
    # Multi-tenant: Filter by store
    maintenance_items = await db.items.aggregate([
        {
            "$match": {
                **current_user.get_store_filter(),
                "$expr": {
                    "$and": [
                        {"$gt": ["$maintenance_interval", 0]},
                        {"$gte": ["$days_used", "$maintenance_interval"]}
                    ]
                },
                "status": {"$in": ["available", "rented"]}
            }
        },
        {
            "$addFields": {
                "category": {"$ifNull": ["$category", "MEDIA"]}
            }
        },
        {
            "$group": {
                "_id": {
                    "category": "$category",
                    "item_type": "$item_type"
                },
                "count": {"$sum": 1},
                "items": {
                    "$push": {
                        "id": "$id",
                        "barcode": "$barcode",
                        "brand": "$brand",
                        "model": "$model",
                        "days_used": "$days_used",
                        "maintenance_interval": "$maintenance_interval"
                    }
                }
            }
        }
    ]).to_list(50)
    
    # Build maintenance alerts
    maintenance_alerts = []
    for group in maintenance_items:
        category = group["_id"].get("category", "MEDIA")
        item_type = group["_id"].get("item_type", "unknown")
        count = group["count"]
        
        # Determine service type based on item type
        service_type = "mantenimiento general"
        if item_type in ["ski", "snowboard"]:
            service_type = "encerado"
        elif item_type == "boots":
            service_type = "revisión"
        
        maintenance_alerts.append({
            "type": "maintenance",
            "category": category,
            "item_type": item_type,
            "count": count,
            "service_type": service_type,
            "message": f"{count} {item_type} (Gama {category}) requieren {service_type}",
            "severity": "warning",
            "items": group["items"]
        })
    
    # Alerts
    alerts = maintenance_alerts
    
    # Overdue rentals - Multi-tenant: Filter by store
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    overdue_rentals = await db.rentals.find(
        {**current_user.get_store_filter(), "status": {"$in": ["active", "partial"]}, "end_date": {"$lt": today}},
        {"_id": 0}
    ).to_list(10)
    for rental in overdue_rentals:
        alerts.append({
            "type": "overdue",
            "message": f"Alquiler vencido: {rental['customer_name']} - {rental['end_date']}",
            "severity": "critical"
        })
    
    return {
        "stats": stats,
        "occupancy_by_category": occupancy_by_category,
        "recent_activity": recent_rentals[:5],
        "alerts": alerts
    }

@router.get("/dashboard/returns-control")
async def get_returns_control(current_user: CurrentUser = Depends(get_current_user)):
    """
    Get pending returns by item type for today - the 'control tower' for end of day
    Multi-tenant: Filters by store_id
    """
    today = datetime.now(timezone.utc)
    today_str = today.strftime("%Y-%m-%d")
    # tomorrow_str to handle end_date stored as "YYYY-MM-DD" OR "YYYY-MM-DDT00:00:00Z"
    tomorrow_str = (today + timedelta(days=1)).strftime("%Y-%m-%d")
    
    # Get all rentals that should return today and are not yet returned - Multi-tenant: Filter by store
    pending_returns = await db.rentals.find({
        **current_user.get_store_filter(),
        "end_date": {"$gte": today_str, "$lt": tomorrow_str},
        "status": {"$in": ["active", "pending", "partial"]}
    }, {"_id": 0}).to_list(10000)
    
    # Get item details for all items in pending returns
    item_ids = []
    for rental in pending_returns:
        for item in rental.get("items", []):
            item_ids.append(item.get("item_id"))
    
    items_data = {}
    if item_ids:
        # Multi-tenant: Filter items by store
        items_cursor = await db.items.find(
            {**current_user.get_store_filter(), "id": {"$in": item_ids}},
            {"_id": 0, "id": 1, "item_type": 1, "brand": 1, "model": 1, "internal_code": 1}
        ).to_list(10000)
        for item in items_cursor:
            items_data[item["id"]] = item
    
    # Get all item types (dynamic categories) - Multi-tenant: Filter by store
    item_types = await db.item_types.find(current_user.get_store_filter(), {"_id": 0}).to_list(5000)
    type_labels = {t["value"]: t["label"] for t in item_types}
    
    # Count by item type
    counts_by_type = {}
    details_by_type = {}
    
    for rental in pending_returns:
        for item in rental.get("items", []):
            item_id = item.get("item_id")
            item_info = items_data.get(item_id, {})
            item_type = item_info.get("item_type", "unknown")
            
            if item_type not in counts_by_type:
                counts_by_type[item_type] = 0
                details_by_type[item_type] = []
            
            counts_by_type[item_type] += 1
            details_by_type[item_type].append({
                "rental_id": rental.get("id"),
                "customer_name": rental.get("customer_name"),
                "internal_code": item_info.get("internal_code", "-"),
                "brand": item_info.get("brand", "-"),
                "model": item_info.get("model", "-")
            })
    
    # Build response with label names
    pending_by_category = []
    for item_type, count in sorted(counts_by_type.items(), key=lambda x: -x[1]):
        label = type_labels.get(item_type, item_type.capitalize())
        pending_by_category.append({
            "item_type": item_type,
            "label": label,
            "count": count,
            "details": details_by_type.get(item_type, [])[:5]  # Limit details to 5
        })
    
    # Calculate total
    total_pending = sum(counts_by_type.values())
    
    # Get store closing hour (default 20:00)
    closing_hour = 20
    current_hour = today.hour
    is_past_closing = current_hour >= closing_hour
    
    return {
        "date": today_str,
        "total_pending": total_pending,
        "pending_by_category": pending_by_category,
        "is_past_closing": is_past_closing,
        "closing_hour": closing_hour,
        "current_hour": current_hour
    }

@router.get("/dashboard/analytics")
async def get_dashboard_analytics(
    period: Optional[str] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    current_user: CurrentUser = Depends(get_current_user)
):
    """
    Get advanced analytics for dashboard:
    - Weekly availability calendar
    - Top rented items
    - Top revenue items
    - Stale stock
    
    Supports both predefined periods (today/week/month) and custom date ranges
    """
    today = datetime.now(timezone.utc)
    today_str = today.strftime("%Y-%m-%d")
    
    # Calculate date range based on parameters
    if start_date and end_date:
        # Custom date range mode
        analysis_start = start_date
        analysis_end = end_date
    elif period == "today":
        analysis_start = today_str
        analysis_end = today_str
    elif period == "week":
        analysis_start = today_str
        analysis_end = (today + timedelta(days=6)).strftime("%Y-%m-%d")
    else:  # month or default
        analysis_start = today.replace(day=1).strftime("%Y-%m-%d")
        analysis_end = (today.replace(day=28) + timedelta(days=4)).replace(day=1).strftime("%Y-%m-%d")
    
    # ============ WEEKLY AVAILABILITY CALENDAR ============
    weekly_calendar = []
    
    # Get all items by category - Multi-tenant: Filter by store
    all_items = await db.items.find(
        {**current_user.get_store_filter(), "status": {"$in": ["available", "rented"]}},
        {"_id": 0, "id": 1, "category": 1, "status": 1}
    ).to_list(1000)
    
    # Count total by category
    totals_by_cat = {"SUPERIOR": 0, "ALTA": 0, "MEDIA": 0}
    for item in all_items:
        cat = item.get("category", "MEDIA")
        if cat in totals_by_cat:
            totals_by_cat[cat] += 1
    
    # Get active rentals - Multi-tenant: Filter by store
    active_rentals = await db.rentals.find(
        {**current_user.get_store_filter(), "status": {"$in": ["active", "partial"]}},
        {"_id": 0, "items": 1, "start_date": 1, "end_date": 1}
    ).to_list(10000)
    
    # Build 7-day calendar
    for day_offset in range(7):
        target_date = today + timedelta(days=day_offset)
        target_str = target_date.strftime("%Y-%m-%d")
        day_name = target_date.strftime("%a")
        day_num = target_date.day
        
        # Count rented items by category for this day
        rented_by_cat = {"SUPERIOR": 0, "ALTA": 0, "MEDIA": 0}
        deliveries = 0
        returns = 0
        
        for rental in active_rentals:
            rental_start = rental.get("start_date", "")[:10]
            rental_end = rental.get("end_date", "")[:10]
            
            # Check if rental is active on this day
            if rental_start <= target_str <= rental_end:
                for item in rental.get("items", []):
                    cat = item.get("category", "MEDIA")
                    if cat in rented_by_cat:
                        rented_by_cat[cat] += 1
            
            # Count deliveries (start date)
            if rental_start == target_str:
                deliveries += 1
            
            # Count returns (end date)
            if rental_end == target_str:
                returns += 1
        
        # Calculate availability percentages
        day_categories = {}
        for cat in ["SUPERIOR", "ALTA", "MEDIA"]:
            total = totals_by_cat[cat]
            rented = rented_by_cat[cat]
            available = total - rented
            percentage = round((available / total * 100), 1) if total > 0 else 100
            
            # Determine status color
            if percentage >= 50:
                status = "high"  # Green
            elif percentage >= 20:
                status = "medium"  # Yellow
            else:
                status = "low"  # Red
            
            day_categories[cat] = {
                "total": total,
                "rented": rented,
                "available": available,
                "percentage": percentage,
                "status": status
            }
        
        weekly_calendar.append({
            "date": target_str,
            "day_name": day_name,
            "day_num": day_num,
            "is_today": day_offset == 0,
            "categories": day_categories,
            "deliveries": deliveries,
            "returns": returns
        })
    
    # ============ TOP RENTED ITEMS ============
    # Get rental counts based on analysis period - Multi-tenant: Filter by store
    rental_item_counts = {}
    rentals_for_stats = await db.rentals.find(
        {**current_user.get_store_filter(), "created_at": {"$gte": analysis_start, "$lte": analysis_end}},
        {"_id": 0, "items": 1, "total_amount": 1, "days": 1}
    ).to_list(10000)
    
    for rental in rentals_for_stats:
        items = rental.get("items", [])
        total = rental.get("total_amount", 0)
        per_item_revenue = total / len(items) if items else 0
        
        for item in items:
            barcode = item.get("barcode", "")
            if barcode:
                if barcode not in rental_item_counts:
                    rental_item_counts[barcode] = {
                        "barcode": barcode,
                        "brand": item.get("brand", ""),
                        "model": item.get("model", ""),
                        "item_type": item.get("item_type", ""),
                        "size": item.get("size", ""),
                        "category": item.get("category", "STANDARD"),
                        "rental_count": 0,
                        "total_revenue": 0
                    }
                rental_item_counts[barcode]["rental_count"] += 1
                rental_item_counts[barcode]["total_revenue"] += per_item_revenue
    
    # Sort for top rented
    all_items_stats = list(rental_item_counts.values())
    top_rented = sorted(all_items_stats, key=lambda x: x["rental_count"], reverse=True)[:5]
    top_revenue = sorted(all_items_stats, key=lambda x: x["total_revenue"], reverse=True)[:5]
    
    # ============ STALE STOCK ============
    # Items not rented recently
    all_item_barcodes = set(item.get("barcode") for item in all_items if item.get("status") == "available")
    recently_rented_barcodes = set(rental_item_counts.keys())
    stale_barcodes = all_item_barcodes - recently_rented_barcodes
    
    stale_items = []
    if stale_barcodes:
        # Multi-tenant: Filter by store
        stale_item_data = await db.items.find(
            {**current_user.get_store_filter(), "barcode": {"$in": list(stale_barcodes)}, "status": "available"},
            {"_id": 0}
        ).to_list(10)
        
        for item in stale_item_data[:3]:
            # Calculate days idle based on custom period or default
            if start_date and end_date:
                # Custom range: approximate based on date difference
                days_idle = (datetime.strptime(analysis_end, "%Y-%m-%d") - datetime.strptime(analysis_start, "%Y-%m-%d")).days
            elif period == "month":
                days_idle = 30
            elif period == "week":
                days_idle = 7
            else:
                days_idle = 1
            
            stale_items.append({
                "barcode": item.get("barcode"),
                "brand": item.get("brand", ""),
                "model": item.get("model", ""),
                "item_type": item.get("item_type", ""),
                "size": item.get("size", ""),
                "category": item.get("category", "STANDARD"),
                "days_idle": days_idle
            })
    
    return {
        "weekly_calendar": weekly_calendar,
        "top_rented": top_rented,
        "top_revenue": top_revenue,
        "stale_stock": stale_items,
        "period": period,
        "date_range": {
            "start": analysis_start,
            "end": analysis_end
        }
    }

# ==================== HEALTH CHECK ====================

@router.get("/health")
async def health_check():
    return {"status": "healthy", "timestamp": datetime.now(timezone.utc).isoformat()}

@router.get("/")
async def root():
    return {"message": "AlpineFlow API v1.0"}

