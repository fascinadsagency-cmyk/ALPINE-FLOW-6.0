# SkiFlow Rental - PRD

## Producto
Aplicacion SaaS de gestión de alquileres de equipos de esquí y deportes de nieve.

## Arquitectura
- **Backend:** FastAPI (Python) + MongoDB
- **Frontend:** React + Shadcn/UI
- **Pagos:** Stripe Billing (suscripciones, upgrades, downgrades)
- **Email:** Postmark (transaccional)
- **Generación PDF:** ReportLab

## Estructura del código
```
/app
├── backend/
│   ├── routes/
│   │   ├── billing.py       # Lógica de pagos, upgrades, facturas PDF
│   │   ├── superadmin.py    # Panel de administración, configuración de marca
│   │   └── auth.py          # Autenticación
│   ├── database.py
│   ├── helpers.py
│   ├── models.py
│   ├── server.py
│   └── .env
└── frontend/
    └── src/
        ├── pages/
        │   ├── Billing/
        │   │   └── Billing.jsx
        │   └── SuperAdmin/
        │       └── SuperAdmin.jsx
        └── ...
```

## Requisitos Completados

### Flujo de Upgrade (RESUELTO - Feb 2026)
- Mejoras de plan modifican suscripción existente en Stripe (`stripe.Subscription.modify`)
- Cobro solo de diferencia prorrateada (`proration_behavior: 'always_invoice'`)
- No se crean nuevas sesiones de Stripe Checkout para upgrades

### Consistencia de Datos de Pago (RESUELTO - Feb 2026)
- Solo se registra pago local si Stripe confirma cobro real (`invoice.amount_paid > 0`)
- Importe registrado = importe real cobrado por Stripe

### Visibilidad de Pagos en Admin (RESUELTO - Feb 2026)
- Endpoint `GET /api/admin/payments` muestra historial completo
- Incluye nuevas suscripciones y upgrades

### Botón de Upgrade Coherente (RESUELTO - Feb 2026)
- UI deshabilita opción de cambiar al plan actual

### Facturas PDF Personalizadas (VERIFICADO - Feb 2026)
- `brand_color` se aplica al título y cabecera de tabla
- `invoice_footer` se incluye en el pie de la factura
- `company_name` del config de plataforma se usa como emisor
- Configuración leída dinámicamente de `platform_config` (fiscal_data)
- Verificado: color naranja #FF5500 visible en título y tabla, texto de footer presente

## Esquema de DB Clave
- **platform_config:** `{ _id: "fiscal_data", brand_color, invoice_footer, company_name, cif, address, email, phone, ... }`
- **payments:** Índice único `{ store_id, stripe_invoice_id }`
- **stores:** `{ ..., stripe_subscription_id }`

## Credenciales de Test
- **Super Admin:** `admin_master` / `admin123`
- **Regular Admin:** `admin@test.com` / `admin123`
- **Stripe Test Card:** `4242 4242 4242 4242`, fecha futura, CVC `123`

## Endpoints Clave
- `POST /api/plan/upgrade` - Cambio de plan (trial, upgrade, downgrade)
- `GET /api/admin/payments` - Historial de pagos para superadmin
- `GET /api/billing/invoice/{payment_id}/download` - Factura PDF con personalización
- `PUT /api/admin/fiscal-data` - Config de marca del superadmin

## Tareas Pendientes
- [ ] Pop-up de intento de salida (P2)
