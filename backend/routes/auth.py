# -*- coding: utf-8 -*-
from fastapi import APIRouter, HTTPException, Depends, UploadFile, File
from pydantic import BaseModel
from database import db
from models import (
    UserCreate, UserLogin, UserResponse, TokenResponse,
    PublicRegisterRequest, RegisterResponse,
    ProfileUpdateRequest, PasswordChangeRequest
)
from helpers import hash_password, verify_password, create_token, PLAN_LIMITS
from multitenant import get_current_user, CurrentUser, require_admin
import email_service
import uuid
import os
import base64
import logging
from datetime import datetime, timezone, timedelta

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api")

@router.post("/auth/register")
async def register_public(request: PublicRegisterRequest):
    """
    Public registration endpoint.
    Creates a new user AND a new store with trial status.
    """
    email = request.email.lower().strip()
    
    # Validate email format
    if not email or "@" not in email or "." not in email.split("@")[-1]:
        raise HTTPException(status_code=400, detail="Email inválido")
    
    # Check if email already exists
    existing = await db.users.find_one({"username": email})
    if existing:
        raise HTTPException(
            status_code=400, 
            detail="Este email ya tiene una cuenta asociada. ¿Quieres iniciar sesión?"
        )
    
    # Validate password
    if len(request.password) < 6:
        raise HTTPException(status_code=400, detail="La contraseña debe tener al menos 6 caracteres")
    
    # Get next store_id
    last_store = await db.stores.find_one(sort=[("store_id", -1)])
    next_store_id = (last_store["store_id"] + 1) if last_store and last_store.get("store_id") else 1
    
    # Create the store with trial status
    trial_start = datetime.now(timezone.utc).isoformat()
    store_name = request.store_name or f"Mi Tienda {next_store_id}"
    
    store_doc = {
        "store_id": next_store_id,
        "name": store_name,
        "status": "active",
        "plan_type": "trial",
        "trial_start_date": trial_start,
        "created_at": trial_start,
        "settings": {
            "currency": "EUR",
            "timezone": "Europe/Madrid",
            "language": "es",
            "max_items": PLAN_LIMITS["trial"]["max_items"],
            "max_customers": PLAN_LIMITS["trial"]["max_customers"],
            "max_users": PLAN_LIMITS["trial"]["max_users"],
            "auto_print_ticket": True,  # Impresión automática al finalizar alquiler
            "quick_scan_mode": True      # Modo pistola de códigos/lectura rápida
        },
        "billing_data": {},
        "requires_setup": True  # Flag to force initial configuration
    }
    
    await db.stores.insert_one(store_doc)
    
    # Create the admin user for this store
    user_id = str(uuid.uuid4())
    user_doc = {
        "id": user_id,
        "username": email,
        "password": hash_password(request.password),
        "role": "admin",
        "store_id": next_store_id,
        "created_at": trial_start
    }
    
    await db.users.insert_one(user_doc)
    
    # Generate token
    token = create_token(user_id, email, "admin", next_store_id)
    
    # Store selected plan if provided (from landing page CTA)
    selected_plan = getattr(request, 'selected_plan', None)
    if selected_plan and selected_plan in ["basic", "pro", "enterprise"]:
        await db.stores.update_one(
            {"store_id": next_store_id},
            {"$set": {"selected_plan": selected_plan}}
        )
    
    logger.info(f"New registration: {email} -> store_id={next_store_id} (trial, selected_plan={selected_plan})")

    # Send welcome email
    try:
        plan_label = (selected_plan or "trial").capitalize()
        from datetime import timedelta
        trial_end = (datetime.now(timezone.utc) + timedelta(days=14)).strftime("%d de %B de %Y")
        await email_service.send_email(db, "welcome_saas", email, {
            "shop_name": request.store_name or email,
            "plan_name": plan_label,
            "trial_end_date": trial_end,
            "login_url": os.environ.get("REACT_APP_BACKEND_URL", "").replace("/api", "") + "/login" if os.environ.get("REACT_APP_BACKEND_URL") else "https://skiflowrental.com/login",
        })
    except Exception as e:
        logger.warning(f"Welcome email failed: {e}")
    
    return {
        "access_token": token,
        "user": {
            "id": user_id,
            "username": email,
            "role": "admin"
        },
        "store_id": next_store_id,
        "is_new_store": True,
        "requires_setup": True,
        "selected_plan": selected_plan,
        "message": "¡Cuenta creada! Bienvenido a tu período de prueba de 14 días."
    }


@router.post("/auth/register-legacy", response_model=TokenResponse)
async def register(user: UserCreate):
    """Legacy register endpoint for internal use (e.g., creating staff users)"""
    existing = await db.users.find_one({"username": user.username})
    if existing:
        raise HTTPException(status_code=400, detail="Username already exists")
    
    user_id = str(uuid.uuid4())
    user_doc = {
        "id": user_id,
        "username": user.username,
        "password": hash_password(user.password),
        "role": user.role,
        "created_at": datetime.now(timezone.utc).isoformat()
    }
    await db.users.insert_one(user_doc)
    
    token = create_token(user_id, user.username, user.role, None)
    return TokenResponse(
        access_token=token,
        user=UserResponse(id=user_id, username=user.username, role=user.role)
    )


@router.put("/store/setup")
async def complete_store_setup(
    current_user: CurrentUser = Depends(require_admin)
):
    """
    Mark store setup as complete.
    Called after user fills in required store information.
    """
    store = await db.stores.find_one({"store_id": current_user.store_id})
    if not store:
        raise HTTPException(status_code=404, detail="Tienda no encontrada")
    
    # Check required fields
    required_fields = ["name"]
    missing = []
    for field in required_fields:
        if not store.get(field) or store.get(field) == f"Mi Tienda {current_user.store_id}":
            missing.append(field)
    
    if missing:
        raise HTTPException(
            status_code=400, 
            detail=f"Completa la configuración de tu tienda: {', '.join(missing)}"
        )
    
    # Mark setup as complete
    await db.stores.update_one(
        {"store_id": current_user.store_id},
        {"$set": {"requires_setup": False}}
    )
    
    return {"success": True, "message": "Configuración completada"}


@router.get("/store/setup-status")
async def get_setup_status(current_user: CurrentUser = Depends(get_current_user)):
    """Check if store requires initial setup"""
    if current_user.role == "super_admin":
        return {"requires_setup": False}
    
    store = await db.stores.find_one({"store_id": current_user.store_id})
    if not store:
        return {"requires_setup": True}
    
    return {
        "requires_setup": store.get("requires_setup", False),
        "store_name": store.get("name", ""),
        "has_billing_data": bool(store.get("billing_data", {}).get("cif_nif"))
    }


@router.post("/auth/login", response_model=TokenResponse)
async def login(user: UserLogin):
    db_user = await db.users.find_one({"username": user.username})
    # Support both 'password' and 'hashed_password' field names
    password_field = db_user.get("password") or db_user.get("hashed_password") if db_user else None
    if not db_user or not password_field or not verify_password(user.password, password_field):
        raise HTTPException(status_code=401, detail="Invalid credentials")
    
    token = create_token(
        db_user["id"], 
        db_user["username"], 
        db_user.get("role", "employee"),
        db_user.get("store_id")  # Can be None for SUPER_ADMIN
    )
    # Get store info for ALL users (including super_admin - they have their own dedicated store)
    store = await db.stores.find_one({"store_id": db_user.get("store_id")}, {"_id": 0, "name": 1, "company_logo": 1}) if db_user.get("store_id") else None
    
    return TokenResponse(
        access_token=token,
        user=UserResponse(
            id=db_user["id"],
            username=db_user["username"],
            role=db_user.get("role", "employee"),
            email=db_user.get("email", db_user["username"]),
            display_name=db_user.get("display_name", ""),
            photo_url=db_user.get("photo_url", ""),
            store_name=store.get("name", "") if store else "",
            store_logo=store.get("company_logo", "") if store else ""
        )
    )

@router.get("/auth/me", response_model=UserResponse)
async def get_me(current_user: CurrentUser = Depends(get_current_user)):
    # Get full user data including photo
    user_doc = await db.users.find_one({"id": current_user.user_id}, {"_id": 0, "password": 0, "hashed_password": 0})
    # Get store info for ALL users (including super_admin - they have their own dedicated store)
    store = await db.stores.find_one({"store_id": current_user.store_id}, {"_id": 0, "name": 1, "company_logo": 1}) if current_user.store_id else None
    # If store has no logo, fall back to settings collection (source of truth for logo)
    store_logo = store.get("company_logo", "") if store else ""
    if not store_logo and current_user.store_id:
        settings_doc = await db.settings.find_one(
            {"store_id": current_user.store_id, "type": "business"},
            {"_id": 0, "company_logo": 1}
        )
        if settings_doc and settings_doc.get("company_logo"):
            store_logo = settings_doc["company_logo"]
            # Sync back to stores collection for future requests
            await db.stores.update_one(
                {"store_id": current_user.store_id},
                {"$set": {"company_logo": store_logo}}
            )
    return {
        "id": current_user.user_id,
        "username": current_user.username,
        "role": current_user.role,
        "email": user_doc.get("email", current_user.username) if user_doc else current_user.username,
        "display_name": user_doc.get("display_name", "") if user_doc else "",
        "photo_url": user_doc.get("photo_url", "") if user_doc else "",
        "store_name": store.get("name", "") if store else "",
        "store_logo": store_logo
    }


# ==================== PROFILE MANAGEMENT ROUTES ====================

@router.put("/auth/profile")
async def update_profile(
    request: ProfileUpdateRequest,
    current_user: CurrentUser = Depends(get_current_user)
):
    """Update user profile.
    - display_name: editable by all users
    - username/email (login credential): only super_admin can change
    """
    update_data = {}

    # Display name — everyone can change
    if request.display_name is not None:
        update_data["display_name"] = request.display_name.strip()

    # Login credential (username/email) — super_admin ONLY
    if request.username or request.email:
        if current_user.role != "super_admin":
            raise HTTPException(status_code=403, detail="Solo el administrador maestro puede cambiar el email de acceso")

        new_login = (request.username or request.email or "").lower().strip()
        if new_login:
            if "@" not in new_login or "." not in new_login.split("@")[-1]:
                raise HTTPException(status_code=400, detail="Formato de email inválido")
            existing = await db.users.find_one({"username": new_login, "id": {"$ne": current_user.user_id}})
            if existing:
                raise HTTPException(status_code=400, detail="Este email ya está en uso")
            update_data["username"] = new_login
            update_data["email"] = new_login

    if not update_data:
        raise HTTPException(status_code=400, detail="No hay datos para actualizar")

    result = await db.users.update_one({"id": current_user.user_id}, {"$set": update_data})
    if result.matched_count == 0:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")

    return {"message": "Perfil actualizado correctamente", "updated": update_data}


@router.put("/auth/password")
async def change_password(
    request: PasswordChangeRequest,
    current_user: CurrentUser = Depends(get_current_user)
):
    """Change user password - All authenticated users. Requires current password validation."""
    
    # Get current user's password hash
    user = await db.users.find_one({"id": current_user.user_id})
    if not user:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")
    
    # Verify current password
    stored_password = user.get("password") or user.get("hashed_password")
    if not stored_password:
        raise HTTPException(status_code=400, detail="Error de configuración de cuenta")
    
    if not verify_password(request.current_password, stored_password):
        raise HTTPException(status_code=401, detail="La contraseña actual es incorrecta")
    
    # Validate new password
    if len(request.new_password) < 6:
        raise HTTPException(status_code=400, detail="La nueva contraseña debe tener al menos 6 caracteres")
    
    # Hash and update new password
    new_hashed = hash_password(request.new_password)
    
    await db.users.update_one(
        {"id": current_user.user_id},
        {"$set": {"password": new_hashed, "hashed_password": new_hashed}}
    )
    
    return {"message": "Contraseña actualizada correctamente"}


@router.post("/auth/photo")
async def upload_profile_photo(
    photo: UploadFile = File(...),
    current_user: CurrentUser = Depends(get_current_user)
):
    """Upload profile photo - All authenticated users"""
    import base64
    
    # Validate file type
    if not photo.content_type or not photo.content_type.startswith("image/"):
        raise HTTPException(status_code=400, detail="Solo se permiten imágenes")
    
    # Read and validate file size (max 2MB)
    contents = await photo.read()
    if len(contents) > 2 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="La imagen no puede superar 2MB")
    
    # Convert to base64 data URL for storage
    mime_type = photo.content_type or "image/jpeg"
    base64_data = base64.b64encode(contents).decode("utf-8")
    photo_url = f"data:{mime_type};base64,{base64_data}"
    
    # Update user
    await db.users.update_one(
        {"id": current_user.user_id},
        {"$set": {"photo_url": photo_url}}
    )
    
    return {"message": "Foto actualizada correctamente", "photo_url": photo_url}



# ─── PASSWORD RESET ────────────────────────────────────────────────────────────

class ForgotPasswordRequest(BaseModel):
    email: str

class ResetPasswordRequest(BaseModel):
    token: str
    new_password: str


@router.post("/auth/forgot-password")
async def forgot_password(request: ForgotPasswordRequest):
    """Request password reset — sends email with token link. Always returns 200 to avoid user enumeration."""
    import secrets

    email = request.email.lower().strip()
    user = await db.users.find_one({"username": email}, {"_id": 0, "id": 1, "username": 1})

    if user:
        token = secrets.token_urlsafe(32)
        expires_at = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()

        # Invalidate any previous token for this user
        await db.password_reset_tokens.delete_many({"user_id": user["id"]})

        await db.password_reset_tokens.insert_one({
            "token": token,
            "user_id": user["id"],
            "email": email,
            "expires_at": expires_at,
            "used": False,
        })

        frontend_url = os.environ.get("FRONTEND_URL", "https://skiflowrental.com")
        reset_url = f"{frontend_url}/reset-password/{token}"

        await email_service.send_email(db, "password_reset", email, {
            "reset_url": reset_url,
            "expiry_hours": "1",
        })

    # Always return success — prevents user enumeration
    return {"message": "Si el email existe, recibirás un enlace de recuperación en breve."}


@router.post("/auth/reset-password")
async def reset_password(request: ResetPasswordRequest):
    """Reset password using a valid token."""
    if len(request.new_password) < 6:
        raise HTTPException(status_code=400, detail="La contraseña debe tener al menos 6 caracteres")

    record = await db.password_reset_tokens.find_one({"token": request.token, "used": False})
    if not record:
        raise HTTPException(status_code=400, detail="El enlace de recuperación no es válido o ya fue usado")

    # Check expiry
    expires_at = datetime.fromisoformat(record["expires_at"])
    if datetime.now(timezone.utc) > expires_at:
        await db.password_reset_tokens.delete_one({"token": request.token})
        raise HTTPException(status_code=400, detail="El enlace de recuperación ha expirado. Solicita uno nuevo.")

    new_hashed = hash_password(request.new_password)
    await db.users.update_one(
        {"id": record["user_id"]},
        {"$set": {"password": new_hashed, "hashed_password": new_hashed}}
    )

    # Mark token as used
    await db.password_reset_tokens.update_one({"token": request.token}, {"$set": {"used": True}})

    return {"message": "Contraseña actualizada correctamente. Ya puedes iniciar sesión."}

