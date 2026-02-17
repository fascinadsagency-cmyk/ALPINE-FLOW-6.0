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
### Consistencia de Datos de Pago (RESUELTO - Feb 2026)
### Facturas PDF Personalizadas (VERIFICADO - Feb 2026)

### Bug Contable Alquileres Pendientes (CORREGIDO - Feb 2026)
- 4 capas de protección frontend+backend para evitar pending_amount=0

### Devoluciones Recientes (CORREGIDO - Feb 2026)
- Faltaba timedelta en import

### Método de Pago Bloqueado en Devoluciones (CORREGIDO - Feb 2026)
- **Frontend:** 3 modales bloqueados (settlement, change/swap, refund) con icono Lock
- **Backend:** Fuerza método original en swap (line 1310), refund (line 1997), deposit (lines 791/816)
- **Pending:** Muestra "Pendiente (se cancela/añade deuda)" correctamente
- **Testing:** 10/10 backend tests + UI verified

## Endpoints Clave
- POST /api/rentals - Crear alquiler (con validación contable)
- POST /api/rentals/{id}/return - Procesar devolución
- POST /api/rentals/{id}/swap - Cambio de artículo (método bloqueado al original)
- POST /api/rentals/{id}/refund - Reembolso por días (método bloqueado al original)
- GET /api/rentals/recent/completed - Devoluciones últimas 12h

## Credenciales de Test
- Super Admin: admin_master / admin123
- Regular Admin: admin@test.com / admin123

## Tareas Pendientes
- [ ] Pop-up de intento de salida (P2)
