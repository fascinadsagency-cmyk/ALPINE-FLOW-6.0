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
- Mismo tipo (ej: bota esqui → bota esqui) = Delta €0.00 (cambio tecnico/talla)
- Diferente tipo (ej: bota esqui → bota infantil) = Calcula diferencia de precio

## Credenciales de Test
- admin_master / admin123 (super_admin, store 4 - Gestión Central Pruebas)
- admin@test.com / admin123 (admin, store 1 - EL ENEBRO)

## Tareas Completadas (Feb 2026)
- [x] Limites de plan (backend + frontend + modal upgrade)
- [x] Bug P0: Impersonation de tiendas por super_admin
- [x] Restauracion boton COBRAR en alquileres pendientes
- [x] Rediseno pagina de facturacion
- [x] Añadido "+ IVA" a precios de planes
- [x] Correccion contraste boton Cancelar en devoluciones
- [x] Bug fix: Dias a descontar en alquileres de 1 dia
- [x] Bug fix CRITICO: Calculo de cobros/devoluciones con tarifas reales de packs
- [x] Mejora UX: Desglose de tarifa en modal de cambios (pack + precios)
- [x] Bug fix P0 (15/02): Cambio de articulo del mismo tipo sin coste incorrecto
- [x] Nueva funcionalidad (15/02): Seccion de seguridad "Deshacer Devoluciones" en /devoluciones
- [x] Limpieza UI (15/02): Eliminado filtro por tipo de articulo en pagina de Devoluciones
- [x] Nueva funcionalidad (15/02): Hora de gracia para devoluciones matutinas (configurable por tienda, defecto 10:00)
- [x] Bug fix (15/02): Traduccion completa del Dashboard (todas las cadenas de texto ahora usan el sistema i18n)
- [x] Bug fix P0 (15/02): Aislamiento de datos del super_admin - admin_master ahora asociado a "Gestión Central Pruebas" (store_id=4), no ve datos de EL ENEBRO
- [x] Feature P0 (16/02): Escenario "Familia Fragmentada" - Devoluciones parciales con persistencia en Alquileres Activos
  - Estado híbrido: partial/active/completed basado en agregación de items
  - Badge "Parcialmente Devuelto" con contador X/Y artículos
  - Popover muestra estado individual por item (Devuelto/Alquilado)
  - Extensión de items pendientes con cálculo de tarifas escalonadas (no multiplicación simple)
  - Endpoints: POST /api/rentals/{id}/extend-items, POST /api/rentals/{id}/calculate-extension
  - Devoluciones muestra sección "Ya devueltos" dimmed para items previamente devueltos
- [x] Bug fix P0 (16/02): Hora de gracia matutina no se respetaba (primer arreglo)
  - Backend: days_overdue en pending returns ahora aplica grace hour antes de calcular
- [x] Bug fix P0 (16/02): Reembolso incorrecto en devoluciones con hora de gracia (segundo arreglo)
  - Causa raíz: la lógica anterior ajustaba la FECHA de devolución (effectiveReturnDate - 1 día), lo que causaba daysUsed < daysPaid cuando se devolvía en fecha o al día siguiente
  - Solución: ahora se calcula rawDaysOverdue (today vs endDate) y se descuenta 1 día de RETRASO si antes de hora de gracia. No se ajusta la fecha
  - Verificado con 8 casos unitarios + 19 tests E2E (iteration_51.json)
- [x] Bug fix P0 (16/02): Integridad financiera - Validación de caja abierta en TODOS los endpoints financieros
  - Backend: 7 endpoints ahora validan sesión de caja ANTES de modificar datos (payment, cash/movements, modify-duration, central-swap, refund, deliver-external-repair, extend-items)
  - Frontend: Utilidad `requireCashSession()` pre-valida en Returns, ActiveRentals y Maintenance antes de operaciones con dinero
  - Corregido orden en: central_swap (silenciaba fallo), process_refund/deliver_external_repair/add_items (modificaban datos antes de validar)
  - Verificado con 10 tests E2E (iteration_52.json)

## Sistema de Deshacer Devoluciones
Nueva seccion de seguridad en la pagina de Devoluciones:
- **Ubicacion:** Al final de la pagina, despues de las tablas de "Pendientes de Hoy" y "Otras Devoluciones"
- **Titulo:** "HISTORIAL DE DEVOLUCIONES RECIENTES (Sesión Actual)"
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
- **Logica:** Se calcula rawDaysOverdue (today vs endDate). Si antes de gracia y hay retraso, se descuenta 1 día de retraso (no se ajusta la fecha)
- **Almacenamiento:** stores.settings.return_grace_hour (defecto: "10:00")
- **Endpoints:**
  - GET /api/settings - Incluye return_grace_hour
  - PUT /api/settings/return-grace-hour - Actualiza solo la hora de gracia

- [x] Bug fix P0 (16/02): Discrepancia dashboard vs pagina de mantenimiento
  - Causa raíz: Dashboard query usaba `$gte: [$days_used, $maintenance_interval]` sin verificar `maintenance_interval > 0`. Items sin esos campos (null >= null = true en MongoDB) se incluían erróneamente como "necesitan mantenimiento"
  - Solución: Añadido `$gt: [$maintenance_interval, 0]` a la consulta del dashboard (misma condición que usa el endpoint fleet)
  - Verificado con 12 tests backend (iteration_53.json)
- [x] Tickets: Contador atómico por tienda (16/02)
  - `get_next_operation_number(store_id)` usa `find_one_and_update` + `$inc` atómico de MongoDB
  - Contador independiente por tienda: clave `operation_number_store_{store_id}` en colección `counters`
  - Eliminados todos los fallbacks de generación de nº ticket en frontend (Date.now())
  - CSS @media print: reducido padding para eliminar espacio en blanco superior del ticket
  - Reimpresión desde historial de caja unificada con printMovementTicket
  - Verificado con 11 tests (iteration_54.json) - incluyendo 5 requests paralelos sin duplicados
- [x] Stripe Billing: Suscripciones anuales con prorrateo (16/02)
  - Módulo stripe_billing.py: Productos/Precios sincronizados en Stripe al arrancar
  - Checkout en modo subscription con IVA 21% via Tax Rate de Stripe
  - Upgrade con prorrateo automático via stripe.Subscription.modify()
  - Cancelación al final del periodo (cancel_at_period_end)
  - Webhooks: checkout.session.completed, subscription.updated/deleted, invoice.paid/payment_failed
  - Frontend: Billing.jsx y PlanSelection.jsx actualizados con desglose IVA y flujo de suscripción
  - Bug fix: Usernames no-email (ej: prueba_2_admin) ya no crashean al crear Customer en Stripe
  - Verificado con 18 tests backend + frontend (iteration_55.json)
- [x] Super Admin: Datos Fiscales + Historial Pagos + Renovación (16/02)
  - Datos Fiscales editables desde panel super admin (Razón Social, CIF, Dirección, Email, Teléfono)
  - Los datos se guardan en MongoDB y se usan en todas las facturas PDF
  - Historial de pagos de TODAS las tiendas con resumen (Ingresos, Base, IVA, Total) + estadísticas mensuales
  - Fecha de próxima renovación de suscripción en cada tarjeta de tienda (con CalendarClock icon)
  - Verificado con 10 tests backend + frontend UI (iteration_56.json)

## Tareas Completadas (16/02 - continuación)
- [x] Actualización de precios con IVA (16/02): Landing, PlanSelection y Billing muestran "+ IVA (21%) = X €/año"
- [x] Etiqueta de descuento "-30% hasta 31 May" en todos los planes de pago (3 páginas)
- [x] Botón Enterprise cambiado de "CONTACTAR" a "CONTRATAR" en Landing Page
- [x] Verificado con testing agent: 100% tests pasados (iteration_57.json)
- [x] Registro con plan preseleccionado (16/02): Botones CONTRATAR → /register?plan=X, registro redirige a Stripe con 14 días trial
- [x] Sección "Dar de Baja" en Facturación (16/02): Sección dedicada con diálogo de confirmación, cancelación Stripe o downgrade a trial
- [x] Endpoint /subscription/downgrade-to-trial para tiendas sin suscripción Stripe
- [x] Endpoint /subscription/checkout acepta trial_days para periodo de prueba
- [x] Verificado con testing agent: 100% tests pasados (iteration_58.json)
- [x] Sistema de Emails con Postmark (16/02): 4 plantillas transaccionales (welcome_saas, subscription_upgraded, invoice_paid, payment_failed)
- [x] Panel Super Admin - Pestaña "Gestión de Emails": lista, editor HTML con variables, vista previa, toggle activo/desactivado, envío de prueba
- [x] EmailService backend: carga template de MongoDB, sustituye variables {{...}}, envía vía Postmark, loguea envíos
- [x] Hooks automáticos: email de bienvenida al registrarse, invoice_paid y payment_failed en Stripe webhooks
- [x] Plantilla trial_ending_reminder + cron diario automático + trigger manual para super_admin
- [x] Verificado con testing agent: 100% tests pasados (iteration_59.json)
- [x] Blindaje facturación (16/02): Stripe Checkout con tax_id_collection, billing_address_collection, customer_update
- [x] Webhook sincroniza datos fiscales de Stripe Customer → stores + billing_locked=true
- [x] Backend rechaza PUT /billing/data con 403 si billing_locked=true
- [x] Frontend: inputs disabled + mensaje candado cuando billing_locked=true
- [x] Verificado con testing agent: 100% tests pasados (iteration_60.json)
- [x] Editor WYSIWYG (16/02): Textarea HTML reemplazado por React-Quill con barra de formato (negritas, listas, enlaces, colores)
- [x] Upload logo cabecera: Input para subir JPG/PNG (max 2MB), se incrusta automáticamente en el header del email
- [x] Vista previa con logo integrado y contenido renderizado
- [x] Apariencia de Factura Stripe (16/02): Color picker, upload logo (→ Stripe Files API), pie de página/notas legales
- [x] Sincronización automática con Stripe Account API (branding.primary_color, branding.icon, invoices.default_footer)
- [x] Verificado con testing agent: 100% tests pasados 15/15 backend + UI completa (iteration_61.json)

## Tareas Pendientes
- [ ] Pop-up de intento de salida (P2)
- [ ] Verificar enlace "Gestion de Tiendas" para super_admin (P2)
- [ ] Revision continua de contrastes y consistencia UI

## Archivos Clave
- backend/server.py - API principal
- frontend/src/pages/ActiveRentals.jsx - Alquileres activos y gestion de contrato (linea ~1097: calculateChangeItemSwapDelta)
- frontend/src/pages/Returns.jsx - Devoluciones con calculo de liquidacion (linea ~557: calculateItemSwapDelta)
- frontend/src/lib/tariffCalculator.js - Calculo de precios con tarifas escalonadas (compartido)
- frontend/src/pages/Billing/Billing.jsx - Facturacion
- frontend/src/components/PlanLimitModal.jsx - Modal de limite de plan
