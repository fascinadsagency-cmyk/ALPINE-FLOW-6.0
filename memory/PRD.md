# SkiFlow Rental - PRD

## Producto
Aplicacion SaaS multi-tenant de gestion de alquileres de material deportivo (esqui, snowboard, etc.)

## Arquitectura
- **Frontend:** React + Shadcn/UI (puerto 3000)
- **Backend:** FastAPI (puerto 8001, prefijo /api)
- **Base de datos:** MongoDB (multi-tenant via store_id)
- **Auth:** JWT con roles (super_admin, admin, staff)

## Funcionalidades Implementadas
- Dashboard con metricas en tiempo real
- Gestion de inventario (CRUD, importacion masiva, codigos de barras)
- Gestion de clientes (CRUD, importacion, busqueda por DNI)
- Gestion de alquileres (creacion, devolucion, cambios de material, ajuste de fechas)
- Alquileres activos con gestion de contrato completo (cambios + ajuste de fecha en un modal)
- Caja registradora con sesiones y movimientos
- Tarifas configurables con packs por dias
- Sistema de facturacion con planes (trial, basic, pro, enterprise)
- Limites de plan (articulos, clientes, usuarios) con modal de upgrade
- Impersonation de tiendas por super_admin
- Reportes y estadisticas

## Planes y Limites
- trial: 50 articulos, 50 clientes, 2 usuarios
- basic: 200 articulos, 500 clientes, 5 usuarios
- pro: 1000 articulos, 5000 clientes, 15 usuarios
- enterprise: ilimitado

## Credenciales de Test
- admin_master / admin123 (super_admin, store 1)
- admin@test.com / admin123 (admin, store 1 - EL ENEBRO)
- prueba_admin (admin, store 2 - PRUEBA)

## Tareas Completadas (Feb 2026)
- [x] Limites de plan (backend + frontend + modal upgrade)
- [x] Bug P0: Impersonation de tiendas por super_admin
- [x] Restauracion boton COBRAR en alquileres pendientes
- [x] Rediseno pagina de facturacion
- [x] Añadido "+ IVA" a precios de planes
- [x] Correccion contraste boton Cancelar en devoluciones
- [x] Bug fix: Dias a descontar en alquileres de 1 dia (max era 0, ahora es total dias)

## Tareas Pendientes
- [ ] Pop-up de intento de salida (P2)
- [ ] Verificar enlace "Gestion de Tiendas" para super_admin (P2)
- [ ] Revision continua de contrastes y consistencia UI

## Archivos Clave
- backend/server.py - API principal
- frontend/src/pages/ActiveRentals.jsx - Alquileres activos y gestion de contrato
- frontend/src/pages/Billing/Billing.jsx - Facturacion
- frontend/src/components/PlanLimitModal.jsx - Modal de limite de plan
- frontend/src/context/AuthContext.jsx - Autenticacion y impersonation
- frontend/src/components/Layout.jsx - Layout principal con sidebar
