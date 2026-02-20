# SkiFlow Rental - PRD

## Producto
Aplicacion SaaS de gestión de alquileres de equipos de esquí y deportes de nieve.

## Arquitectura
- Backend: FastAPI (Python) + MongoDB Atlas
- Frontend: React + Shadcn/UI
- Pagos: Stripe Billing (LIVE mode)
- Email: Postmark
- PDF: ReportLab

## Requisitos Completados

### Flujo de Upgrade Stripe (RESUELTO)
### Consistencia de Datos de Pago (RESUELTO)
### Facturas PDF Personalizadas (VERIFICADO)
### Bug Contable Alquileres Pendientes (CORREGIDO)
### Devoluciones Recientes (CORREGIDO)
### Método de Pago Bloqueado en Devoluciones (CORREGIDO)
### Formato Ticket Térmico Universal (CORREGIDO)
### Días a Descontar movido a Devoluciones (CORREGIDO - Feb 2026)
### Migración a MongoDB Atlas (COMPLETADO - Feb 2026)
### Stripe migrado a LIVE mode (COMPLETADO - Feb 2026)
- Claves rk_live + pk_live configuradas
- Productos/precios recreados en LIVE
- Webhook en skiflowrental.com/api/webhook/stripe-billing
### Bug banner Trial tras cambio manual de plan (CORREGIDO - Feb 2026)
- Backend: update_store sincroniza plan_type + limpia campos trial + aplica límites
- Frontend: TrialBanner usa doble condición (is_trial Y plan_type === "trial")
- Migración de datos: 4 stores con plan_type desincronizado corregidos

## Credenciales de Test
- Super Admin: admin_master / admin123
- Regular Admin: admin@test.com / admin123

## Tareas Pendientes
- [ ] Sidebar colapsable (P1)
- [ ] Actualizar número de WhatsApp en Support.jsx (placeholder: 34600000000)
