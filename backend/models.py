from pydantic import BaseModel, Field, ConfigDict
from typing import List, Optional, Dict
class UserCreate(BaseModel):
    username: str
    password: str
    role: str = "employee"

class UserLogin(BaseModel):
    username: str
    password: str

class UserResponse(BaseModel):
    id: str
    username: str
    role: str
    email: Optional[str] = ""
    display_name: Optional[str] = ""
    photo_url: Optional[str] = ""
    store_name: Optional[str] = ""
    store_logo: Optional[str] = ""

class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserResponse

class CustomerCreate(BaseModel):
    dni: str
    name: str
    phone: Optional[str] = ""
    email: Optional[str] = ""
    address: Optional[str] = ""
    city: Optional[str] = ""
    source: Optional[str] = ""  # Proveedor/Fuente
    notes: Optional[str] = ""  # Observaciones internas
    # Technical data for quick service
    boot_size: Optional[str] = ""  # Talla de bota
    height: Optional[str] = ""  # Altura (cm)
    weight: Optional[str] = ""  # Peso (kg)
    ski_level: Optional[str] = ""  # Nivel: Principiante, Intermedio, Avanzado, Experto

class CustomerResponse(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str
    dni: str
    name: str
    phone: str
    email: str = ""
    address: str
    city: str
    source: str = ""
    notes: str = ""
    created_at: str
    total_rentals: int = 0
    # Technical data
    boot_size: str = ""
    height: str = ""
    weight: str = ""
    ski_level: str = ""

class ItemCreate(BaseModel):
    barcode: Optional[str] = ""  # Optional for generic items
    barcode_2: Optional[str] = ""  # Secondary barcode
    internal_code: Optional[str] = ""  # Optional for generic items
    serial_number: Optional[str] = ""  # Manufacturer serial number
    item_type: str  # Required - type from custom types
    brand: Optional[str] = ""  # Optional for generic items
    model: Optional[str] = ""  # Optional for generic items
    size: Optional[str] = ""
    binding: Optional[str] = ""  # Binding type/model for skis
    purchase_price: Optional[float] = 0
    purchase_date: Optional[str] = ""
    location: Optional[str] = ""
    maintenance_interval: Optional[int] = 30  # days between maintenance
    category: Optional[str] = "MEDIA"  # SUPERIOR, ALTA, MEDIA
    acquisition_cost: Optional[float] = None  # Cost for profitability tracking
    status: Optional[str] = None  # available, rented, maintenance, retired - for manual override
    # Generic item fields
    is_generic: Optional[bool] = False  # If true, managed by quantity not individual tracking
    name: Optional[str] = ""  # Display name for generic items (e.g., "Casco Adulto")
    stock_total: Optional[int] = 0  # Total units for generic items
    rental_price: Optional[float] = None  # Quick rental price for generic items
    # Quick Add feature
    is_quick_add: Optional[bool] = False  # Show in "Añadir Rápido" section

class BulkItemCreate(BaseModel):
    items: List[ItemCreate]

class GenerateBarcodeRequest(BaseModel):
    prefix: str = "SKI"
    count: int = 1

class ItemResponse(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str
    barcode: str = ""
    barcode_2: str = ""  # Secondary barcode
    internal_code: str = ""  # Internal shop code (main identifier)
    serial_number: str = ""  # Manufacturer serial number
    item_type: str
    brand: str = ""
    model: str = ""
    size: str = ""
    binding: str = ""  # Binding type/model
    status: str  # available, rented, maintenance, retired
    purchase_price: float = 0
    purchase_date: str = ""
    location: str = ""
    days_used: int = 0
    amortization: float = 0
    category: str = "MEDIA"
    maintenance_interval: int = 30
    created_at: str = ""
    # Tariff fields
    tariff_id: str = ""  # Link to tariff
    rental_price: Optional[float] = None  # Price per day from tariff
    # Financial fields (optional for response)
    acquisition_cost: Optional[float] = None
    total_revenue: Optional[float] = None
    net_profit: Optional[float] = None
    amortization_percent: Optional[float] = None
    # Generic item fields
    is_generic: bool = False
    name: str = ""
    stock_total: int = 0
    stock_available: int = 0
    # Quick Add feature
    is_quick_add: bool = False

class TariffCreate(BaseModel):
    item_type: str
    # Daily prices for first 10 days
    day_1: Optional[float] = None
    day_2: Optional[float] = None
    day_3: Optional[float] = None
    day_4: Optional[float] = None
    day_5: Optional[float] = None
    day_6: Optional[float] = None
    day_7: Optional[float] = None
    day_8: Optional[float] = None
    day_9: Optional[float] = None
    day_10: Optional[float] = None
    day_11_plus: Optional[float] = None
    # Legacy fields (kept for backward compatibility)
    days_1: Optional[float] = None
    days_2_3: Optional[float] = None
    days_4_7: Optional[float] = None
    week: Optional[float] = None
    season: Optional[float] = None

class TariffResponse(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str
    item_type: str
    # Daily prices for first 10 days
    day_1: Optional[float] = None
    day_2: Optional[float] = None
    day_3: Optional[float] = None
    day_4: Optional[float] = None
    day_5: Optional[float] = None
    day_6: Optional[float] = None
    day_7: Optional[float] = None
    day_8: Optional[float] = None
    day_9: Optional[float] = None
    day_10: Optional[float] = None
    day_11_plus: Optional[float] = None
    # Legacy fields (kept for backward compatibility)
    days_1: Optional[float] = None
    days_2_3: Optional[float] = None
    days_4_7: Optional[float] = None
    week: Optional[float] = None
    season: Optional[float] = None

class RentalItemInput(BaseModel):
    barcode: str
    person_name: Optional[str] = ""
    is_generic: Optional[bool] = False
    quantity: Optional[int] = 1
    unit_price: Optional[float] = 0
    item_days: Optional[int] = None
    pack_instance_id: Optional[str] = None   # Groups same-pack items together
    pack_id: Optional[str] = None            # DB ID of the pack definition (for extension pricing)
    pack_name: Optional[str] = None          # Pack name as chosen at time of sale (never re-evaluated)
    custom_type_label: Optional[str] = None

class RentalCreate(BaseModel):
    customer_id: str
    start_date: str
    end_date: str
    items: List[RentalItemInput]
    payment_method: str  # cash, card, mixed, pending, online, other
    total_amount: float
    paid_amount: float = 0
    deposit: float = 0
    notes: Optional[str] = ""
    payment_detail: Optional[Dict] = None  # {cash: X, card: Y} for mixed payments

class RentalResponse(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str
    customer_id: Optional[str] = ""
    customer_name: str
    customer_dni: Optional[str] = ""
    start_date: str
    end_date: str
    days: int
    items: List[dict]
    payment_method: str
    total_amount: float
    paid_amount: float
    pending_amount: float
    deposit: Optional[float] = 0
    status: str  # active, returned, partial
    notes: Optional[str] = ""
    created_at: str
    operation_number: Optional[str] = None  # Ticket number for printing
    payment_detail: Optional[Dict] = None  # {cash: X, card: Y} for mixed payments
    # Fields for day discount functionality (P0 bug fix)
    pending_refund: Optional[float] = 0  # Credit pending to be applied at return
    discount_days: Optional[int] = 0  # Days discounted (non-billable)
    chargable_days: Optional[int] = None  # Days to charge (physical days - discount)
    discount_reason: Optional[str] = None  # Reason for discount
    discount_date: Optional[str] = None  # When discount was applied

class ReturnInput(BaseModel):
    barcodes: List[str]
    quantities: Optional[Dict[str, int]] = {}  # Map barcode -> quantity for partial returns
    deposit_action: Optional[str] = "return"  # "return" or "forfeit"
    forfeit_reason: Optional[str] = None  # Razón de incautación

class MaintenanceCreate(BaseModel):
    item_id: str
    maintenance_type: str
    description: str
    cost: float = 0
    scheduled_date: Optional[str] = None


class AddItemsToRentalInput(BaseModel):
    items: List[RentalItemInput]
    days: Optional[int] = None  # Días para los nuevos items (None = usar los del alquiler)
    end_date: Optional[str] = None  # Fecha fin específica (None = usar la del alquiler)
    charge_now: bool = True  # Si se cobra ahora o queda pendiente
    payment_method: Optional[str] = "cash"  # Método de pago si se cobra ahora
    calculated_total: Optional[float] = None  # Total calculado con packs desde el frontend

class MaintenanceResponse(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str
    item_id: str
    item_barcode: str
    item_description: str
    maintenance_type: str
    description: str
    cost: float
    status: str
    scheduled_date: Optional[str]
    completed_date: Optional[str]
    created_at: str

# External Workshop (Taller Externo) Models
class ExternalRepairCreate(BaseModel):
    customer_name: str
    customer_phone: str
    customer_id: Optional[str] = None
    equipment_description: str
    services: List[str]  # ["wax", "sharpen", "patch", "bindings"]
    delivery_date: str  # ISO date
    delivery_time: Optional[str] = None
    priority: str = "normal"  # normal, priority, urgent
    price: float = 0
    notes: Optional[str] = None

class ExternalRepairResponse(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str
    customer_name: str
    customer_phone: str
    customer_id: Optional[str] = None
    equipment_description: str
    services: List[str]
    delivery_date: str
    delivery_time: Optional[str] = None
    priority: str
    price: float
    notes: Optional[str] = None
    status: str  # pending, in_progress, completed, delivered
    created_at: str
    completed_at: Optional[str] = None
    delivered_at: Optional[str] = None
    payment_method: Optional[str] = None

class DailyReportResponse(BaseModel):
    date: str
    total_revenue: float
    cash_revenue: float
    card_revenue: float
    online_revenue: float
    other_revenue: float
    new_rentals: int
    returns: int
    active_rentals: int
    pending_returns: List[dict]
    inventory_usage: float

class CommissionSummary(BaseModel):
    provider_name: str
    provider_id: str
    commission_percent: float
    customer_count: int
    revenue_generated: float
    commission_amount: float

class RangeReportResponse(BaseModel):
    start_date: str
    end_date: str
    total_revenue: float
    cash_revenue: float
    card_revenue: float
    online_revenue: float
    other_revenue: float
    repairs_revenue: float
    new_rentals: int
    returns: int
    pending_returns: List[dict]
    commissions: List[CommissionSummary]

# Item Type Models (for custom types)
class ItemTypeCreate(BaseModel):
    value: str  # Internal key (e.g., "snowblade")
    label: str  # Display name (e.g., "Snowblade")

class ItemTypeResponse(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str
    value: str
    label: str
    is_default: bool
    store_id: Optional[int] = None
    created_at: str

class PublicRegisterRequest(BaseModel):
    email: str
    password: str
    store_name: Optional[str] = None
    selected_plan: Optional[str] = None

class RegisterResponse(BaseModel):
    access_token: str
    user: dict
    store_id: int
    is_new_store: bool
    requires_setup: bool

class ProfileUpdateRequest(BaseModel):
    display_name: Optional[str] = None   # Visible name — editable by everyone
    username: Optional[str] = None       # Login credential (email) — super_admin only
    email: Optional[str] = None          # Alias for username — super_admin only

class PasswordChangeRequest(BaseModel):
    current_password: str
    new_password: str


class TechnicalDataUpdate(BaseModel):
    boot_size: Optional[str] = None
    height: Optional[str] = None
    weight: Optional[str] = None
    ski_level: Optional[str] = None

class BulkCustomerIdsRequest(BaseModel):
    customer_ids: List[str]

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


class ItemImportItem(BaseModel):
    internal_code: str
    barcode: Optional[str] = ""
    serial_number: Optional[str] = ""
    item_type: str
    brand: str
    model: Optional[str] = ""
    size: str
    binding: Optional[str] = ""
    category: Optional[str] = "MEDIA"
    purchase_price: Optional[float] = 0
    purchase_date: Optional[str] = ""
    location: Optional[str] = ""

class ItemImportRequest(BaseModel):
    items: List[ItemImportItem]

class PackCreate(BaseModel):
    name: str
    description: Optional[str] = ""
    category: Optional[str] = None  # Legacy field, no longer used
    items: List[str]  # List of item types
    day_1: float = 0
    day_2: float = 0
    day_3: float = 0
    day_4: float = 0
    day_5: float = 0
    day_6: float = 0
    day_7: float = 0
    day_8: float = 0
    day_9: float = 0
    day_10: float = 0
    day_11_plus: float = 0

class PackResponse(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str
    name: str
    description: str
    category: Optional[str] = None  # Legacy field, no longer used
    items: List[str]
    day_1: float = 0
    day_2: float = 0
    day_3: float = 0
    day_4: float = 0
    day_5: float = 0
    day_6: float = 0
    day_7: float = 0
    day_8: float = 0
    day_9: float = 0
    day_10: float = 0
    day_11_plus: float = 0


class UndoReturnInput(BaseModel):
    confirm_cash_adjustment: bool = False  # User confirmed they'll handle cash manually

class PaymentRequest(BaseModel):
    amount: float
    payment_method: str = "cash"
    payment_detail: Optional[Dict] = None  # {cash: X, card: Y} for mixed payments

class CentralSwapRequest(BaseModel):
    old_item_barcode: str
    new_item_barcode: str
    days_remaining: int
    payment_method: str = "cash"
    delta_amount: float = 0

class UpdateRentalDaysRequest(BaseModel):
    days: int

class UpdatePaymentMethodRequest(BaseModel):
    new_payment_method: str  # The new payment method to set
    reason: Optional[str] = ""  # Optional reason for the change

class ModifyDurationRequest(BaseModel):
    new_days: int
    new_total: float
    payment_method: str
    difference_amount: float
    # Días a descontar (no facturables) - para descuentos por cierre o enfermedad
    discount_days: Optional[int] = 0
    refund_amount: Optional[float] = 0  # Importe a devolver por días descontados
    chargable_days: Optional[int] = None  # Días a cobrar (días físicos - descuento)
    # Control de cobro diferido (no cobrar ahora, liquidar en devolución)
    defer_refund: Optional[bool] = True  # Por defecto, el reembolso se difiere a la devolución

class ExtendItemsRequest(BaseModel):
    barcodes: List[str]  # Barcodes of items to extend
    new_end_date: str  # New end date for extended items
    new_days: int  # Total new days for the rental
    payment_method: str = "cash"
    payment_detail: Optional[Dict] = None  # {cash: X, card: Y} for mixed payments

class RefundRequest(BaseModel):
    days_to_refund: int
    refund_amount: float
    payment_method: str = "cash"
    reason: str = ""

class DeliverAndChargeRequest(BaseModel):
    payment_method: str = "cash"

class SourceCreate(BaseModel):
    name: str
    is_favorite: bool = False
    discount_percent: float = 0
    commission_percent: float = 0
    contact_person: Optional[str] = ""
    email: Optional[str] = ""
    phone: Optional[str] = ""
    notes: Optional[str] = ""
    active: bool = True

class SourceResponse(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str
    name: str
    is_favorite: bool
    discount_percent: float = 0
    commission_percent: float = 0
    contact_person: str = ""
    email: str = ""
    phone: str = ""
    notes: str = ""
    active: bool = True
    customer_count: int = 0
    created_at: str = ""

class CashMovementCreate(BaseModel):
    movement_type: str  # income, expense
    amount: float
    payment_method: str  # cash, card, transfer
    category: str
    concept: str
    reference_id: Optional[str] = None  # rental_id if from rental
    notes: Optional[str] = ""

class CashMovementResponse(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str
    operation_number: Optional[str] = None  # Format: AXXXXXX
    session_id: Optional[str] = None  # Cash session ID
    movement_type: str
    amount: float
    payment_method: str
    category: str
    concept: str
    reference_id: Optional[str] = None
    customer_name: Optional[str] = None
    notes: str
    created_at: str
    created_by: str
    # Rental details for ticket printing
    rental_items: Optional[List[dict]] = None  # Items from rental
    rental_days: Optional[int] = None  # Number of days
    rental_start_date: Optional[str] = None
    rental_end_date: Optional[str] = None

class CashClosingCreate(BaseModel):
    date: str
    physical_cash: float
    card_total: Optional[float] = 0
    expected_cash: Optional[float] = 0
    expected_card: Optional[float] = 0
    discrepancy_cash: Optional[float] = 0
    discrepancy_card: Optional[float] = 0
    discrepancy_total: Optional[float] = 0
    notes: Optional[str] = ""

class CashSessionCreate(BaseModel):
    opening_balance: float  # Fondo de caja inicial
    notes: Optional[str] = ""

class CashSessionResponse(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str
    date: str
    session_number: int
    opened_at: str
    opened_by: str
    opening_balance: float
    status: str  # "open" or "closed"
    closed_at: Optional[str] = None
    closure_id: Optional[str] = None
    notes: str

class CashClosingResponse(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str
    date: str
    session_id: Optional[str] = None
    total_income: float
    total_expense: float
    total_refunds: Optional[float] = 0
    expected_balance: float
    physical_cash: float
    card_total: Optional[float] = 0
    expected_cash: Optional[float] = 0
    expected_card: Optional[float] = 0
    discrepancy_cash: Optional[float] = 0
    discrepancy_card: Optional[float] = 0
    discrepancy_total: Optional[float] = 0
    difference: float
    notes: str
    closed_by: str
    closed_at: str
    movements_count: Optional[int] = 0
    by_payment_method: Optional[dict] = {}
    closure_number: Optional[int] = 1
    is_auto_closed: Optional[bool] = False

class IntegrationConfig(BaseModel):
    integration_type: str  # whatsapp, tpv, email, calendar
    enabled: bool = False
    config: dict = {}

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

class PlanStatusResponse(BaseModel):
    plan_type: str
    plan_name: str
    is_trial: bool
    trial_days_remaining: int
    trial_hours_remaining: int = 0
    trial_expired: bool
    current_items: int
    current_customers: int
    current_users: int
    max_items: int
    max_customers: int
    max_users: int
    price: int
    trial_end_date: str = ""
    # Subscription fields
    has_subscription: bool = False
    cancel_at_period_end: bool = False
    current_period_end: str = ""      # ISO string — when plan renews or ends
    subscription_ends_at: str = ""    # Alias kept for compatibility

class PlanSelectionRequest(BaseModel):
    plan_type: str  # 'basic', 'pro', 'enterprise'

class CreateCheckoutRequest(BaseModel):
    plan_type: str  # 'basic', 'pro', 'enterprise'
    origin_url: str  # Frontend origin for redirect URLs

class PlanChangeRequest(BaseModel):
    new_plan_type: str  # 'basic', 'pro', 'enterprise'
    origin_url: str = ""

class PlanChangeCalculation(BaseModel):
    current_plan: str
    new_plan: str
    current_price: float
    new_price: float
    days_used: int
    days_remaining: int
    credit_amount: float  # Amount to credit from current plan
    prorate_amount: float  # Amount to charge for new plan (prorated)
    amount_to_pay: float  # Final amount (new_prorated - credit)
    is_upgrade: bool
    can_change: bool
    blockers: list = []

class SubscriptionCheckoutRequest(BaseModel):
    plan_type: str
    origin_url: str
    trial_days: Optional[int] = None

class SubscriptionUpgradeRequest(BaseModel):
    new_plan_type: str

class PlatformFiscalDataUpdate(BaseModel):
    company_name: Optional[str] = None
    cif: Optional[str] = None
    address: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None
    brand_color: Optional[str] = None
    invoice_footer: Optional[str] = None
    invoice_prefix: Optional[str] = None

class EmailTemplateUpdate(BaseModel):
    subject: str
    body: str
    active: bool = True

class EmailTestRequest(BaseModel):
    recipient_email: str

class BillingDataUpdate(BaseModel):
    company_name: Optional[str] = None
    cif_nif: Optional[str] = None
    address: Optional[str] = None
    city: Optional[str] = None
    postal_code: Optional[str] = None
    country: Optional[str] = "España"

class PaymentRecord(BaseModel):
    id: str
    date: str
    plan: str
    plan_name: str
    amount: float
    status: str  # 'paid', 'pending'
    invoice_number: str

class PlanUpdate(BaseModel):
    name: Optional[str] = None
    max_items: Optional[int] = None
    max_customers: Optional[int] = None
    max_users: Optional[int] = None
    price: Optional[float] = None
    duration_days: Optional[int] = None
    stripe_price_id: Optional[str] = None
    description: Optional[str] = None
    features: Optional[List[str]] = None

class ResetPasswordRequest(BaseModel):
    new_password: str

