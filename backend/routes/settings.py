from fastapi import APIRouter, HTTPException, Depends, Body
from database import db
from models import IntegrationConfig, BusinessSettings
from multitenant import get_current_user, CurrentUser
import uuid
from datetime import datetime, timezone

router = APIRouter(prefix="/api")

@router.post("/integrations/config")
async def save_integration_config(config: IntegrationConfig, current_user: CurrentUser = Depends(get_current_user)):
    existing = await db.integrations.find_one({"integration_type": config.integration_type})
    
    doc = {
        "integration_type": config.integration_type,
        "enabled": config.enabled,
        "config": config.config,
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "updated_by": current_user.username
    }
    
    if existing:
        await db.integrations.update_one(
            {"integration_type": config.integration_type},
            {"$set": doc}
        )
    else:
        doc["id"] = str(uuid.uuid4())
        doc["created_at"] = datetime.now(timezone.utc).isoformat()
        await db.integrations.insert_one(doc)
    
    return {"message": "Configuration saved", "integration_type": config.integration_type}

@router.get("/integrations/config")
async def get_integrations_config(current_user: CurrentUser = Depends(get_current_user)):
    configs = await db.integrations.find({}, {"_id": 0}).to_list(20)
    return configs

@router.get("/integrations/config/{integration_type}")
async def get_integration_config(integration_type: str, current_user: CurrentUser = Depends(get_current_user)):
    config = await db.integrations.find_one({"integration_type": integration_type}, {"_id": 0})
    if not config:
        return {"integration_type": integration_type, "enabled": False, "config": {}}
    return config


@router.post("/admin/fix-return-dates")
async def fix_return_dates(current_user: CurrentUser = Depends(get_current_user)):
    """
    MIGRATION UTILITY: Fix rentals that are 'returned' but missing actual_return_date.
    This sets actual_return_date to end_date for historical rentals.
    """
    # Find all returned rentals without actual_return_date
    rentals_to_fix = await db.rentals.find({
        "status": "returned",
        "$or": [
            {"actual_return_date": {"$exists": False}},
            {"actual_return_date": None}
        ]
    }, {"_id": 0, "id": 1, "end_date": 1, "created_at": 1}).to_list(1000)
    
    fixed_count = 0
    for rental in rentals_to_fix:
        # Use end_date as fallback, or created_at if end_date is missing
        return_date = rental.get("end_date") or rental.get("created_at") or datetime.now(timezone.utc).isoformat()
        
        await db.rentals.update_one(
            {"id": rental["id"]},
            {"$set": {"actual_return_date": return_date}}
        )
        fixed_count += 1
    
    return {
        "message": f"Fixed {fixed_count} rentals with missing actual_return_date",
        "fixed_count": fixed_count
    }


# ==================== BUSINESS SETTINGS/CONFIGURATION ====================

class BusinessSettings(BaseModel):
    company_logo: Optional[str] = None  # Base64 encoded image
    ticket_header: Optional[str] = ""
    ticket_footer: Optional[str] = ""
    ticket_terms: Optional[str] = ""
    show_dni_on_ticket: bool = True
    show_vat_on_ticket: bool = False
    default_vat: float = 21.0
    vat_included_in_prices: bool = True
    language: str = "es"
    dark_mode: bool = False
    auto_print: bool = False
    auto_print_ticket: bool = True
    quick_scan_mode: bool = True
    auto_print_on_payment: bool = True

# ==================== HELP CENTER MODELS ====================

class VideoTutorial(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str
    title: str
    description: str
    video_url: str
    thumbnail_url: Optional[str] = None
    duration: str
    order: int = 0
    active: bool = True
    store_id: Optional[int] = None
    created_at: str

class VideoTutorialCreate(BaseModel):
    title: str
    description: str
    video_url: str
    thumbnail_url: Optional[str] = None
    duration: str
    order: int = 0
    active: bool = True

class FAQ(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str
    question: str
    answer: str
    order: int = 0
    active: bool = True
    store_id: Optional[int] = None
    created_at: str

class FAQCreate(BaseModel):
    question: str
    answer: str
    order: int = 0
    active: bool = True

@router.get("/settings")
async def get_settings(current_user: CurrentUser = Depends(get_current_user)):
    """Get business settings from database, including store-level hardware settings"""
    settings = await db.settings.find_one({"type": "business", "store_id": current_user.store_id}, {"_id": 0})
    
    # Base defaults
    result = {
        "company_logo": None,
        "ticket_header": "",
        "ticket_footer": "",
        "ticket_terms": "",
        "show_dni_on_ticket": True,
        "show_vat_on_ticket": False,
        "default_vat": 21.0,
        "vat_included_in_prices": True,
        "language": "es",
        "dark_mode": False,
        "auto_print": False,
        "auto_print_ticket": True,   # Default ON for new stores
        "quick_scan_mode": True,      # Default ON for new stores
        "return_grace_hour": "10:00"
    }
    
    # First apply store-level defaults (from store creation)
    store_id = current_user.store_id
    if store_id:
        store = await db.stores.find_one({"store_id": store_id}, {"_id": 0, "settings": 1, "company_logo": 1})
        if store:
            store_settings = store.get("settings") or {}
            if "auto_print_ticket" in store_settings:
                result["auto_print_ticket"] = store_settings["auto_print_ticket"]
            if "quick_scan_mode" in store_settings:
                result["quick_scan_mode"] = store_settings["quick_scan_mode"]
            if "return_grace_hour" in store_settings:
                result["return_grace_hour"] = store_settings["return_grace_hour"]
            # Use store-level logo as fallback
            if store.get("company_logo"):
                result["company_logo"] = store["company_logo"]
    
    # Then override with user-saved settings (source of truth)
    if settings:
        for k, v in settings.items():
            if k not in ("type", "store_id", "_id"):
                result[k] = v
    
    return result

@router.post("/settings")
async def save_settings(settings: BusinessSettings, current_user: CurrentUser = Depends(get_current_user)):
    """Save business settings to database"""
    settings_dict = settings.dict()
    settings_dict["type"] = "business"
    settings_dict["updated_at"] = datetime.now(timezone.utc).isoformat()
    settings_dict["updated_by"] = current_user.username
    
    # Log logo size for debugging
    if settings.company_logo:
        logo_size_kb = len(settings.company_logo) * 0.75 / 1024
        print(f"[Settings] Saving logo: {logo_size_kb:.1f}KB")
    
    # Upsert the settings document
    await db.settings.update_one(
        {"type": "business", "store_id": current_user.store_id},
        {"$set": {**settings_dict, "store_id": current_user.store_id}},
        upsert=True
    )
    
    # Also sync company_logo to stores collection so sidebar picks it up
    if current_user.store_id:
        store_update = {"company_logo": settings.company_logo or ""}
        # Sync hardware settings to store-level settings
        store_update["settings.auto_print_ticket"] = settings.auto_print_ticket
        store_update["settings.quick_scan_mode"] = settings.quick_scan_mode
        
        await db.stores.update_one(
            {"store_id": current_user.store_id},
            {"$set": store_update}
        )
    
    return {"success": True, "message": "Configuración guardada"}


@router.put("/settings/return-grace-hour")
async def update_return_grace_hour(body: dict = Body(...), current_user: CurrentUser = Depends(get_current_user)):
    """Update the return grace hour for the current store"""
    hour = body.get("return_grace_hour", "10:00")
    await db.stores.update_one(
        {"store_id": current_user.store_id},
        {"$set": {"settings.return_grace_hour": hour}}
    )
    return {"success": True, "return_grace_hour": hour}


