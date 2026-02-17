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
        │   ├── Returns.jsx          # Devoluciones + historial reciente
        │   ├── Billing.jsx          # Facturación y planes
        │   └── SuperAdmin/
        │       └── SuperAdmin.jsx
        └── ...
```

## Requisitos Completados

### Flujo de Upgrade (RESUELTO - Feb 2026)
- Mejoras de plan modifican suscripción existente en Stripe

### Consistencia de Datos de Pago (RESUELTO - Feb 2026)
- Solo se registra pago local si Stripe confirma cobro real

### Visibilidad de Pagos en Admin (RESUELTO - Feb 2026)
- Endpoint GET /api/admin/payments muestra historial completo

### Botón de Upgrade Coherente (RESUELTO - Feb 2026)
- UI deshabilita opción de cambiar al plan actual

### Facturas PDF Personalizadas (VERIFICADO - Feb 2026)
- brand_color, invoice_footer, company_name aplicados dinámicamente al PDF

### Bug Contable Alquileres Pendientes (VERIFICADO - Feb 2026)
- Frontend: Al seleccionar "Pendiente", paidAmount se resetea a 0
- Backend: Validación estricta para payment_method='pending'
- Testing: 6/6 tests backend passed

### Devoluciones Recientes No Aparecían (CORREGIDO - Feb 2026)
- Causa raíz: faltaba `timedelta` en el import de rentals.py
- El endpoint GET /api/rentals/recent/completed crasheaba con NameError
- Fix: añadir timedelta al import de datetime
- Verificado: muestra correctamente las devoluciones de las últimas 12h

## Credenciales de Test
- **Super Admin:** admin_master / admin123
- **Regular Admin:** admin@test.com / admin123

## Endpoints Clave
- POST /api/rentals - Crear alquiler (con validación contable)
- GET /api/rentals?status=active - Listar alquileres activos
- GET /api/rentals/recent/completed - Devoluciones últimas 12h
- POST /api/plan/upgrade - Cambio de plan
- GET /api/admin/payments - Historial de pagos superadmin
- GET /api/billing/invoice/{payment_id}/download - Factura PDF

## Tareas Pendientes
- [ ] Pop-up de intento de salida (P2)
