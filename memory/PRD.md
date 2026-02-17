# SkiFlow Rental - PRD

## Producto
Aplicacion SaaS de gestión de alquileres de equipos de esquí y deportes de nieve.

## Arquitectura
- Backend: FastAPI (Python) + MongoDB
- Frontend: React + Shadcn/UI
- Pagos: Stripe Billing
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
- ELIMINADO de modal "Cambios" en Alquileres Activos
- AÑADIDO en panel izquierdo de Devoluciones (junto a Periodo/Total)
- Controles +/- con cálculo en tiempo real (precio/día x días descontados)
- El crédito se integra en el cálculo de liquidación al procesar la devolución
- Se resetea al cargar nuevo contrato o cerrar modal

## Credenciales de Test
- Super Admin: admin_master / admin123
- Regular Admin: admin@test.com / admin123

## Tareas Pendientes
- [ ] Pop-up de intento de salida (P2)
