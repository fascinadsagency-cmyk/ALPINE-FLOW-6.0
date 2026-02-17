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
│   │   ├── rentals.py       # CRUD de alquileres con validación contable
│   │   └── auth.py          # Autenticación
│   ├── database.py
│   ├── helpers.py
│   ├── models.py
│   ├── server.py
│   └── .env
└── frontend/
    └── src/
        ├── pages/
        │   ├── NewRental.jsx        # Creación de alquileres + checkout modal
        │   ├── ActiveRentals.jsx    # Lista de alquileres activos
        │   ├── Billing.jsx          # Facturación y planes
        │   └── SuperAdmin/
        │       └── SuperAdmin.jsx
        └── ...
```

## Requisitos Completados

### Flujo de Upgrade (RESUELTO - Feb 2026)
- Mejoras de plan modifican suscripción existente en Stripe
- Cobro solo de diferencia prorrateada
- No se crean nuevas sesiones de Stripe Checkout para upgrades

### Consistencia de Datos de Pago (RESUELTO - Feb 2026)
- Solo se registra pago local si Stripe confirma cobro real (`invoice.amount_paid > 0`)

### Visibilidad de Pagos en Admin (RESUELTO - Feb 2026)
- Endpoint `GET /api/admin/payments` muestra historial completo

### Botón de Upgrade Coherente (RESUELTO - Feb 2026)
- UI deshabilita opción de cambiar al plan actual

### Facturas PDF Personalizadas (VERIFICADO - Feb 2026)
- `brand_color`, `invoice_footer`, `company_name` aplicados dinámicamente al PDF

### Bug Contable Alquileres Pendientes (VERIFICADO - Feb 2026)
- **Frontend:** Al seleccionar "Pendiente", paidAmount se resetea a 0. Muestra "Restante por pagar" en rojo y "Deuda: €XX.XX" en vez de "Pagado completo"
- **Backend:** Validación estricta: si payment_method='pending' y paid_amount >= total, fuerza paid=0, pending=total
- **Datos corruptos:** Se corrigieron registros existentes con pending_amount=0 incorrecto
- **Testing:** 6/6 tests backend passed, frontend code verified

## Credenciales de Test
- **Super Admin:** `admin_master` / `admin123`
- **Regular Admin:** `admin@test.com` / `admin123`
- **Stripe Test Card:** `4242 4242 4242 4242`, fecha futura, CVC `123`

## Endpoints Clave
- `POST /api/rentals` - Crear alquiler (con validación contable para pendientes)
- `GET /api/rentals?status=active` - Listar alquileres activos
- `POST /api/plan/upgrade` - Cambio de plan
- `GET /api/admin/payments` - Historial de pagos para superadmin
- `GET /api/billing/invoice/{payment_id}/download` - Factura PDF con personalización
- `PUT /api/admin/fiscal-data` - Config de marca del superadmin

## Tareas Pendientes
- [ ] Pop-up de intento de salida (P2)
