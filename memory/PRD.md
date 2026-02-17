# SkiFlow Rental - PRD

## Producto
Aplicacion SaaS de gestión de alquileres de equipos de esquí y deportes de nieve.

## Arquitectura
- **Backend:** FastAPI (Python) + MongoDB
- **Frontend:** React + Shadcn/UI
- **Pagos:** Stripe Billing
- **Email:** Postmark
- **PDF:** ReportLab
- **Impresión:** Tickets térmicos 80mm via window.print()

## Requisitos Completados

### Flujo de Upgrade Stripe (RESUELTO)
### Consistencia de Datos de Pago (RESUELTO)
### Facturas PDF Personalizadas (VERIFICADO)

### Bug Contable Alquileres Pendientes (CORREGIDO)
- 4 capas de protección frontend+backend

### Devoluciones Recientes (CORREGIDO)
- Faltaba timedelta en import

### Método de Pago Bloqueado en Devoluciones (CORREGIDO)
- 3 modales bloqueados + backend fuerza método original

### Formato Ticket Térmico (CORREGIDO)
- @page { size: 80mm auto; margin: 0 }
- Font: Courier New monospace, 12px
- Container: 72mm con margen de seguridad
- Separadores dashed, tablas sin bordes
- Precios alineados a la derecha

## Credenciales de Test
- Super Admin: admin_master / admin123
- Regular Admin: admin@test.com / admin123

## Tareas Pendientes
- [ ] Pop-up de intento de salida (P2)
