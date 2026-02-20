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
    
    # Build and send email to support team
    support_email = os.environ.get("SUPPORT_EMAIL", "soporte@skiflowrental.com")
    from_email = os.environ.get("POSTMARK_FROM_EMAIL", "hola@skiflowrental.com")
    
    email_subject = f"[TICKET - {request.ticket_type}] Nueva solicitud de {store_name}"
    
    email_body = f"""
<div style="font-family: 'Helvetica Neue', Arial, sans-serif; max-width: 700px; margin: 0 auto; padding: 40px 20px;">
  <div style="text-align: center; margin-bottom: 32px;">
    <h1 style="color: #1e3a8a; font-size: 28px; margin: 0;">SkiFlow Rental - Soporte</h1>
  </div>
  
  <div style="background-color: #f8fafc; border: 1px solid #e2e8f0; border-radius: 12px; padding: 24px; margin-bottom: 24px;">
    <h2 style="color: #1e3a8a; font-size: 20px; margin: 0 0 16px 0;">Nuevo Ticket de Soporte</h2>
    <p style="color: #334155; font-size: 16px; margin: 0;"><strong>ID:</strong> {ticket_id}</p>
  </div>

  <table style="width: 100%; border-collapse: collapse; margin-bottom: 24px;">
    <tr style="background-color: #f1f5f9;">
      <td style="padding: 12px 16px; border: 1px solid #e2e8f0; font-weight: bold; color: #475569; width: 40%;">Tienda</td>
      <td style="padding: 12px 16px; border: 1px solid #e2e8f0; color: #1e293b;">{store_name}</td>
    </tr>
    <tr>
      <td style="padding: 12px 16px; border: 1px solid #e2e8f0; font-weight: bold; color: #475569;">Usuario</td>
      <td style="padding: 12px 16px; border: 1px solid #e2e8f0; color: #1e293b;">{user_email} ({role_display})</td>
    </tr>
    <tr style="background-color: #f1f5f9;">
      <td style="padding: 12px 16px; border: 1px solid #e2e8f0; font-weight: bold; color: #475569;">Plan Actual</td>
      <td style="padding: 12px 16px; border: 1px solid #e2e8f0; color: #1e293b;">{plan_name}</td>
    </tr>
    <tr>
      <td style="padding: 12px 16px; border: 1px solid #e2e8f0; font-weight: bold; color: #475569;">Tipo de Incidencia</td>
      <td style="padding: 12px 16px; border: 1px solid #e2e8f0; color: #1e293b;">{request.ticket_type}</td>
    </tr>
  </table>

  <div style="background-color: #fff; border: 2px solid #1e3a8a; border-radius: 12px; padding: 24px; margin-bottom: 24px;">
    <h3 style="color: #1e3a8a; font-size: 16px; margin: 0 0 12px 0;">Descripción del problema</h3>
    <p style="color: #374151; font-size: 15px; line-height: 1.7; margin: 0; white-space: pre-wrap;">{request.description.strip()}</p>
  </div>

  <div style="text-align: center; margin-top: 32px;">
    <a href="mailto:{user_email}?subject=Re: {ticket_id} - {request.ticket_type}" 
       style="background-color: #1e3a8a; color: white; padding: 14px 32px; text-decoration: none; border-radius: 8px; font-weight: bold; font-size: 16px;">
      Responder al Usuario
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
