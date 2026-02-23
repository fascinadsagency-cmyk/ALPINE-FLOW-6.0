"""
Email Service Module - SkiFlow Rental
Handles transactional email sending via Postmark with dynamic templates stored in MongoDB.
"""
import os
import re
import logging
from datetime import datetime, timezone
from uuid import uuid4

logger = logging.getLogger(__name__)

POSTMARK_SERVER_TOKEN = os.environ.get("POSTMARK_SERVER_TOKEN")
POSTMARK_FROM_EMAIL = os.environ.get("POSTMARK_FROM_EMAIL", "hola@skiflowrental.com")

# Available variables per template
TEMPLATE_VARIABLES = {
    "welcome_saas":              ["shop_name", "plan_name", "trial_end_date", "login_url"],
    "plan_purchased":            ["shop_name", "plan_name", "amount_paid", "next_billing_date", "login_url"],
    "subscription_upgraded":     ["shop_name", "old_plan_name", "plan_name", "amount_paid", "next_billing_date"],
    "invoice_paid":              ["shop_name", "plan_name", "amount_paid", "next_billing_date", "invoice_url"],
    "payment_failed":            ["shop_name", "plan_name", "amount_due", "retry_date", "update_payment_url"],
    "trial_ending_reminder":     ["shop_name", "days_remaining", "trial_end_date", "plans_url"],
    "subscription_cancelled":    ["shop_name", "plan_name", "access_end_date"],
    "data_retention_warning_30": ["shop_name", "expiry_date", "deletion_date", "plans_url"],
    "data_retention_warning_7":  ["shop_name", "expiry_date", "deletion_date", "plans_url"],
    "subscription_ending_soon":  ["shop_name", "plan_name", "end_date", "plans_url"],
    "password_reset":            ["reset_url", "expiry_hours"],
}

DEFAULT_TEMPLATES = [
    {
        "alias": "welcome_saas",
        "name": "Bienvenida al registrarse (Trial)",
        "subject": "Bienvenido a SkiFlow Rental, {{shop_name}}!",
        "body": """<div style="font-family: 'Helvetica Neue', Arial, sans-serif; max-width: 600px; margin: 0 auto; padding: 40px 20px;">
  <div style="text-align: center; margin-bottom: 32px;">
    <h1 style="color: #1e3a8a; font-size: 28px; margin: 0;">SkiFlow Rental</h1>
  </div>
  <h2 style="color: #111; font-size: 22px;">Hola, {{shop_name}}!</h2>
  <p style="color: #374151; font-size: 16px; line-height: 1.6;">
    Gracias por registrarte en <strong>SkiFlow Rental</strong>. Tu cuenta esta lista con el plan <strong>{{plan_name}}</strong>.
  </p>
  <p style="color: #374151; font-size: 16px; line-height: 1.6;">
    Tienes acceso completo a todas las funcionalidades hasta el <strong>{{trial_end_date}}</strong>.
  </p>
  <div style="text-align: center; margin: 32px 0;">
    <a href="{{login_url}}" style="background-color: #1e3a8a; color: white; padding: 14px 32px; text-decoration: none; border-radius: 8px; font-weight: bold; font-size: 16px;">Acceder a mi cuenta</a>
  </div>
  <p style="color: #6b7280; font-size: 14px;">Si tienes alguna pregunta, responde a este email y te ayudaremos encantados.</p>
  <hr style="border: none; border-top: 1px solid #e5e7eb; margin: 32px 0;" />
  <p style="color: #9ca3af; font-size: 12px; text-align: center;">SkiFlow Rental - Software de gestion de alquileres</p>
</div>""",
        "active": True,
    },
    {
        "alias": "plan_purchased",
        "name": "Gracias por comprar el plan",
        "subject": "Bienvenido al plan {{plan_name}}, {{shop_name}}!",
        "body": """<div style="font-family: 'Helvetica Neue', Arial, sans-serif; max-width: 600px; margin: 0 auto; padding: 40px 20px;">
  <div style="text-align: center; margin-bottom: 32px;">
    <h1 style="color: #1e3a8a; font-size: 28px; margin: 0;">SkiFlow Rental</h1>
  </div>
  <h2 style="color: #111; font-size: 22px;">Gracias por tu compra, {{shop_name}}!</h2>
  <p style="color: #374151; font-size: 16px; line-height: 1.6;">
    Tu suscripcion al plan <strong>{{plan_name}}</strong> ha sido activada correctamente. A partir de ahora tienes acceso completo a todas las funcionalidades de tu plan.
  </p>
  <div style="background-color: #f0fdf4; border: 1px solid #bbf7d0; border-radius: 12px; padding: 24px; margin: 24px 0;">
    <p style="color: #14532d; font-size: 18px; font-weight: bold; margin: 0 0 12px 0;">Resumen de tu compra</p>
    <p style="color: #166534; font-size: 16px; margin: 0;"><strong>Plan contratado:</strong> {{plan_name}}</p>
    <p style="color: #166534; font-size: 16px; margin: 8px 0 0 0;"><strong>Importe cobrado:</strong> {{amount_paid}}</p>
    <p style="color: #166534; font-size: 16px; margin: 8px 0 0 0;"><strong>Proxima renovacion:</strong> {{next_billing_date}}</p>
  </div>
  <p style="color: #374151; font-size: 16px; line-height: 1.6;">
    Ya puedes acceder a tu panel de gestion. Si necesitas ayuda para empezar, nuestro equipo esta disponible para ti.
  </p>
  <div style="text-align: center; margin: 32px 0;">
    <a href="{{login_url}}" style="background-color: #1e3a8a; color: white; padding: 14px 32px; text-decoration: none; border-radius: 8px; font-weight: bold; font-size: 16px;">Ir a mi panel</a>
  </div>
  <p style="color: #6b7280; font-size: 14px;">Gracias por confiar en SkiFlow Rental. Cualquier duda, responde a este email y te atendemos en menos de 24 horas.</p>
  <hr style="border: none; border-top: 1px solid #e5e7eb; margin: 32px 0;" />
  <p style="color: #9ca3af; font-size: 12px; text-align: center;">SkiFlow Rental - Software de gestion de alquileres</p>
</div>""",
        "active": True,
    },
    {
        "alias": "subscription_upgraded",
        "name": "Confirmacion de cambio de plan",
        "subject": "Tu plan ha sido actualizado a {{plan_name}}",
        "body": """<div style="font-family: 'Helvetica Neue', Arial, sans-serif; max-width: 600px; margin: 0 auto; padding: 40px 20px;">
  <div style="text-align: center; margin-bottom: 32px;">
    <h1 style="color: #1e3a8a; font-size: 28px; margin: 0;">SkiFlow Rental</h1>
  </div>
  <h2 style="color: #111; font-size: 22px;">Plan actualizado</h2>
  <p style="color: #374151; font-size: 16px; line-height: 1.6;">
    Hola <strong>{{shop_name}}</strong>, tu plan ha sido actualizado de <strong>{{old_plan_name}}</strong> a <strong>{{plan_name}}</strong>.
  </p>
  <div style="background-color: #f0fdf4; border: 1px solid #bbf7d0; border-radius: 12px; padding: 20px; margin: 24px 0;">
    <p style="color: #166534; font-size: 16px; margin: 0;"><strong>Importe cobrado:</strong> {{amount_paid}}</p>
    <p style="color: #166534; font-size: 16px; margin: 8px 0 0 0;"><strong>Proxima renovacion:</strong> {{next_billing_date}}</p>
  </div>
  <p style="color: #374151; font-size: 16px; line-height: 1.6;">Ya puedes disfrutar de todas las ventajas de tu nuevo plan.</p>
  <hr style="border: none; border-top: 1px solid #e5e7eb; margin: 32px 0;" />
  <p style="color: #9ca3af; font-size: 12px; text-align: center;">SkiFlow Rental - Software de gestion de alquileres</p>
</div>""",
        "active": True,
    },
    {
        "alias": "invoice_paid",
        "name": "Renovacion anual con factura",
        "subject": "Factura de renovacion - {{plan_name}} ({{amount_paid}})",
        "body": """<div style="font-family: 'Helvetica Neue', Arial, sans-serif; max-width: 600px; margin: 0 auto; padding: 40px 20px;">
  <div style="text-align: center; margin-bottom: 32px;">
    <h1 style="color: #1e3a8a; font-size: 28px; margin: 0;">SkiFlow Rental</h1>
  </div>
  <h2 style="color: #111; font-size: 22px;">Renovacion completada</h2>
  <p style="color: #374151; font-size: 16px; line-height: 1.6;">
    Hola <strong>{{shop_name}}</strong>, tu suscripcion al plan <strong>{{plan_name}}</strong> ha sido renovada correctamente.
  </p>
  <div style="background-color: #f8fafc; border: 1px solid #e2e8f0; border-radius: 12px; padding: 20px; margin: 24px 0;">
    <p style="color: #334155; font-size: 16px; margin: 0;"><strong>Importe:</strong> {{amount_paid}}</p>
    <p style="color: #334155; font-size: 16px; margin: 8px 0 0 0;"><strong>Proxima renovacion:</strong> {{next_billing_date}}</p>
  </div>
  <div style="text-align: center; margin: 32px 0;">
    <a href="{{invoice_url}}" style="background-color: #1e3a8a; color: white; padding: 14px 32px; text-decoration: none; border-radius: 8px; font-weight: bold; font-size: 16px;">Descargar Factura PDF</a>
  </div>
  <p style="color: #6b7280; font-size: 14px;">Gracias por confiar en SkiFlow Rental.</p>
  <hr style="border: none; border-top: 1px solid #e5e7eb; margin: 32px 0;" />
  <p style="color: #9ca3af; font-size: 12px; text-align: center;">SkiFlow Rental - Software de gestion de alquileres</p>
</div>""",
        "active": True,
    },
    {
        "alias": "payment_failed",
        "name": "Aviso de fallo de cobro",
        "subject": "Problema con el pago de tu suscripcion SkiFlow Rental",
        "body": """<div style="font-family: 'Helvetica Neue', Arial, sans-serif; max-width: 600px; margin: 0 auto; padding: 40px 20px;">
  <div style="text-align: center; margin-bottom: 32px;">
    <h1 style="color: #1e3a8a; font-size: 28px; margin: 0;">SkiFlow Rental</h1>
  </div>
  <h2 style="color: #dc2626; font-size: 22px;">Problema con tu pago</h2>
  <p style="color: #374151; font-size: 16px; line-height: 1.6;">
    Hola <strong>{{shop_name}}</strong>, no hemos podido procesar el pago de tu plan <strong>{{plan_name}}</strong>.
  </p>
  <div style="background-color: #fef2f2; border: 1px solid #fecaca; border-radius: 12px; padding: 20px; margin: 24px 0;">
    <p style="color: #991b1b; font-size: 16px; margin: 0;"><strong>Importe pendiente:</strong> {{amount_due}}</p>
    <p style="color: #991b1b; font-size: 16px; margin: 8px 0 0 0;"><strong>Proximo reintento:</strong> {{retry_date}}</p>
  </div>
  <p style="color: #374151; font-size: 16px; line-height: 1.6;">
    Por favor, actualiza tu metodo de pago para evitar la suspension de tu cuenta.
  </p>
  <div style="text-align: center; margin: 32px 0;">
    <a href="{{update_payment_url}}" style="background-color: #dc2626; color: white; padding: 14px 32px; text-decoration: none; border-radius: 8px; font-weight: bold; font-size: 16px;">Actualizar Metodo de Pago</a>
  </div>
  <hr style="border: none; border-top: 1px solid #e5e7eb; margin: 32px 0;" />
  <p style="color: #9ca3af; font-size: 12px; text-align: center;">SkiFlow Rental - Software de gestion de alquileres</p>
</div>""",
        "active": True,
    },
    {
        "alias": "trial_ending_reminder",
        "name": "Recordatorio de fin de prueba",
        "subject": "{{shop_name}}, tu prueba gratis termina en {{days_remaining}} dias",
        "body": """<div style="font-family: 'Helvetica Neue', Arial, sans-serif; max-width: 600px; margin: 0 auto; padding: 40px 20px;">
  <div style="text-align: center; margin-bottom: 32px;">
    <h1 style="color: #1e3a8a; font-size: 28px; margin: 0;">SkiFlow Rental</h1>
  </div>
  <h2 style="color: #f59e0b; font-size: 22px;">Tu periodo de prueba esta por terminar</h2>
  <p style="color: #374151; font-size: 16px; line-height: 1.6;">
    Hola <strong>{{shop_name}}</strong>, te quedan <strong>{{days_remaining}} dias</strong> de tu periodo de prueba gratuito.
  </p>
  <div style="background-color: #fffbeb; border: 1px solid #fde68a; border-radius: 12px; padding: 20px; margin: 24px 0;">
    <p style="color: #92400e; font-size: 16px; margin: 0;"><strong>Tu prueba finaliza el:</strong> {{trial_end_date}}</p>
    <p style="color: #92400e; font-size: 14px; margin: 8px 0 0 0;">Despues de esta fecha, perderas acceso a las funcionalidades premium.</p>
  </div>
  <p style="color: #374151; font-size: 16px; line-height: 1.6;">
    Elige un plan ahora y no pierdas todo el trabajo que ya has hecho. Con el <strong>30% de descuento</strong> actual, es el mejor momento para contratar.
  </p>
  <div style="text-align: center; margin: 32px 0;">
    <a href="{{plans_url}}" style="background-color: #1e3a8a; color: white; padding: 14px 32px; text-decoration: none; border-radius: 8px; font-weight: bold; font-size: 16px;">Ver Planes y Precios</a>
  </div>
  <p style="color: #6b7280; font-size: 14px;">Si necesitas mas tiempo, responde a este email y lo hablamos.</p>
  <hr style="border: none; border-top: 1px solid #e5e7eb; margin: 32px 0;" />
  <p style="color: #9ca3af; font-size: 12px; text-align: center;">SkiFlow Rental - Software de gestion de alquileres</p>
</div>""",
        "active": True,
    },
    {
        "alias": "subscription_cancelled",
        "name": "Confirmacion de baja",
        "subject": "Confirmacion de baja de tu suscripcion SkiFlow Rental",
        "body": """<div style="font-family: 'Helvetica Neue', Arial, sans-serif; max-width: 600px; margin: 0 auto; padding: 40px 20px;">
  <div style="text-align: center; margin-bottom: 32px;">
    <h1 style="color: #1e3a8a; font-size: 28px; margin: 0;">SkiFlow Rental</h1>
  </div>
  <h2 style="color: #374151; font-size: 22px;">Tu baja ha sido confirmada</h2>
  <p style="color: #374151; font-size: 16px; line-height: 1.6;">
    Hola <strong>{{shop_name}}</strong>, hemos procesado la cancelacion de tu plan <strong>{{plan_name}}</strong>.
  </p>
  <div style="background-color: #f8fafc; border: 1px solid #e2e8f0; border-radius: 12px; padding: 20px; margin: 24px 0;">
    <p style="color: #334155; font-size: 16px; margin: 0;"><strong>Acceso hasta:</strong> {{access_end_date}}</p>
    <p style="color: #334155; font-size: 14px; margin: 8px 0 0 0;">Hasta esa fecha seguiras teniendo acceso completo a todas las funcionalidades de tu plan.</p>
  </div>
  <p style="color: #374151; font-size: 16px; line-height: 1.6;">
    Sentimos que te vayas. Si cambias de opinion, puedes reactivar tu suscripcion en cualquier momento desde tu panel de facturacion.
  </p>
  <p style="color: #6b7280; font-size: 14px;">Si tienes alguna pregunta o quieres contarnos el motivo de tu baja, responde a este email.</p>
  <hr style="border: none; border-top: 1px solid #e5e7eb; margin: 32px 0;" />
  <p style="color: #9ca3af; font-size: 12px; text-align: center;">SkiFlow Rental - Software de gestion de alquileres</p>
</div>""",
        "active": True,
    },
    {
        "alias": "data_retention_warning_30",
        "name": "Aviso de retención de datos — 30 días para el borrado",
        "subject": "SkiFlow: Tus datos se eliminarán en 30 días",
        "body": """<div style="font-family: 'Helvetica Neue', Arial, sans-serif; max-width: 600px; margin: 0 auto; padding: 40px 20px;">
  <div style="text-align: center; margin-bottom: 32px;">
    <h1 style="color: #1e3a8a; font-size: 28px; margin: 0;">SkiFlow Rental</h1>
  </div>
  <h2 style="color: #b45309; font-size: 22px;">Hola, {{shop_name}} — tus datos están en cuenta atrás</h2>
  <p style="color: #374151; font-size: 16px; line-height: 1.6;">
    Tu suscripción de SkiFlow Rental expiró el <strong>{{expiry_date}}</strong> y tu cuenta lleva 30 días en modo lectura.
  </p>
  <div style="background-color: #fffbeb; border: 1px solid #fde68a; border-radius: 12px; padding: 24px; margin: 24px 0;">
    <p style="color: #92400e; font-size: 16px; font-weight: bold; margin: 0 0 12px 0;">⏳ Quedan 30 días para el borrado definitivo</p>
    <p style="color: #78350f; font-size: 15px; margin: 0;">Todos tus datos (artículos, clientes, alquileres, cierres de caja) se eliminarán permanentemente el <strong>{{deletion_date}}</strong> si no reactivas tu cuenta antes de esa fecha.</p>
  </div>
  <p style="color: #374151; font-size: 16px; line-height: 1.6;">
    Tus datos siguen seguros y disponibles en modo lectura. Reactiva ahora y recupera el acceso completo en segundos.
  </p>
  <div style="text-align: center; margin: 32px 0;">
    <a href="{{plans_url}}" style="background-color: #1e3a8a; color: white; padding: 16px 36px; text-decoration: none; border-radius: 8px; font-weight: bold; font-size: 16px;">Reactivar mi suscripción</a>
  </div>
  <p style="color: #6b7280; font-size: 14px;">Si tienes dudas o necesitas ayuda, responde a este email y te atendemos en menos de 24 horas.</p>
  <hr style="border: none; border-top: 1px solid #e5e7eb; margin: 32px 0;" />
  <p style="color: #9ca3af; font-size: 12px; text-align: center;">SkiFlow Rental - Software de gestión de alquileres</p>
</div>""",
        "active": True,
    },
    {
        "alias": "data_retention_warning_7",
        "name": "ÚLTIMO AVISO — Borrado definitivo en 7 días",
        "subject": "ÚLTIMO AVISO: Borrado definitivo de tu cuenta de SkiFlow en 7 días",
        "body": """<div style="font-family: 'Helvetica Neue', Arial, sans-serif; max-width: 600px; margin: 0 auto; padding: 40px 20px;">
  <div style="text-align: center; margin-bottom: 32px;">
    <h1 style="color: #dc2626; font-size: 28px; margin: 0;">⚠️ SkiFlow Rental</h1>
  </div>
  <div style="background-color: #fef2f2; border: 2px solid #fca5a5; border-radius: 12px; padding: 24px; margin: 0 0 24px 0;">
    <h2 style="color: #991b1b; font-size: 22px; margin: 0 0 12px 0;">ÚLTIMO AVISO: 7 días para el borrado total</h2>
    <p style="color: #7f1d1d; font-size: 16px; margin: 0;">Hola <strong>{{shop_name}}</strong>, el <strong>{{deletion_date}}</strong> se eliminarán de forma permanente e irreversible todos los datos de tu cuenta.</p>
  </div>
  <p style="color: #374151; font-size: 16px; line-height: 1.6;">
    Tu suscripción expiró el <strong>{{expiry_date}}</strong>. Esta es tu <strong>última oportunidad</strong> para:
  </p>
  <ul style="color: #374151; font-size: 16px; line-height: 2;">
    <li>📂 Exportar tus facturas y documentos fiscales</li>
    <li>🔄 Reactivar tu suscripción y conservar todos tus datos</li>
  </ul>
  <p style="color: #374151; font-size: 16px; line-height: 1.6;">
    <strong>Después del {{deletion_date}}, no habrá posibilidad de recuperación.</strong>
  </p>
  <div style="text-align: center; margin: 32px 0;">
    <a href="{{plans_url}}" style="background-color: #dc2626; color: white; padding: 16px 36px; text-decoration: none; border-radius: 8px; font-weight: bold; font-size: 16px;">Reactivar ahora — Última oportunidad</a>
  </div>
  <p style="color: #6b7280; font-size: 14px;">Si tienes dudas urgentes, responde a este email inmediatamente.</p>
  <hr style="border: none; border-top: 1px solid #e5e7eb; margin: 32px 0;" />
  <p style="color: #9ca3af; font-size: 12px; text-align: center;">SkiFlow Rental - Software de gestión de alquileres</p>
</div>""",
        "active": True,
    },
    {
        "alias": "subscription_ending_soon",
        "name": "Suscripción cancelada — quedan 7 días",
        "subject": "SkiFlow: Tu plan {{plan_name}} expira en 7 días",
        "body": """<div style="font-family: 'Helvetica Neue', Arial, sans-serif; max-width: 600px; margin: 0 auto; padding: 40px 20px;">
  <div style="text-align: center; margin-bottom: 32px;">
    <h1 style="color: #1e3a8a; font-size: 28px; margin: 0;">SkiFlow Rental</h1>
  </div>
  <h2 style="color: #b45309; font-size: 22px;">Hola, {{shop_name}} — tu plan expira pronto</h2>
  <p style="color: #374151; font-size: 16px; line-height: 1.6;">
    Cancelaste tu suscripción <strong>{{plan_name}}</strong> y el acceso completo terminará el <strong>{{end_date}}</strong>. Solo te quedan <strong>7 días</strong>.
  </p>
  <div style="background-color: #fffbeb; border: 1px solid #fde68a; border-radius: 12px; padding: 24px; margin: 24px 0;">
    <p style="color: #92400e; font-size: 16px; font-weight: bold; margin: 0 0 8px 0;">¿Has cambiado de opinión?</p>
    <p style="color: #78350f; font-size: 15px; margin: 0;">Puedes reactivar tu suscripción ahora mismo y no perderás ni un solo dato. Tu cuenta y toda tu configuración seguirán intactas.</p>
  </div>
  <div style="text-align: center; margin: 32px 0;">
    <a href="{{plans_url}}" style="background-color: #1e3a8a; color: white; padding: 16px 36px; text-decoration: none; border-radius: 8px; font-weight: bold; font-size: 16px; display: inline-block;">Reactivar mi suscripción</a>
  </div>
  <p style="color: #374151; font-size: 15px; line-height: 1.6;">
    Si decides no reactivar, a partir del <strong>{{end_date}}</strong> tu cuenta pasará a <em>modo lectura</em>. Tus datos estarán seguros durante 60 días antes de ser eliminados definitivamente.
  </p>
  <p style="color: #6b7280; font-size: 14px;">¿Tienes dudas? Responde a este email y te ayudamos.</p>
  <hr style="border: none; border-top: 1px solid #e5e7eb; margin: 32px 0;" />
  <p style="color: #9ca3af; font-size: 12px; text-align: center;">SkiFlow Rental - Software de gestión de alquileres</p>
</div>""",
        "active": True,
    },
]


def _postmark_client():
    """Get a configured Postmark client."""
    token = os.environ.get("POSTMARK_SERVER_TOKEN")
    if not token:
        logger.warning("POSTMARK_SERVER_TOKEN not configured")
        return None
    from postmarker.core import PostmarkClient
    return PostmarkClient(server_token=token)


def render_template(template_text, variables: dict) -> str:
    """Replace {{variable}} placeholders with actual values."""
    result = template_text
    for key, value in variables.items():
        result = result.replace("{{" + key + "}}", str(value) if value else "")
    return result


async def seed_default_templates(db):
    """Insert default templates if they don't exist yet."""
    for tpl in DEFAULT_TEMPLATES:
        existing = await db.email_templates.find_one({"alias": tpl["alias"]})
        if not existing:
            await db.email_templates.insert_one({
                **tpl,
                "created_at": datetime.now(timezone.utc).isoformat(),
                "updated_at": datetime.now(timezone.utc).isoformat(),
            })
            logger.info(f"Seeded email template: {tpl['alias']}")


async def get_all_templates(db):
    """Return all email templates."""
    templates = []
    async for tpl in db.email_templates.find({}, {"_id": 0}):
        tpl["variables"] = TEMPLATE_VARIABLES.get(tpl["alias"], [])
        templates.append(tpl)
    return templates


async def get_template(db, alias: str):
    """Get a single template by alias."""
    tpl = await db.email_templates.find_one({"alias": alias}, {"_id": 0})
    if tpl:
        tpl["variables"] = TEMPLATE_VARIABLES.get(alias, [])
    return tpl


async def update_template(db, alias: str, subject: str, body: str, active: bool = True):
    """Update a template's subject and body."""
    result = await db.email_templates.update_one(
        {"alias": alias},
        {"$set": {
            "subject": subject,
            "body": body,
            "active": active,
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }}
    )
    return result.modified_count > 0


async def send_email(db, template_alias: str, recipient_email: str, data_model: dict, extra_log_fields: dict = None):
    """
    Core send function:
    1. Load template from DB
    2. Render subject + body with data_model
    3. Inject header logo if present
    4. Send via Postmark
    """
    template = await get_template(db, template_alias)
    if not template:
        logger.error(f"Email template '{template_alias}' not found")
        return {"success": False, "error": "Template not found"}

    if not template.get("active", True):
        logger.info(f"Email template '{template_alias}' is disabled, skipping send")
        return {"success": False, "error": "Template disabled"}

    subject = render_template(template["subject"], data_model)
    html_body = render_template(template["body"], data_model)

    # Inject header logo if present
    header_logo = template.get("header_logo")
    if header_logo:
        logo_html = f'<div style="text-align:center;margin-bottom:24px;"><img src="{header_logo}" alt="Logo" style="max-height:60px;max-width:200px;" /></div>'
        # Insert at the beginning of the body content
        html_body = logo_html + html_body

    client = _postmark_client()
    if not client:
        logger.error("Postmark client not available — email not sent")
        return {"success": False, "error": "Postmark not configured"}

    try:
        response = client.emails.send(
            From=f"SkiFlow Rental <{POSTMARK_FROM_EMAIL}>",
            To=recipient_email,
            Subject=subject,
            HtmlBody=html_body,
            Tag=template_alias,
            TrackOpens=True,
        )
        logger.info(f"Email sent: alias={template_alias}, to={recipient_email}, msg_id={response.get('MessageID')}")

        log_entry = {
            "log_id": str(uuid4()),
            "template_alias": template_alias,
            "recipient": recipient_email,
            "subject": subject,
            "message_id": response.get("MessageID"),
            "status": "sent",
            "sent_at": datetime.now(timezone.utc).isoformat(),
            "data_model": data_model,
        }
        if extra_log_fields:
            log_entry.update(extra_log_fields)
        await db.email_logs.insert_one(log_entry)

        return {"success": True, "message_id": response.get("MessageID")}

    except Exception as e:
        logger.error(f"Postmark send failed: alias={template_alias}, to={recipient_email}, error={e}")
        log_entry = {
            "log_id": str(uuid4()),
            "template_alias": template_alias,
            "recipient": recipient_email,
            "subject": subject,
            "status": "failed",
            "error": str(e),
            "sent_at": datetime.now(timezone.utc).isoformat(),
            "data_model": data_model,
        }
        if extra_log_fields:
            log_entry.update(extra_log_fields)
        await db.email_logs.insert_one(log_entry)
        return {"success": False, "error": str(e)}


async def send_test_email(db, template_alias: str, recipient_email: str):
    """Send a test email with sample data for all variables."""
    sample_data = {
        "shop_name": "Mi Tienda Demo",
        "plan_name": "Pro",
        "old_plan_name": "Basic",
        "trial_end_date": "1 de marzo de 2026",
        "login_url": "https://skiflowrental.com/login",
        "amount_paid": "1.754,50 EUR",
        "amount_due": "1.754,50 EUR",
        "next_billing_date": "16 de febrero de 2027",
        "retry_date": "23 de febrero de 2026",
        "invoice_url": "https://stripe.com/invoice/example",
        "update_payment_url": "https://skiflowrental.com/facturacion",
        "days_remaining": "3",
        "plans_url": "https://skiflowrental.com/seleccionar-plan",
        "access_end_date": "16 de febrero de 2027",
    }
    return await send_email(db, template_alias, recipient_email, sample_data)


TRIAL_DURATION_DAYS = 15

async def check_and_send_trial_reminders(db, reminder_days=3):
    """
    Find stores on trial that expire in `reminder_days` days and send a reminder email.
    Skips stores that already received a reminder (tracked in email_logs).
    Returns count of emails sent.
    """
    from datetime import timedelta
    now = datetime.now(timezone.utc)
    sent_count = 0

    # Find all trial stores that are active AND NOT explicitly cancelled
    trial_stores = []
    async for store in db.stores.find({"plan_type": "trial", "status": "active", "trial_cancelled": {"$ne": True}}):
        trial_start_str = store.get("trial_start_date")
        if not trial_start_str:
            continue
        try:
            trial_start = datetime.fromisoformat(trial_start_str.replace("Z", "+00:00"))
        except (ValueError, TypeError):
            continue

        trial_end = trial_start + timedelta(days=TRIAL_DURATION_DAYS)
        days_left = (trial_end - now).days

        if days_left <= reminder_days and days_left >= 0:
            trial_stores.append((store, trial_end, days_left))

    for store, trial_end, days_left in trial_stores:
        store_id = store["store_id"]

        # Check if reminder was already sent for this store
        already_sent = await db.email_logs.find_one({
            "template_alias": "trial_ending_reminder",
            "recipient": {"$exists": True},  # any recipient
            "status": "sent",
            "sent_at": {"$gte": (now - timedelta(days=reminder_days + 1)).isoformat()},
        })
        # More precise check: look for this store's admin
        admin = await db.users.find_one({"store_id": store_id, "role": "admin"})
        if not admin:
            continue

        already_sent = await db.email_logs.find_one({
            "template_alias": "trial_ending_reminder",
            "recipient": admin["username"],
            "status": "sent",
            "sent_at": {"$gte": (now - timedelta(days=reminder_days + 1)).isoformat()},
        })
        if already_sent:
            logger.info(f"Trial reminder already sent for store {store_id}, skipping")
            continue

        frontend_url = os.environ.get("FRONTEND_URL", "https://skiflowrental.com")
        result = await send_email(db, "trial_ending_reminder", admin["username"], {
            "shop_name": store.get("name", ""),
            "days_remaining": str(days_left),
            "trial_end_date": trial_end.strftime("%d de %B de %Y"),
            "plans_url": f"{frontend_url}/seleccionar-plan",
        })
        if result.get("success"):
            sent_count += 1

    logger.info(f"Trial reminder check complete: {sent_count} emails sent, {len(trial_stores)} stores approaching trial end")
    return {"sent": sent_count, "stores_checked": len(trial_stores)}



# ======================== SUBSCRIPTION ENDING SOON ========================

async def check_and_send_ending_soon_reminders(db) -> dict:
    """
    Daily cron helper: find stores with cancel_at_period_end=True
    whose subscription ends in exactly 7 days and send a reactivation nudge.
    """
    from datetime import timedelta
    now = datetime.now(timezone.utc)
    window_start = now + timedelta(days=6, hours=23)   # between 6d23h and 7d1h remaining
    window_end   = now + timedelta(days=7, hours=1)
    frontend_url = os.environ.get("FRONTEND_URL", "https://skiflowrental.com")

    sent_count = 0
    stores_checked = 0

    async for store in db.stores.find(
        {"subscription_cancel_at_period_end": True, "status": "active"},
        {"_id": 0}
    ):
        stores_checked += 1
        store_id  = store.get("store_id")
        shop_name = store.get("name", f"Tienda {store_id}")
        plan_name = (store.get("plan_type") or "").capitalize()
        ends_str  = store.get("subscription_ends_at")

        if not ends_str:
            continue

        try:
            ends_dt = datetime.fromisoformat(ends_str.replace("Z", "+00:00"))
            if ends_dt.tzinfo is None:
                ends_dt = ends_dt.replace(tzinfo=timezone.utc)
        except Exception:
            continue

        # Only notify if ending in the 7-day window
        if not (window_start <= ends_dt <= window_end):
            continue

        # Find admin user
        admin = await db.users.find_one(
            {"store_id": store_id, "role": {"$in": ["admin", "superadmin"]}},
            {"_id": 0, "username": 1}
        )
        if not admin:
            continue

        # Don't send twice for the same store
        already_sent = await db.email_logs.find_one({
            "template_alias": "subscription_ending_soon",
            "store_id": store_id,
            "status": "sent",
        })
        if already_sent:
            continue

        result = await send_email(
            db,
            "subscription_ending_soon",
            admin["username"],
            {
                "shop_name": shop_name,
                "plan_name": plan_name,
                "end_date": ends_dt.strftime("%d/%m/%Y"),
                "plans_url": f"{frontend_url}/facturacion",
            },
            extra_log_fields={"store_id": store_id},
        )
        if result.get("success"):
            sent_count += 1
            logger.info(f"Ending-soon email sent to store {store_id} ({shop_name}), plan ends {ends_dt.date()}")

    return {"sent": sent_count, "stores_checked": stores_checked}


# ======================== DATA RETENTION POLICY ========================
# Warnings sent at day 30 (30 days left) and day 53 (7 days left).

RETENTION_DAYS_TOTAL = 60
RETENTION_WARNING_DAYS = [30, 53]   # days elapsed at which warning emails are sent
RETENTION_DELETE_DAY   = 60         # day at which cascade deletion runs

# Collections that store per-store data (cascade delete targets)
STORE_COLLECTIONS_CASCADE = [
    "items", "item_types", "customers", "rentals", "rental_audit_log",
    "packs", "tariffs", "cash_sessions", "cash_closings", "cash_closures",
    "cash_movements", "settings", "users", "products", "sources",
    "integrations", "external_repairs", "maintenance", "payment_transactions",
    "counters", "inventory",
]

async def expire_manual_subscriptions(db) -> dict:
    """
    Daily cron helper: find manual subscriptions where subscription_ends_at has passed
    and mark them as 'expired' so the data-retention cron picks them up.
    """
    now = datetime.now(timezone.utc)
    expired_count = 0

    async for store in db.stores.find(
        {"subscription_origin": "manual", "status": "active"},
        {"_id": 0}
    ):
        ends_str = store.get("subscription_ends_at") or store.get("plan_expires_at")
        if not ends_str:
            continue
        try:
            ends_dt = datetime.fromisoformat(ends_str.replace("Z", "+00:00"))
            if ends_dt.tzinfo is None:
                ends_dt = ends_dt.replace(tzinfo=timezone.utc)
        except Exception:
            continue

        if ends_dt <= now:
            await db.stores.update_one(
                {"store_id": store["store_id"]},
                {"$set": {
                    "status": "expired",
                    "expired_at": now.isoformat(),
                }}
            )
            logger.info(f"Manual subscription expired for store {store['store_id']} ({store.get('name','')})")
            expired_count += 1

    return {"expired": expired_count}


async def run_data_retention_cron(db) -> dict:
    """
    Daily cron: enforce data-retention policy for expired stores.

    For each store with status == 'expired':
      - Day 30: send data_retention_warning_30 email (once)
      - Day 53: send data_retention_warning_7 email (once)
      - Day 60+: cascade-delete all store data, write audit log entry
    """
    from datetime import timedelta
    now = datetime.now(timezone.utc)
    frontend_url = os.environ.get("FRONTEND_URL", "https://skiflowrental.com")

    stats = {"warnings_30": 0, "warnings_7": 0, "deleted": 0, "errors": 0}

    expired_stores = []
    async for store in db.stores.find({"status": "expired"}, {"_id": 0}):
        expired_stores.append(store)

    for store in expired_stores:
        store_id  = store.get("store_id")
        shop_name = store.get("name", f"Tienda {store_id}")

        # Determine expiry date (subscription_ends_at > plan_expires_at > fallback)
        expiry_str = (
            store.get("subscription_ends_at") or
            store.get("plan_expires_at") or
            store.get("expired_at")
        )
        if not expiry_str:
            logger.warning(f"Retention cron: store {store_id} has no expiry date, skipping")
            continue

        try:
            expiry_dt = datetime.fromisoformat(expiry_str.replace("Z", "+00:00"))
            if expiry_dt.tzinfo is None:
                expiry_dt = expiry_dt.replace(tzinfo=timezone.utc)
        except Exception:
            logger.warning(f"Retention cron: store {store_id} invalid expiry date '{expiry_str}'")
            continue

        days_elapsed = (now - expiry_dt).days

        # Find admin email for this store
        admin = await db.users.find_one(
            {"store_id": store_id, "role": {"$in": ["admin", "superadmin"]}},
            {"_id": 0, "username": 1}
        )
        if not admin:
            # Try any user in the store
            admin = await db.users.find_one({"store_id": store_id}, {"_id": 0, "username": 1})

        expiry_friendly   = expiry_dt.strftime("%d/%m/%Y")
        deletion_date_dt  = expiry_dt + timedelta(days=RETENTION_DELETE_DAY)
        deletion_friendly = deletion_date_dt.strftime("%d/%m/%Y")
        plans_url         = f"{frontend_url}/seleccionar-plan"

        try:
            # ── DAY 60+: CASCADE DELETE ──────────────────────────────────────
            if days_elapsed >= RETENTION_DELETE_DAY:
                logger.info(f"Retention cron: DELETING store {store_id} ({shop_name}) after {days_elapsed} days")

                # Cascade delete all per-store collections
                for col_name in STORE_COLLECTIONS_CASCADE:
                    try:
                        col = db[col_name]
                        result = await col.delete_many({"store_id": store_id})
                        logger.info(f"  Deleted {result.deleted_count} docs from {col_name} for store {store_id}")
                    except Exception as col_err:
                        logger.error(f"  Error deleting {col_name} for store {store_id}: {col_err}")

                # Delete the store document itself
                await db.stores.delete_one({"store_id": store_id})

                # Audit log — keep for internal accounting, never delete
                await db.deletion_audit_log.insert_one({
                    "id": str(__import__("uuid").uuid4()),
                    "store_id": store_id,
                    "shop_name": shop_name,
                    "expiry_date": expiry_str,
                    "deleted_at": now.isoformat(),
                    "reason": f"Datos de la tienda '{shop_name}' (ID: {store_id}) eliminados por caducidad de {RETENTION_DELETE_DAY} días.",
                    "deleted_by": "data_retention_cron",
                })

                logger.info(f"Retention cron: store {store_id} DELETED and audit log written")
                stats["deleted"] += 1

            # ── DAY 53: LAST WARNING (7 days left) ──────────────────────────
            elif days_elapsed >= RETENTION_WARNING_DAYS[1]:
                if admin:
                    already_sent = await db.email_logs.find_one({
                        "template_alias": "data_retention_warning_7",
                        "store_id": store_id,
                        "status": "sent",
                    })
                    if not already_sent:
                        await send_email(db, "data_retention_warning_7", admin["username"], {
                            "shop_name": shop_name,
                            "expiry_date": expiry_friendly,
                            "deletion_date": deletion_friendly,
                            "plans_url": plans_url,
                        }, extra_log_fields={"store_id": store_id})
                        stats["warnings_7"] += 1
                        logger.info(f"Retention cron: sent 7-day warning to store {store_id}")

            # ── DAY 30: FIRST WARNING (30 days left) ────────────────────────
            elif days_elapsed >= RETENTION_WARNING_DAYS[0]:
                if admin:
                    already_sent = await db.email_logs.find_one({
                        "template_alias": "data_retention_warning_30",
                        "store_id": store_id,
                        "status": "sent",
                    })
                    if not already_sent:
                        await send_email(db, "data_retention_warning_30", admin["username"], {
                            "shop_name": shop_name,
                            "expiry_date": expiry_friendly,
                            "deletion_date": deletion_friendly,
                            "plans_url": plans_url,
                        }, extra_log_fields={"store_id": store_id})
                        stats["warnings_30"] += 1
                        logger.info(f"Retention cron: sent 30-day warning to store {store_id}")

        except Exception as e:
            logger.error(f"Retention cron: error processing store {store_id}: {e}")
            stats["errors"] += 1

    logger.info(f"Retention cron complete: {stats}")
    return {**stats, "stores_checked": len(expired_stores)}
