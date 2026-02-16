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
- Tarifas configurables con packs por dias (precios escalonados)
- Sistema de facturacion con planes (trial, basic, pro, enterprise)
- Limites de plan (articulos, clientes, usuarios) con modal de upgrade
- Impersonation de tiendas por super_admin
- Reportes y estadisticas
- Desglose de tarifa en modal de cambios (muestra pack, precio original y nuevo)
- Cambio de articulos del mismo tipo sin coste (cambio de talla)

## Sistema de Tarifas y Packs
Las tarifas usan precios escalonados por dia (day_1, day_2, ..., day_10, day_11_plus).
Los packs agrupan tipos de items (ej: esqui + bota) con precios combinados.
El calculo de precios para cambios/devoluciones usa las tarifas reales, NO division lineal.
Funcion compartida en: frontend/src/lib/tariffCalculator.js
Desglose visual: muestra nombre del pack, precio original y nuevo precio

**Logica de Cambio de Articulos:**
- Mismo tipo (ej: bota esqui -> bota esqui) = Delta 0.00 (cambio tecnico/talla)
- Diferente tipo (ej: bota esqui -> bota infantil) = Calcula diferencia de precio

## Credenciales de Test
- admin_master / admin123 (super_admin, store 4 - Gestion Central Pruebas)
- admin@test.com / admin123 (admin, store 1 - EL ENEBRO)

## Tareas Completadas (Feb 2026)
- [x] Limites de plan (backend + frontend + modal upgrade)
- [x] Bug P0: Impersonation de tiendas por super_admin
- [x] Restauracion boton COBRAR en alquileres pendientes
- [x] Rediseno pagina de facturacion
- [x] Anadido "+ IVA" a precios de planes
- [x] Correccion contraste boton Cancelar en devoluciones
- [x] Bug fix: Dias a descontar en alquileres de 1 dia
- [x] Bug fix CRITICO: Calculo de cobros/devoluciones con tarifas reales de packs
- [x] Mejora UX: Desglose de tarifa en modal de cambios (pack + precios)
- [x] Bug fix P0 (15/02): Cambio de articulo del mismo tipo sin coste incorrecto
- [x] Nueva funcionalidad (15/02): Seccion de seguridad "Deshacer Devoluciones" en /devoluciones
- [x] Limpieza UI (15/02): Eliminado filtro por tipo de articulo en pagina de Devoluciones
- [x] Nueva funcionalidad (15/02): Hora de gracia para devoluciones matutinas (configurable por tienda, defecto 10:00)
- [x] Bug fix (15/02): Traduccion completa del Dashboard (todas las cadenas de texto ahora usan el sistema i18n)
- [x] Bug fix P0 (15/02): Aislamiento de datos del super_admin - admin_master ahora asociado a "Gestion Central Pruebas" (store_id=4), no ve datos de EL ENEBRO
- [x] Feature P0 (16/02): Escenario "Familia Fragmentada" - Devoluciones parciales con persistencia en Alquileres Activos
- [x] Bug fix P0 (16/02): Hora de gracia matutina no se respetaba (primer arreglo)
- [x] Bug fix P0 (16/02): Reembolso incorrecto en devoluciones con hora de gracia (segundo arreglo)
- [x] Bug fix P0 (16/02): Integridad financiera - Validacion de caja abierta en TODOS los endpoints financieros
- [x] Bug fix P0 (16/02): Discrepancia dashboard vs pagina de mantenimiento
- [x] Tickets: Contador atomico por tienda (16/02)
- [x] Stripe Billing: Suscripciones anuales con prorrateo (16/02)
- [x] Super Admin: Datos Fiscales + Historial Pagos + Renovacion (16/02)
- [x] Actualizacion de precios con IVA (16/02)
- [x] Etiqueta de descuento "-30% hasta 31 May" en todos los planes de pago
- [x] Registro con plan preseleccionado (16/02)
- [x] Seccion "Dar de Baja" en Facturacion (16/02)
- [x] Sistema de Emails con Postmark (16/02)
- [x] Blindaje facturacion (16/02)
- [x] Editor WYSIWYG para emails (16/02)
- [x] Apariencia de Factura Stripe (16/02)
- [x] Bug fix (16/02): Devolucion con importe cero - no imprimir ticket
- [x] **Bug fix P0 (16/02): Flujo de cobro en modificacion de alquileres activos**
  - Corregido: Al descontar dias, el sistema mostraba solo "Registrar Credito"
  - Ahora muestra 3 opciones: Efectivo, Tarjeta, Pendiente
  - Efectivo/Tarjeta: reembolso inmediato con movimiento de caja
  - Pendiente: credito diferido a la devolucion final (pending_refund)
  - Returns.jsx: calculo de liquidacion incluye pending_refund
  - Backend: RentalResponse actualizado con campos de descuento
  - Verificado: 6/6 tests backend + todas las verificaciones UI (iteration_62.json)
- [x] **Bug fix CRITICO (16/02): Movimientos de caja en devoluciones**
  - Causa: Multiples endpoints que crean cash_movements NO incluian store_id
  - El GET /api/cash/movements filtra por store_id, haciendo los movimientos invisibles
  - Corregidos los 19 puntos de insert_one() para incluir store_id
  - Reparados 45 movimientos huerfanos en la base de datos
  - Verificado: 431/431 movimientos tienen store_id (iteration_64.json)
  - Corregido: Al ampliar fecha en entrega parcial, incluia items devueltos en el calculo
  - Ahora solo calcula con items activos (no devueltos) usando tarifas de packs
  - Backend: calculate-extension y extend-items filtran items devueltos
  - Frontend: Fallback lineal usa activeItemsCost en vez de paid_amount
  - UI: Indicador "Entrega parcial: X activos de Y total" en modal de cambios
  - Verificado: 14/14 tests backend (iteration_63.json)
- [x] **Cierre Automatico de Caja a Medianoche (16/02)**
  - Funcion auto_close_stale_sessions() cierra sesiones abiertas de dias anteriores
  - Crea registros en cash_closings con is_auto_closed=true y closed_by="SISTEMA"
  - Se ejecuta: al iniciar servidor, antes de abrir nueva caja, y cron a medianoche
  - Migrado store_id a todos los registros de cash_closings (62/62)
  - Frontend: Badge "Auto" en ambar en historial de cierres
  - Verificado: 8/8 tests backend + frontend (iteration_65.json)
- [x] **Bug fix P0 (16/02): Swap de mismo tipo rompe pack**
  - Causa: central-swap no consideraba packs - usaba category=STANDARD y calculaba delta individual
  - Fix backend: is_same_type fuerza delta=0 y copia toda la metadata del item original
  - Fix frontend: calculateSwapPriceDelta y calculateChangeItemSwapDelta retornan 0 para mismo tipo
  - Migrados 3 items con category=STANDARD roto en la base de datos
  - Pack pricing sigue funcionando correctamente tras swap (calculate_tariff_price_backend usa item_types)
  - Verificado: 8/8 tests backend (iteration_66.json)

## Sistema de Deshacer Devoluciones
Nueva seccion de seguridad en la pagina de Devoluciones:
- **Ubicacion:** Al final de la pagina, despues de las tablas de "Pendientes de Hoy" y "Otras Devoluciones"
- **Titulo:** "HISTORIAL DE DEVOLUCIONES RECIENTES (Sesion Actual)"
- **Ventana temporal:** Ultimas 12 horas
- **Columnas:** Hora, ID Alquiler, Cliente, Articulos, Movim. Caja, Acciones
- **Boton "Deshacer":** Reactiva el alquiler si todos los items siguen disponibles
- **Verificaciones:**
  - Si hay movimientos de caja asociados, muestra modal de confirmacion
  - Si algun item ya fue re-alquilado, bloquea la operacion con mensaje de error
- **Endpoints:**
  - GET /api/rentals/recent/completed - Obtiene devoluciones recientes
  - POST /api/rentals/{id}/undo-return - Deshace una devolucion

## Hora de Gracia para Devoluciones Matutinas
Configuracion por tienda de la hora limite para devolver sin recargo al dia siguiente.
- **Control:** Selector rapido en pagina de Devoluciones (08:00 - 12:00, intervalos de 30 min)
- **Logica:** Se calcula rawDaysOverdue (today vs endDate). Si antes de gracia y hay retraso, se descuenta 1 dia de retraso (no se ajusta la fecha)
- **Almacenamiento:** stores.settings.return_grace_hour (defecto: "10:00")
- **Endpoints:**
  - GET /api/settings - Incluye return_grace_hour
  - PUT /api/settings/return-grace-hour - Actualiza solo la hora de gracia

## Tareas Pendientes
- [ ] Refactorizacion urgente de server.py (8000+ lineas -> modulos APIRouter)
- [ ] Pop-up de intento de salida (P2)
- [ ] Verificar enlace "Gestion de Tiendas" para super_admin (P2)
- [ ] Revision continua de contrastes y consistencia UI

## Archivos Clave
- backend/server.py - API principal
- frontend/src/pages/ActiveRentals.jsx - Alquileres activos y gestion de contrato
- frontend/src/pages/Returns.jsx - Devoluciones con calculo de liquidacion
- frontend/src/lib/tariffCalculator.js - Calculo de precios con tarifas escalonadas (compartido)
- frontend/src/pages/Billing/Billing.jsx - Facturacion
- frontend/src/components/PlanLimitModal.jsx - Modal de limite de plan
- backend/email_service.py - Servicio de emails con Postmark
- backend/stripe_billing.py - Integracion con Stripe Billing
