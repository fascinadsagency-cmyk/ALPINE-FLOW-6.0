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

### Bug Timezone en Modal de Extensión (CORREGIDO - Feb 2026)
- `openExtendModal` usaba `new Date(rental.end_date)` que parseaba datetime sin timezone como LOCAL
- Fix: UTC-safe arithmetic `Date.UTC(eyr, emo-1, edy+1)` para calcular end_date+1 correctamente
- El date picker ahora muestra la fecha correcta (+1 día desde el end_date actual)
- El atributo `min` del input de fecha usa `extendNewEndDate` (correcto) en lugar del end_date crudo

### Bug Stale Closure en calculateExtensionPreview (CORREGIDO - Feb 2026)
- La función usaba `extendNewEndDate` del closure (stale) en lugar del parámetro pasado
- Fix: `calculateExtensionPreview` acepta `endDate` como parámetro explícito
- `openExtendModal` pasa `newEnd` al llamar a `calculateExtensionPreview`
- `handleExtendDateChange` pasa `newDate` al llamar a `calculateExtensionPreview`

### Preview no se actualizaba al desmarcar items (CORREGIDO - Feb 2026)
- `toggleExtendBarcode` y `togglePackGroup` no recalculaban el preview
- Fix: Ambas funciones ahora llaman a `calculateExtensionPreview` con los nuevos barcodes

### extendMixedPayment no se reseteaba al abrir modal (CORREGIDO - Feb 2026)
- Al abrir el modal, `extendMixedPayment` mantenía estado de sesión anterior
- Fix: `openExtendModal` ahora resetea `extendMixedPayment` a `{isValid: false, ...}` 

### Mejor manejo de errores en processExtension (CORREGIDO - Feb 2026)
- El catch mostraba mensaje genérico en lugar del error real del backend
- Fix: Extrae `error.response?.data?.detail` si es string, si no usa `error.message`

### Chequeo de sesión de caja duplicado en extend-items (CORREGIDO - Feb 2026)
- Backend validaba la sesión de caja DOS VECES, con riesgo de estado inconsistente
- Fix: La segunda validación redundante eliminada; se reutiliza la sesión del primer check

### Login Super Admin y Gestión de Tiendas (CORREGIDO - Feb 2026)
- **Problema**: Super Admin `soporte@skiflowrental.com` no podía iniciar sesión en producción
- **Causa raíz**: Los campos `password` y `hashed_password` en MongoDB tenían hashes distintos. El código de login usa `password` primero, que era incorrecto
- **Fix**: Reset directo en MongoDB sincronizando ambos campos con el mismo hash bcrypt para `admin123`
- **Verificado**: Login funciona, role=super_admin, acceso al dashboard correcto

### Creación de Tiendas con Credenciales Visibles (MEJORADO - Feb 2026)
- Backend: Si se proporciona `contact_email`, se usa como username del admin (en lugar de auto-generar)
- Backend: `admin_credentials` ahora incluido en `StoreResponse` Pydantic (bug fix: Pydantic lo filtraba)
- Frontend: Modal de credenciales post-creación mostrando usuario + contraseña + botones de copia
- La etiqueta del campo email indica claramente que será el usuario de acceso del admin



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

### Chatbot de Soporte IA (COMPLETADO - Feb 2026)
- Endpoint: POST /api/support-chat
- Usa OpenAI GPT-4o-mini via emergentintegrations
- **App Map dinámico**: Extraído automáticamente del código fuente
- Archivo: /app/backend/skiflow_app_map.py contiene documentación completa
- System prompt estricto con base de conocimiento REAL de SkiFlow
- NO usa initial_messages (bug en librería) - contexto via mensaje
- Historial persistente en MongoDB (collection: support_chats)
- Límite de 6 mensajes de contexto para control de tokens
- Temperature 0.0 para respuestas determinísticas
- UI en /soporte con chat integrado

## Credenciales de Test
- Super Admin: soporte@skiflowrental.com / admin123
- Regular Admin: admin@test.com / admin123

### Sistema de Tickets de Soporte (COMPLETADO - Feb 2026)
- Frontend: Formulario integrado en /soporte (sin mailto:)
- Campos: Tipo de incidencia (select), Descripción (textarea)
- Datos automáticos: Nombre tienda, email usuario, rol, plan
- Backend: POST /api/support/ticket
- Email automático a soporte@skiflowrental.com via Postmark
- Tickets guardados en MongoDB (collection: support_tickets)
- Feedback visual con mensaje de éxito

### Bug Crítico Extensión de Alquileres (CORREGIDO - Feb 2026)
- **Problema**: Al extender un alquiler tras devolución parcial con reembolso, el sistema cobraba €0 o montos incorrectos
- **Causa raíz**: Cálculo antiguo: `difference = price_new_days - price_old_days` no consideraba el `paid_amount` reducido tras reembolsos
- **Solución implementada**: Cálculo proporcional:
  1. `price_old_days` = tarifa(items_activos, días_antiguos)
  2. `price_all_old` = tarifa(todos_items, días_antiguos)
  3. `paid_for_active` = paid_amount × (price_old_days / price_all_old)
  4. `difference` = max(0, price_new_days - paid_for_active)
- **Archivos modificados**: backend/routes/rentals.py (extend-items + calculate-extension endpoints)
- **Testing**: 100% pass - 14/14 tests (iteration_94.json)

## Tareas Pendientes
- [ ] Sidebar colapsable (P1)
- [ ] Actualizar número de WhatsApp en Support.jsx (placeholder: 34600000000)

### Gestión de Perfil y Contraseña (MEJORADO - Feb 2026)
- **Problema**: Cambio de contraseña no "aplicaba" (logout forzado confuso). "Nombre de Usuario" era el login y cambiarlo rompía el acceso.
- **Fix**: Añadido campo `display_name` separado del `username` (login). Solo super_admin puede cambiar el email de acceso. Cambio de contraseña aplica sin forzar logout.
- **Modelo**: `UserResponse` y `ProfileUpdateRequest` actualizados con `display_name`.

- **Flujo**: Login → "¿Olvidaste tu contraseña?" → formulario inline → email con token → `/reset-password/:token` → nueva contraseña
- **Backend**: `POST /api/auth/forgot-password` + `POST /api/auth/reset-password` en `auth.py`
- **Email**: Template `password_reset` en MongoDB, enviado via Postmark
- **Seguridad**: Token único por usuario, expira en 1h, un solo uso, sin enumerar usuarios

### Límites TRIAL Ilimitados (CORREGIDO - Feb 2026)
- **Problema**: Tiendas creadas como TRIAL recibían límites del plan Basic (5 usuarios, 1000 artículos, 5000 clientes)
- **Causas**: (1) backend usaba valores del form en lugar de PLAN_LIMITS, (2) GET stores usaba `plan` en lugar de `plan || plan_type`, (3) `get_plan_limits` permitía que settings sobreescribieran trial con valores bajos
- **Fix**: Backend POST create_store usa PLAN_LIMITS por plan; GET stores identifica correctamente trial; `get_plan_limits` retorna trial ilimitado ignorando settings; UI muestra "∞" para valores ilimitados

### Bug Crítico Extensión de Alquileres (CORREGIDO - Feb 2026)
- **Problema**: Al extender un alquiler tras devolución parcial con reembolso, el sistema cobraba €0 o montos incorrectos
- **Causa raíz**: Cálculo antiguo: `difference = price_new_days - price_old_days` no consideraba el `paid_amount` reducido tras reembolsos
- **Solución implementada**: 
  1. Cálculo proporcional usando `unit_price` y `item_days` almacenados en el ticket
  2. `daily_rate = unit_price / item_days` × nuevos días para cada item
  3. `paid_for_active` = paid_amount × (tariff_active / tariff_all)
  4. `difference` = max(0, price_new_days - paid_for_active)
- **UI mejorada**: Modal de extensión más compacto (max-w-2xl), checkboxes en grid 2 columnas
- **Archivos modificados**: backend/routes/rentals.py (extend-items + calculate-extension), frontend/ActiveRentals.jsx
- **Testing**: Validado con curl - cálculos correctos

### Sistema Reservas Online - API REST Universal (ACTUALIZADO - Feb 2026)
- **Pivote a API agnóstica**: Eliminadas referencias específicas a WooCommerce/Shopify
- Endpoint universal compatible con cualquier plataforma: Wix, Squarespace, Webflow, WordPress, código custom, Zapier, Make, n8n
- Esquema JSON estandarizado con campos universales (`customer_name`, `items`, etc.)
- Compatibilidad retroactiva con campos legacy (`client_name`, `categories`, etc.)
- Documentación interactiva en panel con ejemplos cURL y JavaScript Fetch
- Sección No-Code para integración con Zapier/Make sin programación
- API Key management: generar, listar (prefijo visible, hash en DB), revocar
- POST /api/v1/external-bookings: endpoint público con Bearer auth
- /reservas-online: sala de espera con buscador
- Testing: 100% pass - 32/32 tests (iteration_92.json)
### Rediseño Premium Landing Page (COMPLETADO - Feb 2026)
- Capturas reales de la app: mockup-inventario.png, mockup-alquiler.png, mockup-dashboard.png
- Mockups en frames de navegador (chrome oscuro, traffic lights, URL bar)
- Sección Features con glassmorphism en fondo navy oscuro (#0f172a)
- 3 mockups flotantes con animaciones CSS (animate-float / delayed / slow)
- Scroll reveal (IntersectionObserver fade-in-up) en todos los bloques
- Stats section con backdrop-blur-xl sobre gradiente
- Texto y paleta de colores intactos (cero cambios)
- Testing: 100% pass (iteration_91.json)
