# SkiFlow Rental - PRD

## Producto
Aplicacion SaaS de gestión de alquileres de equipos de esquí y deportes de nieve.

## Arquitectura
- **Backend:** FastAPI (Python) + MongoDB
- **Frontend:** React + Shadcn/UI
- **Pagos:** Stripe Billing (suscripciones, upgrades, downgrades)
- **Email:** Postmark (transaccional)
- **Generación PDF:** ReportLab

## Requisitos Completados

### Flujo de Upgrade Stripe (RESUELTO - Feb 2026)
- Mejoras de plan vía stripe.Subscription.modify

### Consistencia de Datos de Pago (RESUELTO - Feb 2026)
- Solo registra pago local si Stripe confirma cobro real

### Facturas PDF Personalizadas (VERIFICADO - Feb 2026)
- brand_color, invoice_footer, company_name aplicados al PDF

### Bug Contable Alquileres Pendientes (CORREGIDO - Feb 2026)
- **4 capas de protección:**
  1. Botón "Pendiente" en modal → setPaidAmount("0")
  2. Dropdown barra inferior → reset a "0" al cambiar a pendiente  
  3. Validación frontend al guardar → si pending y paid >= total, fuerza paid=0
  4. Validación backend → si pending y paid >= total, fuerza paid=0, pending=total
- Testing: 6/6 backend tests passed

### Devoluciones Recientes (CORREGIDO - Feb 2026)
- Faltaba `timedelta` en import de rentals.py → NameError
- Endpoint GET /api/rentals/recent/completed ahora funciona

## Endpoints Clave
- POST /api/rentals - Crear alquiler (con validación contable)
- GET /api/rentals?status=active - Listar alquileres activos
- GET /api/rentals/recent/completed - Devoluciones últimas 12h
- POST /api/plan/upgrade - Cambio de plan Stripe
- GET /api/billing/invoice/{payment_id}/download - Factura PDF

## Credenciales de Test
- Super Admin: admin_master / admin123
- Regular Admin: admin@test.com / admin123

## Tareas Pendientes
- [ ] Pop-up de intento de salida (P2)
