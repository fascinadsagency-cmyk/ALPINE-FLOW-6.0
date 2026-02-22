"""
Store Management Models for Multi-Tenant
"""
from pydantic import BaseModel
from typing import Optional, Union

class StoreCreate(BaseModel):
    name: str
    plan: str = "basic"  # basic, pro, enterprise
    contact_email: Optional[str] = ""
    contact_phone: Optional[str] = ""
    address: Optional[str] = ""
    max_users: int = 10
    max_items: int = 10000
    max_customers: int = 10000

class StoreResponse(BaseModel):
    store_id: Optional[Union[str, int]] = None
    id: Optional[Union[str, int]] = None
    name: str
    status: str
    plan: Optional[str] = None
    plan_type: Optional[str] = None
    created_at: str
    settings: Optional[dict] = {}
    contact: Optional[dict] = {}
    plan_expires_at: Optional[str] = None
    stripe_subscription_id: Optional[str] = None
    subscription_cancel_at_period_end: Optional[bool] = None
    is_system_store: Optional[bool] = False
    admin_credentials: Optional[dict] = None

class StoreUpdate(BaseModel):
    name: Optional[str] = None
    status: Optional[str] = None
    plan: Optional[str] = None
    contact_email: Optional[str] = None
    contact_phone: Optional[str] = None
    address: Optional[str] = None
    company_logo: Optional[str] = None
    ticket_footer: Optional[str] = None
    max_users: Optional[int] = None
    max_items: Optional[int] = None
    max_customers: Optional[int] = None
