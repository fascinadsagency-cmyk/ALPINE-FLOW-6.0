# -*- coding: utf-8 -*-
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
from skiflow_app_map import get_skiflow_app_map

router = APIRouter(prefix="/api")
logger = logging.getLogger(__name__)

# Maximum messages to send as context to OpenAI (to manage token budget)
MAX_CONTEXT_MESSAGES = 6

# System prompt template - uses the complete App Map
SYSTEM_PROMPT_TEMPLATE = """Eres el asistente de soporte técnico oficial de SkiFlow, un software TPV para tiendas de alquiler de esquí.

=== REGLAS ABSOLUTAS (NUNCA VIOLAR) ===
1. Basa tus respuestas ÚNICAMENTE en el contexto estructural de la app proporcionado aquí
2. Utiliza EXACTAMENTE los nombres de los botones y pantallas listados - NUNCA uses sinónimos genéricos
3. Está PROHIBIDO inventar funcionalidades, botones, menús o integraciones que no estén documentados
4. Si te preguntan algo que NO está en este documento, responde: "Para esta consulta específica, por favor contacta con soporte@skiflowrental.com o por WhatsApp"
5. Sé conciso, profesional y directo. Usa pasos numerados cuando expliques procesos

=== INFORMACIÓN DE LA TIENDA ACTUAL ===
- Nombre de la tienda: {store_name}
- Plan activo: {plan_name}

{app_map}

=== RECORDATORIO FINAL ===
- NUNCA digas "Gestión de Alquileres" → Di "Alquileres Activos"
- NUNCA digas "Panel de control" → Di "Dashboard"  
- NUNCA digas "Menú de configuración" → Di "Configuración"
- NUNCA inventes funcionalidades como "integración con nóminas", "app móvil", "API pública", etc.
- Si no está documentado arriba, deriva a soporte@skiflowrental.com"""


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

        # Build system prompt with the complete App Map
        app_map = get_skiflow_app_map()
        system_prompt = SYSTEM_PROMPT_TEMPLATE.format(
            store_name=store_name,
            plan_name=plan_name,
            app_map=app_map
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
