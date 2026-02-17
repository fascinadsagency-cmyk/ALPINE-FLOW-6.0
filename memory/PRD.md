# SkiFlow Rental - PRD

## Producto
Aplicacion SaaS de gestion de alquileres de equipos (esqui, snowboard, etc.)

## Arquitectura
- **Backend:** FastAPI (Python) con MongoDB (Motor)
- **Frontend:** React con Shadcn/UI
- **Pagos:** Stripe Billing (SDK nativo)
- **Email:** Postmark (transaccional)
- **Auth:** JWT custom + multi-tenant via store_id

## Estructura del Backend (Refactorizado 17 Feb 2026)
```
backend/
├── server.py           # 186 lines - App setup, CORS, startup/shutdown, cron jobs
├── database.py         # 15 lines  - MongoDB connection, JWT constants
├── models.py           # 748 lines - Todos los modelos Pydantic
├── helpers.py          # 588 lines - Helpers compartidos (auth, plan, tariff, cash, financial)
├── multitenant.py      # 135 lines - Middleware multi-tenant, auth dependencies
├── stripe_billing.py   # 690 lines - Integracion completa con Stripe
├── email_service.py    # 395 lines - Servicio de email con Postmark
├── store_models.py     # 42 lines  - Modelos de tienda
└── routes/
    ├── auth.py          # 360 lines  - Login, registro, perfil, setup tienda
    ├── customers.py     # 719 lines  - CRUD clientes, importacion, exportacion
    ├── inventory.py     # 1845 lines - Items, tipos, tarifas, packs
    ├── rentals.py       # 2061 lines - Alquileres, devoluciones, swaps, extensiones
    ├── cash.py          # 761 lines  - Caja registradora, sesiones, cierres
    ├── maintenance.py   # 307 lines  - Mantenimiento, reparaciones externas
    ├── reports.py       # 302 lines  - Reportes financieros
    ├── dashboard.py     # 830 lines  - Dashboard, lookup, estadisticas
    ├── sources.py       # 200 lines  - Proveedores/fuentes
    ├── settings.py      # 175 lines  - Configuracion tienda, integraciones
    ├── billing.py       # 1194 lines - Planes, suscripciones, Stripe, facturas PDF
    └── superadmin.py    # 1108 lines - Gestion tiendas, planes, equipo, ayuda, fiscal
```

## Funcionalidades Core Implementadas
1. **Multi-tenant:** Aislamiento completo por store_id
2. **Gestion de Alquileres:** Crear, devolver, swap, extender, pago parcial
3. **Inventario:** CRUD items, tipos automaticos, tarifas, packs combinados
4. **Clientes:** CRUD, importacion CSV, datos tecnicos
5. **Caja Registradora:** Sesiones, movimientos, cierres manuales y automaticos
6. **Facturacion:** Stripe Billing, suscripciones, facturas PDF, datos fiscales
7. **Reportes:** Estadisticas diarias, resumen financiero, reconciliacion
8. **Dashboard:** Metricas en tiempo real, alertas, actividad reciente
9. **Email Transaccional:** Bienvenida, recordatorios trial (Postmark)
10. **Super Admin:** Gestion de tiendas, planes, equipo, ayuda

## Credenciales de Prueba
- Super Admin: admin_master / admin123
- Admin Tienda: admin@test.com / admin123
- Stripe Test Card: 4242 4242 4242 4242

## Notas Importantes
- Postmark: Pendiente aprobacion de cuenta para emails a dominios externos
- Stripe: Actualmente configurado con claves de test
- Cierre automatico de caja: Cron job a medianoche cierra sesiones abiertas
- Numeracion facturas: Sincronizada con Stripe, prefijo configurable

## Tareas Completadas
- [x] Cierre automatico de caja a medianoche
- [x] Correccion bugs en swap de articulos
- [x] Bloqueo de devoluciones sin caja abierta
- [x] Persistencia de configuracion de tienda
- [x] Validacion cross-ticket (articulo unico)
- [x] Reparacion emails Postmark
- [x] Integracion completa Stripe (SDK nativo)
- [x] Sincronizacion datos fiscales y facturas
- [x] Numeracion facturas Stripe + prefijo configurable
- [x] Bloqueo datos fiscales post-pago
- [x] **REFACTORIZACION server.py (11,468 -> modular, 17 Feb 2026)**
- [x] **FIX: Cobro proporcional en upgrade de plan (17 Feb 2026)** - Redirige a Stripe Checkout con el importe prorrateado
- [x] **FIX: Trial → Pago no funcionaba (17 Feb 2026)** - Corregido: invoice_prefix duplicado + missing current_plan_name + trial sin suscripción
- [x] **FIX: 3 bugs fiscales críticos (17 Feb 2026)** - Datos fiscales ahora se sincronizan a billing_data, facturas duplicadas eliminadas con upsert+índice, webhook no duplica pagos
- [x] **FIX CRÍTICO: Pagos fantasma en upgrade (17 Feb 2026)** - El código registraba pagos usando nuestra calculación local cuando Stripe cobraba 0€. Ahora usa SOLO `invoice.amount_paid` de Stripe como fuente de verdad. Añadido `trial_end='now'` para suscripciones en trial. Eliminados 4 pagos fantasma de la DB.
- [x] **FIX: Upgrade cobraba precio total en Checkout (17 Feb 2026)** - El frontend siempre llamaba a /subscription/checkout (precio completo) porque planStatus no contenía has_subscription. Eliminada la bifurcación del frontend: ahora siempre llama a /plan/upgrade y el backend decide el flujo correcto (modify subscription vs new checkout). Corregido también índice de pagos duplicados.
- [x] **FIX: Endpoint GET /admin/payments para panel de admin (17 Feb 2026)** - Creado endpoint que devuelve todos los pagos con nombre de tienda, estadísticas mensuales y resumen de ingresos/IVA. Corregido también el registro de pagos de upgrade para incluir campos de IVA.
- [x] **FIX: Flujo de upgrade usa stripe.Subscription.modify (17 Feb 2026)** - Reemplazado checkout.sessions.create por stripe.subscriptions.update con proration_behavior='always_invoice' y payment_behavior='pending_if_incomplete'. El cobro proporcional se hace automáticamente a la tarjeta guardada o devuelve hosted_invoice_url para 3DS.
- [x] **FIX: 3 bugs UI en página de facturación (17 Feb 2026)** - Insignias POPULAR y descuento ya no se superponen (flex layout), botón upgrade correcto por plan, botón Guardar se oculta cuando billing_locked=true

## Tareas Pendientes
- [ ] Pop-up de intento de salida (P2)
