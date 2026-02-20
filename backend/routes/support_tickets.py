# -*- coding: utf-8 -*-
"""
Support Tickets Routes - SkiFlow Rental
Handles support ticket creation and email notifications
"""
from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel
from datetime import datetime, timezone
import os
import logging
from uuid import uuid4

from database import db
from multitenant import get_current_user, CurrentUser
from helpers import PLAN_LIMITS

router = APIRouter(prefix="/api/support")
logger = logging.getLogger(__name__)

# Ticket types
TICKET_TYPES = [
    "Duda de uso",
    "Problema técnico / Error",
    "Facturación",
    "Sugerencia de mejora",
    "Otros"
]


class CreateTicketRequest(BaseModel):
    ticket_type: str
    description: str


class TicketResponse(BaseModel):
    success: bool
    message: str
    ticket_id: str = None


def _postmark_client():
    """Get a configured Postmark client."""
    token = os.environ.get("POSTMARK_SERVER_TOKEN")
    if not token:
        logger.warning("POSTMARK_SERVER_TOKEN not configured")
        return None
    from postmarker.core import PostmarkClient
    return PostmarkClient(server_token=token)


@router.post("/ticket", response_model=TicketResponse)
async def create_support_ticket(
    request: CreateTicketRequest,
    current_user: CurrentUser = Depends(get_current_user)
):
    """Create a new support ticket and send notification email to support team."""
    
    # Validate ticket type
    if request.ticket_type not in TICKET_TYPES:
        raise HTTPException(
            status_code=400, 
            detail=f"Tipo de incidencia inválido. Opciones: {', '.join(TICKET_TYPES)}"
        )
    
    # Validate description
    if not request.description or len(request.description.strip()) < 10:
        raise HTTPException(
            status_code=400, 
            detail="La descripción debe tener al menos 10 caracteres"
        )
    
    # Get store info
    store = await db.stores.find_one(
        {"store_id": current_user.store_id},
        {"_id": 0, "name": 1, "plan_type": 1, "plan": 1}
    )
    
    if not store:
        raise HTTPException(status_code=404, detail="Tienda no encontrada")
    
    store_name = store.get("name", f"Tienda {current_user.store_id}")
    plan_key = store.get("plan_type") or store.get("plan") or "trial"
    
    # Map plan key to display name
    plan_display_names = {
        "trial": "Prueba Gratuita",
        "basic": "Plan Básico",
        "pro": "Plan PRO",
        "enterprise": "Plan Enterprise"
    }
    plan_name = plan_display_names.get(plan_key, plan_key.capitalize())
    
    # Get user info - try multiple field names for compatibility
    user = await db.users.find_one(
        {"store_id": current_user.store_id, "id": current_user.user_id},
        {"_id": 0, "email": 1, "username": 1, "role": 1, "name": 1}
    )
    
    # Fallback to username search if not found by id
    if not user:
        user = await db.users.find_one(
            {"store_id": current_user.store_id},
            {"_id": 0, "email": 1, "username": 1, "role": 1, "name": 1}
        )
    
    user_email = (user.get("email") if user else None) or (user.get("username") if user else None) or "No disponible"
    user_role = (user.get("role") if user else None) or "employee"
    role_display = "Administrador" if user_role == "admin" else "Empleado"
    user_name = (user.get("name") if user else None) or user_email
    
    # Generate ticket ID
    ticket_id = f"TKT-{uuid4().hex[:8].upper()}"
    now = datetime.now(timezone.utc)
    
    # Save ticket to database
    ticket_doc = {
        "ticket_id": ticket_id,
        "store_id": current_user.store_id,
        "store_name": store_name,
        "user_id": current_user.user_id,
        "user_email": user_email,
        "user_name": user_name,
        "user_role": user_role,
        "plan": plan_key,
        "plan_name": plan_name,
        "ticket_type": request.ticket_type,
        "description": request.description.strip(),
        "status": "open",
        "created_at": now.isoformat(),
        "updated_at": now.isoformat(),
    }
    
    await db.support_tickets.insert_one(ticket_doc)
    logger.info(f"Support ticket created: {ticket_id} for store {store_name}")
    
    # Send email using the email_service with template (allows resend)
    support_email = os.environ.get("SUPPORT_EMAIL", "soporte@skiflowrental.com")
    
    # Data model for the email template
    email_data = {
        "ticket_id": ticket_id,
        "store_name": store_name,
        "user_email": user_email,
        "role_display": role_display,
        "plan_name": plan_name,
        "ticket_type": request.ticket_type,
        "description": request.description.strip(),
    }
    
    # Import email_service and send using template
    import email_service
    result = await email_service.send_email(
        db,
        template_alias="support_ticket",
        recipient_email=support_email,
        data_model=email_data,
        extra_log_fields={"ticket_id": ticket_id, "store_id": current_user.store_id}
    )
    
    if not result.get("success"):
        logger.error(f"Failed to send ticket email: {result.get('error')}")
        # Still return success since ticket was saved
    </a>
  </div>

  <hr style="border: none; border-top: 1px solid #e5e7eb; margin: 32px 0;" />
  <p style="color: #9ca3af; font-size: 12px; text-align: center;">
    Este email fue generado automáticamente por el sistema de tickets de SkiFlow Rental
  </p>
</div>
"""
    
    # Send email via Postmark
    client = _postmark_client()
    email_sent = False
    
    if client:
        try:
            response = client.emails.send(
                From=f"SkiFlow Soporte <{from_email}>",
                To=support_email,
                ReplyTo=user_email,
                Subject=email_subject,
                HtmlBody=email_body,
                Tag="support_ticket",
                TrackOpens=True,
            )
            logger.info(f"Support ticket email sent: {ticket_id}, msg_id={response.get('MessageID')}")
            email_sent = True
            
            # Log the email
            await db.email_logs.insert_one({
                "log_id": str(uuid4()),
                "template_alias": "support_ticket",
                "recipient": support_email,
                "subject": email_subject,
                "message_id": response.get("MessageID"),
                "status": "sent",
                "sent_at": now.isoformat(),
                "ticket_id": ticket_id,
                "store_id": current_user.store_id,
            })
            
        except Exception as e:
            logger.error(f"Failed to send support ticket email: {e}")
            # Still return success since the ticket was saved
            await db.email_logs.insert_one({
                "log_id": str(uuid4()),
                "template_alias": "support_ticket",
                "recipient": support_email,
                "subject": email_subject,
                "status": "failed",
                "error": str(e),
                "sent_at": now.isoformat(),
                "ticket_id": ticket_id,
                "store_id": current_user.store_id,
            })
    else:
        logger.warning(f"Postmark not configured, ticket {ticket_id} saved but email not sent")
    
    return {
        "success": True,
        "message": "Ticket enviado correctamente. El equipo de soporte lo revisará y te contactará pronto.",
        "ticket_id": ticket_id
    }


@router.get("/tickets")
async def get_my_tickets(
    current_user: CurrentUser = Depends(get_current_user)
):
    """Get all tickets for the current store."""
    tickets = []
    async for ticket in db.support_tickets.find(
        {"store_id": current_user.store_id},
        {"_id": 0}
    ).sort("created_at", -1):
        tickets.append(ticket)
    return {"tickets": tickets}
