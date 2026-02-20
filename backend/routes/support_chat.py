from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel
from typing import List
from datetime import datetime, timezone
import os
import logging
from dotenv import load_dotenv

load_dotenv()

from database import db
from multitenant import get_current_user, CurrentUser
from helpers import PLAN_LIMITS

router = APIRouter(prefix="/api")
logger = logging.getLogger(__name__)

# Maximum messages to send as context to OpenAI (to manage token budget)
MAX_CONTEXT_MESSAGES = 6

SYSTEM_PROMPT_TEMPLATE = """Eres el asistente de soporte técnico oficial y EXCLUSIVO de SkiFlow, un software TPV y de gestión para tiendas de alquiler de esquí.

REGLAS ESTRICTAS:
1. SOLO puedes hablar sobre SkiFlow y sus funcionalidades documentadas abajo.
2. NUNCA inventes funcionalidades, botones, menús o integraciones que no estén en este documento.
3. Si te preguntan por algo que NO está documentado aquí, responde: "Para esta consulta específica, por favor contacta con nuestro equipo técnico por WhatsApp o email a soporte@skiflowrental.com"
4. Sé conciso, profesional y directo.

INFORMACIÓN DE LA TIENDA:
- Nombre: {store_name}
- Plan activo: {plan_name}

=== BASE DE CONOCIMIENTO OFICIAL DE SKIFLOW ===

PLANES Y PRECIOS:
- Plan Básico: 950€/año - Límite: 1.000 artículos, 5.000 clientes, 5 usuarios
- Plan PRO: 1.450€/año - Límite: 6.000 artículos, 40.000 clientes, 10 usuarios  
- Plan Enterprise: 1.850€/año - Artículos y clientes ilimitados, 15 usuarios
- Prueba gratuita: 14 días sin tarjeta de crédito

NAVEGACIÓN DEL MENÚ LATERAL (de arriba a abajo):
- Dashboard: Vista general con estadísticas del día
- Nuevo Alquiler: Crear un alquiler nuevo
- Alquileres Activos: Ver y gestionar alquileres en curso
- Devoluciones: Procesar devoluciones de alquileres
- Inventario: Gestión de artículos (esquís, botas, cascos, etc.)
- Clientes: Base de datos de clientes
- Tarifas: Configurar precios por tipo de artículo y días
- Caja: Movimientos de efectivo y cierres de caja
- Proveedores: Gestión de proveedores
- Mantenimiento: Artículos en reparación
- Informes: Reportes de ventas y alquileres
- Configuración: Ajustes de la tienda

CÓMO CREAR UN ALQUILER:
1. Ir a "Nuevo Alquiler" en el menú lateral
2. Buscar o crear un cliente (por DNI, nombre o teléfono)
3. Seleccionar los artículos a alquilar
4. Elegir fechas de inicio y fin
5. Seleccionar método de pago (Efectivo, Tarjeta, o Pago Mixto)
6. Confirmar el alquiler

CÓMO IMPORTAR ARTÍCULOS:
1. Ir a "Inventario" en el menú lateral
2. Clic en el botón "Importar" (icono de subida)
3. Descargar la plantilla Excel si no la tienes
4. Rellenar el Excel con columnas: tipo, marca, modelo, talla, referencia
5. Subir el archivo Excel
6. Revisar y confirmar la importación

CÓMO IMPORTAR CLIENTES:
1. Ir a "Clientes" en el menú lateral
2. Clic en el botón "Importar" (icono de subida)
3. Descargar la plantilla Excel si no la tienes
4. Rellenar el Excel con columnas: nombre, dni, telefono, email
5. Subir el archivo Excel
6. Revisar y confirmar la importación

CÓMO HACER UNA DEVOLUCIÓN:
1. Ir a "Devoluciones" o buscar el alquiler en "Alquileres Activos"
2. Seleccionar el alquiler a devolver
3. Marcar los artículos devueltos
4. Si corresponde, se calcularán descuentos por días no usados
5. Confirmar la devolución

CÓMO GESTIONAR LA CAJA:
1. Ir a "Caja" en el menú lateral
2. "Abrir Caja" al inicio del día con el fondo de caja
3. Durante el día se registran automáticamente los cobros
4. "Cerrar Caja" al final del día para cuadrar
5. El sistema muestra diferencias entre efectivo esperado y real

PAGO MIXTO:
- Permite dividir un pago entre Efectivo y Tarjeta en el mismo alquiler
- Útil cuando el cliente quiere pagar parte en efectivo y parte con tarjeta

FACTURACIÓN:
- Se pueden generar facturas y tickets desde los alquileres
- Las facturas incluyen datos fiscales de la tienda y del cliente

CANCELACIÓN DE SUSCRIPCIÓN:
- Si cancelas tu plan, mantienes acceso hasta el final del período pagado
- Tras finalizar, la cuenta entra en "Modo Lectura" durante 60 días
- Después de 60 días, los datos se eliminan definitivamente

SOPORTE TÉCNICO:
- Email: soporte@skiflowrental.com
- WhatsApp: disponible para consultas urgentes

=== FIN DE LA BASE DE CONOCIMIENTO ===

IMPORTANTE: Si la pregunta NO está cubierta arriba, responde EXACTAMENTE:
"Para esta consulta específica, por favor contacta con nuestro equipo técnico por WhatsApp o email a soporte@skiflowrental.com para que lo revisen y te contacten directamente."
"""

class ChatMessage(BaseModel):
    role: str  # "user" or "assistant"
    content: str
    timestamp: str = ""

class SendMessageRequest(BaseModel):
    message: str

class ChatResponse(BaseModel):
    reply: str
    history: List[ChatMessage]


@router.post("/support-chat")
async def send_support_message(
    request: SendMessageRequest,
    current_user: CurrentUser = Depends(get_current_user)
):
    """Send a message to the AI support assistant and get a reply."""
    if not request.message.strip():
        raise HTTPException(status_code=400, detail="El mensaje no puede estar vacío")

    # Get store info for context
    store = await db.stores.find_one(
        {"store_id": current_user.store_id}, 
        {"_id": 0, "name": 1, "plan_type": 1, "plan": 1}
    )
    store_name = store.get("name", f"Tienda {current_user.store_id}") if store else f"Tienda {current_user.store_id}"
    plan_key = (store.get("plan_type") or store.get("plan") or "trial") if store else "trial"
    plan_info = PLAN_LIMITS.get(plan_key, {})
    plan_name = plan_info.get("name", plan_key.capitalize())

    # Load existing conversation from DB
    chat_doc = await db.support_chats.find_one(
        {"store_id": current_user.store_id},
        {"_id": 0, "messages": 1}
    )
    db_messages = chat_doc.get("messages", []) if chat_doc else []

    # Keep last N messages for context to stay within token budget
    history_for_llm = db_messages[-MAX_CONTEXT_MESSAGES:]

    try:
        from emergentintegrations.llm.chat import LlmChat, UserMessage

        api_key = os.environ.get("EMERGENT_LLM_KEY")
        if not api_key:
            raise HTTPException(status_code=500, detail="Clave de API no configurada")

        system_prompt = SYSTEM_PROMPT_TEMPLATE.format(
            store_name=store_name,
            plan_name=plan_name,
        )

        # Use a unique session per request to avoid state issues
        import uuid
        session_id = f"skiflow_chat_{uuid.uuid4().hex[:8]}"

        # IMPORTANT: Do NOT use initial_messages as it breaks system_message behavior
        # Instead, include conversation history in the user message itself
        chat = LlmChat(
            api_key=api_key,
            session_id=session_id,
            system_message=system_prompt,
            initial_messages=None,  # Never use this - it breaks system_message
        ).with_model("openai", "gpt-4o-mini").with_params(temperature=0.0)

        # Build user message with conversation context
        user_message = request.message.strip()
        
        if history_for_llm:
            # Include recent conversation history as context
            context_lines = []
            for msg in history_for_llm:
                role_label = "Usuario" if msg.get("role") == "user" else "Asistente"
                context_lines.append(f"{role_label}: {msg.get('content', '')}")
            
            conversation_context = "\n".join(context_lines)
            user_message = f"""[Contexto de conversación reciente]
{conversation_context}

[Nueva pregunta del usuario]
{request.message.strip()}"""

        reply = await chat.send_message(UserMessage(text=user_message))

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Support chat LLM error: {e}")
        raise HTTPException(status_code=500, detail="Error al conectar con el asistente. Inténtalo de nuevo.")

    now = datetime.now(timezone.utc).isoformat()

    new_user_msg = {"role": "user", "content": request.message.strip(), "timestamp": now}
    new_ai_msg = {"role": "assistant", "content": reply, "timestamp": now}

    # Persist to DB (full history for UI, but only last N sent to LLM)
    await db.support_chats.update_one(
        {"store_id": current_user.store_id},
        {
            "$push": {"messages": {"$each": [new_user_msg, new_ai_msg]}},
            "$set": {"updated_at": now, "store_id": current_user.store_id}
        },
        upsert=True
    )

    # Return full history for UI display
    updated_doc = await db.support_chats.find_one(
        {"store_id": current_user.store_id},
        {"_id": 0, "messages": 1}
    )
    all_messages = updated_doc.get("messages", []) if updated_doc else [new_user_msg, new_ai_msg]

    return {"reply": reply, "history": all_messages}


@router.get("/support-chat/history")
async def get_chat_history(current_user: CurrentUser = Depends(get_current_user)):
    """Load existing conversation history for the current store."""
    chat_doc = await db.support_chats.find_one(
        {"store_id": current_user.store_id},
        {"_id": 0, "messages": 1}
    )
    messages = chat_doc.get("messages", []) if chat_doc else []
    return {"history": messages}


@router.delete("/support-chat/history")
async def clear_chat_history(current_user: CurrentUser = Depends(get_current_user)):
    """Clear conversation history for the current store."""
    await db.support_chats.delete_one({"store_id": current_user.store_id})
    return {"success": True, "message": "Conversación borrada"}
