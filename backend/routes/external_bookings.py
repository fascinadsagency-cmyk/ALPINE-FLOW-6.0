# -*- coding: utf-8 -*-
"""
External Bookings - Universal REST API for online reservations.
Platform-agnostic endpoint compatible with any web builder, CMS, or automation tool.
(Wix, Squarespace, Webflow, WordPress, Shopify, custom code, Zapier, Make, n8n, etc.)
"""
from fastapi import APIRouter, HTTPException, Depends, Header, Query
from database import db
from multitenant import get_current_user, CurrentUser, require_admin
from pydantic import BaseModel
from typing import Optional, List
import uuid
import hashlib
import secrets
import logging
from datetime import datetime, timezone

router = APIRouter(prefix="/api")
logger = logging.getLogger(__name__)


# ─── Pydantic Models ──────────────────────────────────────────────────────────

class ApiKeyCreate(BaseModel):
    name: str  # e.g. "WooCommerce Production"


class ExternalBookingPayload(BaseModel):
    """
    Universal booking payload - platform agnostic.
    All fields use standard naming for maximum compatibility.
    """
    # Required fields
    customer_name: str                # Full name of the customer
    start_date: str                   # ISO date "YYYY-MM-DD"
    end_date: str                     # ISO date "YYYY-MM-DD"
    items: List[str]                  # Categories/products requested, e.g. ["Adult Ski Pack", "Child Helmet"]
    
    # Optional fields
    reference: Optional[str] = None   # External order/booking ID (e.g. "#ORD-1234", "WC-5678")
    customer_email: Optional[str] = None
    customer_phone: Optional[str] = None
    customer_id_number: Optional[str] = None  # DNI, passport, etc.
    notes: Optional[str] = None
    
    # Legacy field aliases (for backwards compatibility)
    localizador: Optional[str] = None  # Alias for reference
    client_name: Optional[str] = None  # Alias for customer_name
    client_email: Optional[str] = None # Alias for customer_email
    client_phone: Optional[str] = None # Alias for customer_phone
    client_dni: Optional[str] = None   # Alias for customer_id_number
    categories: Optional[List[str]] = None  # Alias for items


class FulfillBookingRequest(BaseModel):
    rental_id: str


# ─── API Key Helpers ──────────────────────────────────────────────────────────

def _hash_key(raw_key: str) -> str:
    return hashlib.sha256(raw_key.encode()).hexdigest()


def _generate_raw_key() -> str:
    token = secrets.token_urlsafe(32)
    return f"sk_live_{token}"


async def _validate_api_key(authorization: Optional[str], store_id: int = None):
    """Validate Bearer API key and return the matching api_key document."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Cabecera Authorization requerida: Bearer <API_KEY>")
    raw_key = authorization.removeprefix("Bearer ").strip()
    key_hash = _hash_key(raw_key)
    query = {"key_hash": key_hash, "active": True}
    if store_id is not None:
        query["store_id"] = store_id
    key_doc = await db.api_keys.find_one(query, {"_id": 0})
    if not key_doc:
        raise HTTPException(status_code=401, detail="API Key inválida o revocada")
    # Update last_used_at (fire-and-forget)
    await db.api_keys.update_one(
        {"id": key_doc["id"]},
        {"$set": {"last_used_at": datetime.now(timezone.utc).isoformat()}}
    )
    return key_doc


# ─── API Key Management (protected - requires JWT + admin) ───────────────────

@router.get("/api-keys")
async def list_api_keys(current_user: CurrentUser = Depends(get_current_user)):
    """List all API keys for the current store (never returns the raw key)."""
    keys = await db.api_keys.find(
        {**current_user.get_store_filter(), "active": True},
        {"_id": 0, "key_hash": 0}   # never expose hash
    ).to_list(100)
    return keys


@router.post("/api-keys")
async def create_api_key(
    body: ApiKeyCreate,
    current_user: CurrentUser = Depends(get_current_user)
):
    """Generate a new API key. Returns the raw key ONCE — store it securely."""
    raw_key = _generate_raw_key()
    key_doc = {
        "id": str(uuid.uuid4()),
        "store_id": current_user.store_id,
        "name": body.name.strip(),
        "key_prefix": raw_key[:16] + "...",   # visible identifier only
        "key_hash": _hash_key(raw_key),
        "active": True,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "last_used_at": None,
    }
    await db.api_keys.insert_one(key_doc)
    logger.info(f"[API_KEY] New key created for store {current_user.store_id}: {key_doc['key_prefix']}")
    return {
        "id": key_doc["id"],
        "name": key_doc["name"],
        "key_prefix": key_doc["key_prefix"],
        "raw_key": raw_key,          # shown ONCE to the user
        "created_at": key_doc["created_at"],
    }


@router.delete("/api-keys/{key_id}")
async def revoke_api_key(
    key_id: str,
    current_user: CurrentUser = Depends(get_current_user)
):
    """Revoke (soft-delete) an API key."""
    result = await db.api_keys.update_one(
        {**current_user.get_store_filter(), "id": key_id},
        {"$set": {"active": False}}
    )
    if result.matched_count == 0:
        raise HTTPException(status_code=404, detail="API Key no encontrada")
    return {"ok": True}


# ─── Public Inbound API (no JWT, uses Bearer API key) ────────────────────────

@router.post("/v1/external-bookings")
async def receive_external_booking(
    payload: ExternalBookingPayload,
    authorization: Optional[str] = Header(None)
):
    """
    Universal REST API endpoint for receiving online bookings.
    
    Compatible with any platform: Wix, Squarespace, Webflow, WordPress,
    Shopify, WooCommerce, custom websites, Zapier, Make, n8n, etc.
    
    Headers required:
    - Authorization: Bearer <API_KEY>
    - Content-Type: application/json
    
    Creates a booking in status=online_pending.
    DOES NOT touch inventory or block stock until fulfilled in-store.
    """
    key_doc = await _validate_api_key(authorization)
    store_id = key_doc["store_id"]

    # Validate the store is active
    store = await db.stores.find_one({"store_id": store_id}, {"_id": 0, "status": 1})
    if not store or store.get("status") != "active":
        raise HTTPException(status_code=403, detail="Tienda no activa")
    
    # Resolve fields with legacy aliases
    customer_name = payload.customer_name or payload.client_name
    if not customer_name:
        raise HTTPException(status_code=422, detail="customer_name es obligatorio")
    
    customer_email = payload.customer_email or payload.client_email or ""
    customer_phone = payload.customer_phone or payload.client_phone or ""
    customer_id_number = payload.customer_id_number or payload.client_dni or ""
    items = payload.items or payload.categories or []
    
    if not items:
        raise HTTPException(status_code=422, detail="items es obligatorio (lista de categorías/productos)")
    
    # Generate reference if not provided
    reference = payload.reference or payload.localizador
    if not reference:
        # Auto-generate a unique reference
        import random
        reference = f"#WEB-{random.randint(10000, 99999)}"

    # Check for duplicate reference in this store
    existing = await db.online_bookings.find_one({"store_id": store_id, "localizador": reference})
    if existing:
        raise HTTPException(
            status_code=409,
            detail=f"Ya existe una reserva con la referencia {reference}"
        )

    booking_id = str(uuid.uuid4())
    now = datetime.now(timezone.utc).isoformat()

    doc = {
        "id": booking_id,
        "store_id": store_id,
        "localizador": reference,
        "client_name": customer_name,
        "client_email": customer_email,
        "client_phone": customer_phone,
        "client_dni": customer_id_number,
        "start_date": payload.start_date,
        "end_date": payload.end_date,
        "categories": items,
        "notes": payload.notes or "",
        "status": "online_pending",
        "source": "web",
        "created_at": now,
        "fulfilled_at": None,
        "fulfilled_rental_id": None,
    }
    await db.online_bookings.insert_one(doc)
    logger.info(f"[EXTERNAL_BOOKING] Created {booking_id} for store {store_id}: {reference}")

    return {
        "ok": True,
        "booking_id": booking_id,
        "reference": reference,
        "status": "online_pending",
        "message": "Booking received. Pending in-store fulfillment.",
    }


# ─── Online Bookings Management (protected - requires JWT) ───────────────────

@router.get("/online-bookings")
async def list_online_bookings(
    search: Optional[str] = Query(None),
    status: Optional[str] = Query("online_pending"),
    current_user: CurrentUser = Depends(get_current_user)
):
    """List online bookings for current store, optionally filtered."""
    query = {**current_user.get_store_filter()}
    if status:
        query["status"] = status

    if search:
        s = search.strip()
        query["$or"] = [
            {"client_name": {"$regex": s, "$options": "i"}},
            {"localizador": {"$regex": s, "$options": "i"}},
            {"client_email": {"$regex": s, "$options": "i"}},
            {"client_dni": {"$regex": s, "$options": "i"}},
        ]

    bookings = await db.online_bookings.find(
        query, {"_id": 0}
    ).sort("created_at", -1).to_list(500)
    return bookings


@router.get("/online-bookings/{booking_id}")
async def get_online_booking(
    booking_id: str,
    current_user: CurrentUser = Depends(get_current_user)
):
    """Get a single online booking by ID."""
    booking = await db.online_bookings.find_one(
        {**current_user.get_store_filter(), "id": booking_id},
        {"_id": 0}
    )
    if not booking:
        raise HTTPException(status_code=404, detail="Reserva no encontrada")
    return booking


@router.post("/online-bookings/{booking_id}/fulfill")
async def fulfill_booking(
    booking_id: str,
    body: FulfillBookingRequest,
    current_user: CurrentUser = Depends(get_current_user)
):
    """
    Mark an online booking as fulfilled (material delivered).
    Called after the rental is created in the TPV.
    Transitions: online_pending → active
    """
    booking = await db.online_bookings.find_one(
        {**current_user.get_store_filter(), "id": booking_id},
        {"_id": 0}
    )
    if not booking:
        raise HTTPException(status_code=404, detail="Reserva no encontrada")
    if booking["status"] != "online_pending":
        raise HTTPException(status_code=400, detail=f"La reserva ya tiene estado: {booking['status']}")

    now = datetime.now(timezone.utc).isoformat()
    await db.online_bookings.update_one(
        {"id": booking_id},
        {"$set": {
            "status": "active",
            "fulfilled_at": now,
            "fulfilled_rental_id": body.rental_id,
        }}
    )
    logger.info(f"[EXTERNAL_BOOKING] Fulfilled {booking_id} → rental {body.rental_id}")
    return {"ok": True, "booking_id": booking_id, "rental_id": body.rental_id}


@router.post("/online-bookings/{booking_id}/cancel")
async def cancel_booking(
    booking_id: str,
    current_user: CurrentUser = Depends(get_current_user)
):
    """Cancel an online_pending booking."""
    booking = await db.online_bookings.find_one(
        {**current_user.get_store_filter(), "id": booking_id},
        {"_id": 0}
    )
    if not booking:
        raise HTTPException(status_code=404, detail="Reserva no encontrada")
    if booking["status"] != "online_pending":
        raise HTTPException(status_code=400, detail="Solo se pueden cancelar reservas pendientes")

    await db.online_bookings.update_one(
        {"id": booking_id},
        {"$set": {"status": "cancelled"}}
    )
    return {"ok": True}
