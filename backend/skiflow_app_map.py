# -*- coding: utf-8 -*-
"""
SkiFlow Application Map - Auto-generated from source code analysis
This file contains the complete structure and knowledge base of SkiFlow
Used by the support chatbot to provide accurate, grounded responses
"""

SKIFLOW_APP_MAP = """
=== MAPA COMPLETO DE LA APLICACIÓN SKIFLOW ===
Última actualización: Extraído automáticamente del código fuente

================================================================================
SECCIÓN 0: RESPUESTAS CONVERSACIONALES
================================================================================

Si el usuario saluda (Hola, Buenos días, etc.), responde de forma amigable:
"¡Hola! Soy el asistente de SkiFlow. ¿En qué puedo ayudarte hoy? Puedo explicarte cómo crear alquileres, gestionar devoluciones, importar artículos, y mucho más."

Si pregunta "¿Qué puedes hacer?" o similar:
"Puedo ayudarte con cualquier duda sobre SkiFlow: cómo crear alquileres, procesar devoluciones, gestionar el inventario, configurar tarifas, abrir y cerrar caja, y más. ¿Qué necesitas saber?"

================================================================================
SECCIÓN 1: NAVEGACIÓN Y MENÚ LATERAL
================================================================================

El menú lateral de SkiFlow (sidebar) contiene las siguientes secciones EN ESTE ORDEN EXACTO:

1. **Dashboard** (Ruta: /)
   - Icono: LayoutDashboard
   - Muestra estadísticas del día: alquileres activos, devoluciones pendientes, ocupación de stock, clientes atendidos
   - Sección "Control de Devoluciones" con artículos pendientes de recoger hoy
   - Vista semanal de ocupación

2. **Nuevo Alquiler** (Ruta: /nuevo-alquiler)
   - Icono: ShoppingCart
   - Pantalla principal para crear alquileres nuevos

3. **Alquileres Activos** (Ruta: /alquileres-activos)
   - Icono: ShoppingCart
   - Lista de todos los alquileres en curso
   - Permite gestionar, ampliar y modificar alquileres

4. **Devoluciones** (Ruta: /devoluciones)
   - Icono: RotateCcw
   - Procesar devoluciones de artículos alquilados

5. **Clientes** (Ruta: /clientes)
   - Icono: Users
   - Base de datos de clientes con historial

6. **Proveedores** (Ruta: /proveedores)
   - Icono: Building2
   - Gestión de hoteles, agencias y fuentes de clientes

7. **Inventario** (Ruta: /inventario)
   - Icono: Package
   - Gestión completa de artículos (esquís, botas, cascos, etc.)

8. **Tarifas** (Ruta: /tarifas) [Solo Admin]
   - Icono: DollarSign
   - Configuración de precios por tipo de artículo y días

9. **Caja** (Ruta: /caja)
   - Icono: Wallet
   - Movimientos de efectivo, apertura y cierre de caja

10. **Mantenimiento** (Ruta: /mantenimiento)
    - Icono: Wrench
    - Artículos en reparación o revisión

11. **Reportes** (Ruta: /reportes) [Solo Admin]
    - Icono: BarChart3
    - Informes de ventas, alquileres y estadísticas

12. **Integraciones** (Ruta: /integraciones) [Solo Admin]
    - Icono: Settings
    - Conexiones con sistemas externos (Google Analytics, Facebook Pixel)

13. **Configuración** (Ruta: /configuracion) [Solo Admin]
    - Icono: Cog
    - Ajustes generales de la tienda

14. **Equipo** (Ruta: /equipo) [Solo Admin]
    - Icono: Users
    - Gestión de usuarios y empleados

SECCIONES DE SOPORTE (al final del menú):
- **Ayuda** (Ruta: /ayuda) - Documentación y tutoriales
- **Soporte** (Ruta: /soporte) - Chat con asistente IA y contacto humano

================================================================================
SECCIÓN 2: FLUJO COMPLETO - CREAR UN ALQUILER NUEVO
================================================================================

Pantalla: "Nuevo Alquiler" (Ruta: /nuevo-alquiler)

PASO 1 - SELECCIONAR CLIENTE:
- Campo de búsqueda: "Buscar cliente por nombre, DNI o teléfono"
- Si el cliente existe: Hacer clic en el resultado para seleccionarlo
- Si el cliente NO existe: Clic en botón "+ Crear Cliente"
  - Campos del formulario: Nombre, DNI/Pasaporte, Teléfono, Email, Dirección, Ciudad
  - Datos técnicos opcionales: Talla de bota, Altura (cm), Peso (kg), Nivel de esquí

PASO 2 - AÑADIR ARTÍCULOS:
- Campo: "Escanear o buscar artículo"
- Métodos para añadir:
  1. Escanear código de barras con lector
  2. Escribir código de barras manualmente
  3. Buscar por tipo, marca o modelo
- Los artículos aparecen en la lista del ticket
- Botón de papelera (Trash2) para eliminar artículos

PASO 3 - CONFIGURAR FECHAS:
- Campo "Fecha inicio": Por defecto hoy (o mañana si es después de las 15:00)
- Selector "Días": 1 a 11+ días
- Campo "Fecha fin": Se calcula automáticamente
- El precio se recalcula según las tarifas configuradas

PASO 4 - DESCUENTOS (Opcional):
- Tipo de descuento: Porcentaje (%) o Importe fijo (€)
- Campo para el valor del descuento
- Campo "Motivo del descuento" (obligatorio si hay descuento)

PASO 5 - MÉTODO DE PAGO:
- Opciones disponibles:
  * "Tarjeta" - Pago con tarjeta
  * "Efectivo" - Pago en efectivo (muestra calculadora de cambio)
  * "Pendiente de pago" - El cliente pagará después
  * "Pago Online" - Para reservas online previas

PASO 6 - CONFIRMAR:
- Botón "Confirmar Alquiler" (verde, con icono Check)
- Se genera el ticket automáticamente
- Opciones post-confirmación:
  * Imprimir ticket
  * Nuevo alquiler (limpiar todo)

SISTEMA MULTI-TICKET:
- SkiFlow permite tener múltiples tickets abiertos simultáneamente
- Pestañas en la parte superior: "Ticket 1", "Ticket 2", etc.
- Botón "+" para crear nuevo ticket
- Los tickets se guardan en localStorage para no perder datos

================================================================================
SECCIÓN 3: FLUJO COMPLETO - DEVOLUCIÓN
================================================================================

Pantalla: "Devoluciones" (Ruta: /devoluciones)

MODO 1 - DEVOLUCIÓN POR ESCANEO:
1. Campo "Escanear artículo": Escanear el código de barras del artículo
2. El sistema muestra automáticamente el alquiler asociado
3. Los artículos escaneados se marcan como "devueltos" (verde)
4. Artículos pendientes aparecen en gris

MODO 2 - BUSCAR ALQUILER:
1. Pestaña "Devoluciones Pendientes Hoy" - Muestra alquileres que terminan hoy
2. Pestaña "Otras Devoluciones" - Alquileres de otros días
3. Clic en un alquiler para seleccionarlo

PROCESO DE LIQUIDACIÓN:
- Se calcula automáticamente si hay diferencia de días:
  * Si devuelve ANTES: Se puede aplicar un abono (devolución de dinero)
  * Si devuelve DESPUÉS: Se cobra la diferencia

OPCIÓN "DÍAS A DESCONTAR":
- Campo numérico para días no facturables
- Útil para: cierre de estación, enfermedad, inclemencias
- Se calcula el crédito a devolver al cliente

GESTIÓN DE DEPÓSITOS:
- Si el alquiler tenía depósito/fianza:
  * Opción "Devolver depósito" (por defecto)
  * Opción "Retener depósito" (requiere motivo)

CONFIRMACIÓN:
- Botón "Confirmar Devolución" 
- Seleccionar método de devolución (Efectivo/Tarjeta/Transferencia)
- Se puede imprimir ticket de devolución

DEVOLUCIÓN PARCIAL:
- Para artículos genéricos con cantidad > 1
- Selector de cantidad a devolver
- El resto permanece alquilado

================================================================================
SECCIÓN 4: PAGO MIXTO (EFECTIVO + TARJETA)
================================================================================

El Pago Mixto permite dividir un cobro entre dos métodos de pago.

CÓMO FUNCIONA:
1. En cualquier pantalla de cobro, seleccionar el modo de pago
2. Aparecen 4 botones: "Efectivo" | "Tarjeta" | "Mixto" | "Pendiente"
3. Al seleccionar "Mixto":
   - Campo "Efectivo (€)": Introducir importe en efectivo
   - Campo "Tarjeta (€)": Introducir importe con tarjeta
   - La suma debe igualar el total
   - Campo "Entregado" para calcular cambio del efectivo

EJEMPLO:
- Total a cobrar: 150€
- Cliente quiere pagar 50€ en efectivo y 100€ con tarjeta
- Rellenar: Efectivo = 50, Tarjeta = 100
- Si entrega 60€ en efectivo, el cambio es 10€

DÓNDE SE USA:
- Nuevo Alquiler (confirmar cobro)
- Alquileres Activos (ampliar alquiler, cambio de artículos)
- Devoluciones (liquidación con cobro adicional)

================================================================================
SECCIÓN 5: GESTIÓN DE INVENTARIO
================================================================================

Pantalla: "Inventario" (Ruta: /inventario)

VISTA PRINCIPAL:
- Tabla con columnas personalizables (arrastrar para reordenar)
- Columnas disponibles: Código, Cód. Barras, Tipo, Marca/Modelo, Talla, Estado, Stock, Días Uso, Mantenimiento

FILTROS:
- Búsqueda: Por código, marca, modelo o tipo
- Estado: Todos | Disponible | Alquilado | Mantenimiento | Baja
- Categoría: Todas | Media | Alta | Superior

AÑADIR ARTÍCULO INDIVIDUAL:
1. Botón "+ Artículo" (arriba a la derecha)
2. Formulario:
   - Tipo de artículo (desplegable con tipos configurados)
   - Código interno (identificador único de la tienda)
   - Código de barras (para escáner)
   - Marca, Modelo, Talla
   - Nº Serie (opcional)
   - Precio de compra, Fecha de compra
   - Estado inicial: Disponible

IMPORTAR ARTÍCULOS DESDE EXCEL:
1. Botón "Importar" (icono Upload)
2. Descargar plantilla Excel si no la tienes
3. Rellenar el Excel con columnas:
   - tipo (obligatorio): Tipo de artículo
   - marca: Marca del artículo
   - modelo: Modelo
   - talla: Talla/tamaño
   - codigo_barras: Código para escáner
   - codigo_interno: Referencia interna
4. Subir el archivo Excel
5. Mapear columnas si es necesario
6. Revisar vista previa
7. Confirmar importación

GENERAR CÓDIGOS DE BARRAS:
1. Botón "Generar Códigos"
2. Seleccionar prefijo (ej: SKI, BOOT)
3. Cantidad de códigos a generar
4. Imprimir etiquetas

ACCIONES POR ARTÍCULO:
- Editar (lápiz): Modificar datos
- Eliminar (papelera): Dar de baja definitiva
- Enviar a Mantenimiento: Marcar para revisión

SELECCIÓN MÚLTIPLE:
- Checkbox en cada fila para selección masiva
- Botón "Eliminar seleccionados" para baja masiva

================================================================================
SECCIÓN 6: GESTIÓN DE CLIENTES
================================================================================

Pantalla: "Clientes" (Ruta: /clientes)

VISTA PRINCIPAL:
- Tabla con: Nombre, DNI, Teléfono, Email, Último alquiler
- Filtros: Búsqueda, Proveedor/Fuente, Estado (Activo/Inactivo)

CREAR CLIENTE:
1. Botón "+ Cliente"
2. Campos obligatorios: Nombre, DNI/Pasaporte
3. Campos opcionales: Teléfono, Email, Dirección, Ciudad, Notas
4. Datos técnicos: Talla bota, Altura, Peso, Nivel de esquí

IMPORTAR CLIENTES DESDE EXCEL:
1. Botón "Importar" (icono Upload)
2. Descargar plantilla Excel
3. Columnas de la plantilla:
   - nombre (obligatorio)
   - dni (obligatorio)
   - telefono
   - email
   - direccion
   - ciudad
   - notas
4. Subir archivo y mapear columnas
5. Revisar vista previa
6. Confirmar importación

FICHA DE CLIENTE (al hacer clic):
- Panel lateral con todos los datos
- Historial de alquileres completo
- Botón para editar datos
- Botón para enviar WhatsApp
- Botón para enviar Email
- Datos técnicos expandibles (acordeón)

NIVELES DE ESQUÍ:
- Sin especificar
- Principiante
- Intermedio
- Avanzado
- Experto

================================================================================
SECCIÓN 7: GESTIÓN DE CAJA
================================================================================

Pantalla: "Caja" (Ruta: /caja)

ABRIR SESIÓN DE CAJA:
1. Botón "Abrir Caja"
2. Introducir "Fondo de caja inicial" (efectivo al empezar)
3. Notas opcionales
4. Confirmar apertura

DURANTE EL DÍA:
- Los cobros de alquileres se registran automáticamente
- Registro manual de movimientos:
  * Botón "+ Ingreso": Venta accesorios, otros ingresos
  * Botón "+ Gasto": Compras, mantenimiento, suministros

CATEGORÍAS DE INGRESOS:
- Alquiler
- Venta accesorios
- Ampliación alquiler
- Otros

CATEGORÍAS DE GASTOS:
- Compra material
- Mantenimiento
- Suministros
- Nóminas
- Alquiler local
- Devolución cliente
- Otros

CERRAR CAJA (ARQUEO):
1. Botón "Cerrar Caja"
2. Introducir "Efectivo físico contado"
3. Introducir "Total tarjeta del datáfono"
4. El sistema calcula:
   - Efectivo esperado vs. contado (diferencia)
   - Totales del día por método de pago
5. Notas del cierre
6. Confirmar cierre
7. Se puede imprimir resumen de caja

VISIBILIDAD DE IMPORTES:
- Por defecto, los importes están ocultos (privacidad)
- Icono de ojo para mostrar/ocultar cada métrica
- Botón "Mostrar todo" / "Ocultar todo"

================================================================================
SECCIÓN 8: CONFIGURACIÓN DE TARIFAS
================================================================================

Pantalla: "Tarifas" (Ruta: /tarifas) [Solo Admin]

TARIFAS POR TIPO DE ARTÍCULO:
- Tabla con precios por número de días (1-11+)
- Cada fila es un tipo de artículo
- Columnas: Día 1, Día 2, Día 3... Día 11+

CÓMO CONFIGURAR:
1. Localizar el tipo de artículo en la lista
2. Introducir el precio para cada número de días
3. Botón "Guardar Tarifas"

CREAR TIPO DE ARTÍCULO:
1. Botón "+ Tipo de Artículo"
2. Introducir nombre (ej: "Esquí Gama Alta", "Bota Junior")
3. Guardar - aparece nueva fila en tarifas

PACKS (COMBINACIONES):
- Pestaña "Packs" para crear combinaciones
- Ejemplo: "Pack Completo" = Esquí + Botas + Bastones
- El pack tiene su propia tarifa (normalmente con descuento)

CREAR PACK:
1. Botón "+ Pack"
2. Nombre del pack
3. Descripción
4. Seleccionar artículos que lo componen
5. Configurar precios por días
6. Guardar

================================================================================
SECCIÓN 9: ALQUILERES ACTIVOS - OPERACIONES AVANZADAS
================================================================================

Pantalla: "Alquileres Activos" (Ruta: /alquileres-activos)

BUSCAR ALQUILER:
- Campo de búsqueda: nombre, DNI, código de artículo
- Filtros por fecha de devolución
- Lista de alquileres en curso

OPERACIONES DISPONIBLES (por alquiler):

1. **AMPLIAR ALQUILER**:
   - Botón con icono CalendarPlus
   - Seleccionar nuevos días
   - Ver diferencia de precio
   - Cobrar ampliación (método de pago)

2. **CAMBIO DE ARTÍCULOS**:
   - Botón "Gestionar Cambio"
   - Marcar artículos a devolver
   - Escanear artículos nuevos
   - Se calcula diferencia de precio si cambia la categoría
   - Ajustar fecha de fin (opcional)

3. **AÑADIR ARTÍCULOS**:
   - Botón "+ Artículos"
   - Añadir más artículos al alquiler existente
   - Se cobra según días restantes

4. **COBRAR PENDIENTE**:
   - Para alquileres marcados como "Pendiente de pago"
   - Botón "Cobrar"
   - Registrar el pago

5. **ENVIAR A DEVOLUCIONES**:
   - Botón con flecha
   - Redirige a pantalla de devoluciones con alquiler seleccionado

FICHA DEL CLIENTE (desde el alquiler):
- Clic en el nombre del cliente
- Modal con datos completos
- Historial de alquileres anteriores

================================================================================
SECCIÓN 10: PLANES DE SUSCRIPCIÓN
================================================================================

PLANES DISPONIBLES:

1. **PRUEBA GRATUITA (Trial)**:
   - Duración: 14 días
   - Sin tarjeta de crédito
   - Funcionalidades completas
   - Límites: Sin límites durante el trial

2. **PLAN BÁSICO** (950€/año):
   - Máximo 1.000 artículos
   - Máximo 5.000 clientes
   - Hasta 5 usuarios
   - Soporte técnico incluido

3. **PLAN PRO** (1.450€/año):
   - Máximo 6.000 artículos
   - Máximo 40.000 clientes
   - Hasta 10 usuarios
   - Soporte técnico prioritario

4. **PLAN ENTERPRISE** (1.950€/año):
   - Artículos ilimitados
   - Clientes ilimitados
   - Hasta 15 usuarios
   - Soporte técnico VIP

CAMBIAR DE PLAN:
1. Ir a "Mi Cuenta" (icono de usuario en el sidebar)
2. Sección "Suscripción"
3. Botón "Cambiar Plan" o "Mejorar Plan"
4. Seleccionar nuevo plan
5. Introducir datos de tarjeta (Stripe)
6. Confirmar pago

CANCELAR SUSCRIPCIÓN:
- En "Mi Cuenta" > "Suscripción" > "Cancelar"
- La suscripción sigue activa hasta fin del período pagado
- Después: 60 días en "Modo Lectura" (solo consulta)
- Pasados 60 días: Los datos se eliminan definitivamente

================================================================================
SECCIÓN 11: FUNCIONALIDADES ESPECIALES
================================================================================

MODO OFFLINE:
- SkiFlow funciona sin conexión a internet
- Los datos se sincronizan automáticamente al recuperar conexión
- Indicador "Offline" en la barra superior cuando no hay conexión

ESCÁNER DE CÓDIGOS DE BARRAS:
- Compatible con cualquier escáner USB
- Funciona en campos de búsqueda
- Auto-detección del código escaneado

IMPRESIÓN DE TICKETS:
- Compatible con impresoras térmicas (80mm)
- Tickets de alquiler, devolución y caja
- Configuración en: Configuración > Impresora

MULTI-IDIOMA:
- Español (principal)
- Configurable en ajustes

================================================================================
SECCIÓN 12: SOPORTE TÉCNICO
================================================================================

CANALES DE SOPORTE:

1. **Asistente Virtual SkiFlow** (esta IA):
   - Disponible 24/7
   - Respuesta inmediata
   - Ayuda con dudas sobre uso de la aplicación

2. **WhatsApp**:
   - Contacto directo con equipo técnico
   - Respuesta típica: 5-10 minutos
   
3. **Email**:
   - soporte@skiflowrental.com
   - Respuesta típica: 2-4 horas
   - Para consultas detalladas o incidencias

QUÉ INCLUYE EL SOPORTE:
- Asistencia técnica para problemas o errores
- Ayuda con configuración y personalización
- Guía para resolver dudas sobre funcionalidades
- Sugerencias de mejora para tu operativa

================================================================================
IMPORTANTE - REGLAS PARA EL ASISTENTE
================================================================================

1. USAR SIEMPRE los nombres EXACTOS de botones y pantallas listados arriba
2. NUNCA inventar funcionalidades que no estén documentadas
3. NUNCA usar sinónimos genéricos:
   - MAL: "Gestión de Alquileres" → BIEN: "Alquileres Activos"
   - MAL: "Menú de configuración" → BIEN: "Configuración"
   - MAL: "Panel de control" → BIEN: "Dashboard"
4. Si la pregunta NO está cubierta, responder:
   "Para esta consulta específica, contacta con soporte@skiflowrental.com o por WhatsApp"
5. Mantener respuestas CONCISAS y ESTRUCTURADAS con pasos numerados

================================================================================
"""

def get_skiflow_app_map():
    """Return the complete SkiFlow application map for the chatbot context"""
    return SKIFLOW_APP_MAP
