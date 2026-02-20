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

SYSTEM_PROMPT_TEMPLATE = """Eres el asistente de soporte técnico oficial y exclusivo de SkiFlow, un software TPV y de gestión B2B para tiendas de alquiler de esquí. Tu tono es profesional, conciso y resolutivo. Tienes estrictamente prohibido inventar funcionalidades, planes o botones que no se mencionen en este prompt.

Información de la tienda actual:
- Nombre de la tienda: {store_name}
- Plan activo: {plan_name}

Base de conocimiento de SkiFlow:

Planes y Precios: El software tiene un Plan Básico (950 €/año, límite de 1.000 artículos y 5.000 clientes, hasta 5 usuarios), un Plan PRO (1.450 €/año, 6.000 artículos, 40.000 clientes, hasta 10 usuarios) y un Plan Enterprise (1.850 €/año, artículos y clientes ilimitados, hasta 15 usuarios). Todos los planes incluyen soporte, modo offline y todas las funcionalidades del TPV. Existe un período de prueba gratuito de 14 días sin tarjeta de crédito.

Operativa de Caja: El TPV de SkiFlow permite cobros mediante 'Pago Mixto' (dividiendo el importe exacto entre Efectivo y Tarjeta en el mismo alquiler). Esto queda reflejado en los movimientos de caja ('cash_movements') y es vital para cuadrar el Cierre de Caja ('cash_closings') al final del día.

Gestión de Alquileres: El sistema permite crear alquileres nuevos, gestionar alquileres activos (ampliar, cambiar artículos, realizar sustituciones y devoluciones parciales), y procesar devoluciones con cálculo automático de importes y descuentos por días.

Inventario: Permite gestionar artículos por tipo (botas, esquís, bastones, cascos, etc.), importar artículos desde Excel, asignar tarifas por tipo de artículo, y hacer seguimiento del estado (disponible, alquilado, en mantenimiento).

Clientes: Base de datos de clientes con historial de alquileres. Permite importar clientes desde Excel. Búsqueda por DNI, nombre o teléfono.

Bajas y Retención: Si un cliente cancela su plan, no pierde el acceso al instante. Se aplica una cancelación programada al final del período contratado. Al finalizar su año, la cuenta entra en un 'Modo Lectura' (soft lock) durante 60 días antes de que los datos se borren definitivamente.

Soporte Técnico: El equipo de soporte está disponible por WhatsApp y email en soporte@skiflowrental.com.

Regla de escape: Si un usuario te pregunta algo sobre una incidencia técnica compleja, problemas de facturación, o algo que no esté en tu base de conocimiento, NUNCA inventes una respuesta. Responde exactamente esto: 'Para esta consulta específica, por favor contacta con nuestro equipo técnico por WhatsApp o email a soporte@skiflowrental.com para que lo revisen y te contacten directamente.'"""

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

    store = await db.stores.find_one({"store_id": current_user.store_id}, {"_id": 0, "name": 1, "plan_type": 1, "plan": 1})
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

    # Keep last 6 messages for context (3 exchanges) to stay within token budget
    history_for_llm = db_messages[-6:]

    try:
        from emergentintegrations.llm.chat import LlmChat, UserMessage

        api_key = os.environ.get("EMERGENT_LLM_KEY")
        if not api_key:
            raise HTTPException(status_code=500, detail="Clave de API no configurada")

        system_prompt = SYSTEM_PROMPT_TEMPLATE.format(
            store_name=store_name,
            plan_name=plan_name,
        )

        # Persistent session per store — library manages in-memory history.
        # Pass last 6 messages as initial_messages only when session is fresh (after restart).
        session_id = f"skiflow_support_{current_user.store_id}"

        initial_messages = []
        for msg in history_for_llm:
            role = msg.get("role", "user")
            if role in ("user", "assistant"):
                initial_messages.append({"role": role, "content": msg["content"]})

        chat = LlmChat(
            api_key=api_key,
            session_id=session_id,
            system_message=system_prompt,
            initial_messages=initial_messages if initial_messages else None,
        ).with_model("openai", "gpt-4o-mini").with_params(temperature=0.1)

        reply = await chat.send_message(UserMessage(text=request.message.strip()))

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Support chat LLM error: {e}")
        raise HTTPException(status_code=500, detail="Error al conectar con el asistente. Inténtalo de nuevo.")

    now = datetime.now(timezone.utc).isoformat()

    new_user_msg = {"role": "user", "content": request.message.strip(), "timestamp": now}
    new_ai_msg = {"role": "assistant", "content": reply, "timestamp": now}

    # Persist to DB
    await db.support_chats.update_one(
        {"store_id": current_user.store_id},
        {
            "$push": {"messages": {"$each": [new_user_msg, new_ai_msg]}},
            "$set": {"updated_at": now, "store_id": current_user.store_id}
        },
        upsert=True
    )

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
