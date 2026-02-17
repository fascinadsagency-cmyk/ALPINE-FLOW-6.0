from fastapi import APIRouter, HTTPException, Depends, Query
from database import db
from models import DailyReportResponse, RangeReportResponse, CommissionSummary
from helpers import financial_service
from multitenant import get_current_user, CurrentUser, require_admin
import logging
from datetime import datetime, timezone
from typing import Optional

router = APIRouter(prefix="/api")
logger = logging.getLogger(__name__)

@router.get("/reports/daily", response_model=DailyReportResponse)
async def get_daily_report(date: Optional[str] = None, current_user: CurrentUser = Depends(require_admin)):
    """
    Reporte diario usando el servicio financiero centralizado.
    GARANTIZA coincidencia con la vista de Caja.
    Solo accesible para ADMIN y SUPER_ADMIN.
    """
    if not date:
        date = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    
    start = f"{date}T00:00:00"
    end = f"{date}T23:59:59"
    
    # ===== USAR SERVICIO CENTRALIZADO (Single Source of Truth) =====
    financial_summary = await financial_service.get_financial_summary(
        date, date, store_filter=current_user.get_store_filter()
    )
    
    # Extraer totales por método de pago desde cash_movements
    cash_revenue = financial_summary["by_payment_method"]["cash"]["income"]
    card_revenue = financial_summary["by_payment_method"]["card"]["income"]
    
    # Para online y other, buscar en cash_movements con payment_method específico
    # Multi-tenant: Filter by store
    other_methods = await db.cash_movements.aggregate([
        {"$match": {
            **current_user.get_store_filter(),
            "created_at": {"$gte": start, "$lte": end},
            "movement_type": "income",
            "payment_method": {"$nin": ["cash", "card"]}
        }},
        {"$group": {
            "_id": "$payment_method",
            "total": {"$sum": "$amount"}
        }}
    ]).to_list(10)
    
    online_revenue = 0
    other_revenue = 0
    for m in other_methods:
        if m["_id"] in ["online", "pago_online"]:
            online_revenue += m["total"]
        else:
            other_revenue += m["total"]
    
    # Get rentals count for the day (operational data, not financial) - Multi-tenant: Filter by store
    rentals_count = await db.rentals.count_documents({
        **current_user.get_store_filter(),
        "created_at": {"$gte": start, "$lte": end}
    })
    
    # Get returns for the day - Multi-tenant: Filter by store
    returns_count = await db.rentals.count_documents({
        **current_user.get_store_filter(),
        "status": "returned",
        "actual_return_date": {"$gte": start, "$lte": end}
    })
    
    # Get active rentals - Multi-tenant: Filter by store
    active_rentals = await db.rentals.count_documents({**current_user.get_store_filter(), "status": {"$in": ["active", "partial"]}})
    
    # Get pending returns - Multi-tenant: Filter by store
    pending_returns = await db.rentals.find(
        {**current_user.get_store_filter(), "status": {"$in": ["active", "partial"]}},
        {"_id": 0}
    ).to_list(5000)
    
    pending_list = []
    for r in pending_returns:
        pending_items = [i for i in r.get("items", []) if not i.get("returned", False)]
        if pending_items:
            pending_list.append({
                "rental_id": r["id"],
                "customer_name": r.get("customer_name", ""),
                "customer_dni": r.get("customer_dni", ""),
                "end_date": r.get("end_date", ""),
                "pending_items": len(pending_items),
                "pending_amount": r.get("pending_amount", 0)
            })
    
    # Calculate inventory usage (percentage of items rented) - Multi-tenant: Filter by store
    total_items = await db.items.count_documents({**current_user.get_store_filter(), "status": {"$nin": ["deleted", "retired"]}})
    rented_items = await db.items.count_documents({**current_user.get_store_filter(), "status": "rented"})
    inventory_usage = (rented_items / total_items * 100) if total_items > 0 else 0
    
    total_revenue = cash_revenue + card_revenue + online_revenue + other_revenue
    
    return DailyReportResponse(
        date=date,
        total_revenue=total_revenue,
        cash_revenue=cash_revenue,
        card_revenue=card_revenue,
        online_revenue=online_revenue,
        other_revenue=other_revenue,
        new_rentals=rentals_count,
        returns=returns_count,
        active_rentals=active_rentals,
        pending_returns=pending_list,
        inventory_usage=round(inventory_usage, 1)
    )

@router.get("/reports/range", response_model=RangeReportResponse)
async def get_range_report(
    start_date: str,
    end_date: str,
    current_user: CurrentUser = Depends(require_admin)
):
    """
    Reporte por rango de fechas usando el servicio financiero centralizado.
    GARANTIZA coincidencia con la vista de Caja.
    Solo accesible para ADMIN y SUPER_ADMIN.
    
    Incluye:
    - Revenue breakdown by payment method (desde cash_movements)
    - Rentals and returns counts
    - External repairs revenue
    - Commission summary by provider
    - Pending returns
    """
    start_dt = f"{start_date}T00:00:00"
    end_dt = f"{end_date}T23:59:59"
    
    # ===== USAR SERVICIO CENTRALIZADO (Single Source of Truth) =====
    financial_summary = await financial_service.get_financial_summary(
        start_date, end_date, store_filter=current_user.get_store_filter()
    )
    
    # Extraer totales por método de pago desde cash_movements
    cash_revenue = financial_summary["by_payment_method"]["cash"]["income"]
    card_revenue = financial_summary["by_payment_method"]["card"]["income"]
    
    # Para online y other, buscar en cash_movements - Multi-tenant: Filter by store
    other_methods = await db.cash_movements.aggregate([
        {"$match": {
            **current_user.get_store_filter(),
            "created_at": {"$gte": start_dt, "$lte": end_dt},
            "movement_type": "income",
            "payment_method": {"$nin": ["cash", "card"]}
        }},
        {"$group": {
            "_id": "$payment_method",
            "total": {"$sum": "$amount"}
        }}
    ]).to_list(10)
    
    online_revenue = 0
    other_revenue = 0
    for m in other_methods:
        if m["_id"] in ["online", "pago_online"]:
            online_revenue += m["total"]
        else:
            other_revenue += m["total"]
    
    # Get rentals count in the range (operational data, not financial) - Multi-tenant: Filter by store
    rentals = await db.rentals.find({
        **current_user.get_store_filter(),
        "created_at": {"$gte": start_dt, "$lte": end_dt}
    }, {"_id": 0, "id": 1, "customer_id": 1, "paid_amount": 1}).to_list(5000)
    
    # Get returns in the range - Multi-tenant: Filter by store
    returns_count = await db.rentals.count_documents({
        **current_user.get_store_filter(),
        "status": "returned",
        "actual_return_date": {"$gte": start_dt, "$lte": end_dt}
    })
    
    # Get external repairs revenue (ya está en cash_movements pero también lo mostramos)
    repairs_revenue = financial_summary["by_category"].get("external_repair", {}).get("total", 0)
    
    # Calculate commissions by provider - Multi-tenant: Filter by store
    sources = await db.sources.find(current_user.get_store_filter(), {"_id": 0}).to_list(5000)
    commissions_list = []
    
    for source in sources:
        if source.get("commission_percent", 0) > 0:
            # Get customers from this source - Multi-tenant: Filter by store
            source_customers = await db.customers.find(
                {**current_user.get_store_filter(), "source_id": source["id"]},
                {"_id": 0, "id": 1}
            ).to_list(1000)
            
            customer_ids = [c["id"] for c in source_customers]
            
            if customer_ids:
                # Get rentals from these customers in the date range - Multi-tenant: Filter by store
                source_rentals = await db.rentals.find({
                    **current_user.get_store_filter(),
                    "customer_id": {"$in": customer_ids},
                    "created_at": {"$gte": start_dt, "$lte": end_dt}
                }, {"_id": 0, "paid_amount": 1}).to_list(1000)
                
                revenue_generated = sum(r.get("paid_amount", 0) for r in source_rentals)
                
                if revenue_generated > 0:
                    commission_amount = revenue_generated * (source.get("commission_percent", 0) / 100)
                    
                    commissions_list.append(CommissionSummary(
                        provider_name=source["name"],
                        provider_id=source["id"],
                        commission_percent=source.get("commission_percent", 0),
                        customer_count=len(customer_ids),
                        revenue_generated=revenue_generated,
                        commission_amount=commission_amount
                    ))
    
    # Get pending returns (all active/partial rentals) - Multi-tenant: Filter by store
    pending_returns = await db.rentals.find(
        {**current_user.get_store_filter(), "status": {"$in": ["active", "partial"]}},
        {"_id": 0}
    ).to_list(200)
    
    pending_list = []
    for r in pending_returns:
        pending_items = [i for i in r.get("items", []) if not i.get("returned", False)]
        if pending_items:
            pending_list.append({
                "rental_id": r["id"],
                "customer_name": r.get("customer_name", ""),
                "customer_dni": r.get("customer_dni", ""),
                "end_date": r.get("end_date", ""),
                "pending_items": len(pending_items),
                "pending_amount": r.get("pending_amount", 0)
            })
    
    total_revenue = cash_revenue + card_revenue + online_revenue + other_revenue + repairs_revenue
    
    return RangeReportResponse(
        start_date=start_date,
        end_date=end_date,
        total_revenue=total_revenue,
        cash_revenue=cash_revenue,
        card_revenue=card_revenue,
        online_revenue=online_revenue,
        other_revenue=other_revenue,
        repairs_revenue=repairs_revenue,
        new_rentals=len(rentals),
        returns=returns_count,
        pending_returns=pending_list,
        commissions=commissions_list
    )

@router.get("/reports/reconciliation")
async def get_reconciliation_report(
    start_date: str,
    end_date: str,
    current_user: CurrentUser = Depends(require_admin)
):
    """
    Endpoint de reconciliación para depurar discrepancias entre Caja y Reportes.
    Solo accesible para ADMIN y SUPER_ADMIN.
    
    Compara:
    1. Totales de cash_movements (fuente de verdad)
    2. Totales de rentals.paid_amount (referencia)
    3. Identifica transacciones huérfanas en ambas direcciones
    
    Uso: Cuando los totales de Caja no coinciden con los de Reportes
    """
    return await financial_service.get_reconciliation_data(
        start_date, end_date, store_filter=current_user.get_store_filter()
    )

@router.get("/reports/financial-summary")
async def get_unified_financial_summary(
    start_date: str,
    end_date: str,
    include_manual: bool = True,
    include_deposits: bool = True,
    current_user: CurrentUser = Depends(require_admin)
):
    """
    Resumen financiero unificado usando el servicio centralizado.
    Solo accesible para ADMIN y SUPER_ADMIN.
    
    Este endpoint GARANTIZA que los totales coincidan con la vista de Caja.
    
    Args:
        start_date: Fecha inicio (YYYY-MM-DD)
        end_date: Fecha fin (YYYY-MM-DD)
        include_manual: Incluir movimientos manuales de caja (default: True)
        include_deposits: Incluir fianzas (default: True)
    """
    return await financial_service.get_financial_summary(
        start_date, 
        end_date,
        include_manual_movements=include_manual,
        include_deposits=include_deposits,
        store_filter=current_user.get_store_filter()  # Multi-tenant: Add store filter
    )

