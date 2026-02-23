"""Create password_reset email template in MongoDB."""
import asyncio
from motor.motor_asyncio import AsyncIOMotorClient
import os

MONGO_URL = os.environ.get("MONGO_URL", "")
DB_NAME = os.environ.get("DB_NAME", "skiflow_production")

TEMPLATE = {
    "alias": "password_reset",
    "name": "Recuperación de Contraseña",
    "subject": "Recupera tu contraseña de SkiFlow Rental",
    "active": True,
    "body": """<div style="font-family: 'Helvetica Neue', Arial, sans-serif; max-width: 600px; margin: 0 auto; padding: 40px 20px; background-color: #ffffff;">
  <div style="text-align: center; margin-bottom: 32px;">
    <h1 style="color: #1e3a8a; font-size: 28px; margin: 0; font-weight: 800;">SkiFlow Rental</h1>
  </div>

  <div style="background: linear-gradient(135deg, #1e3a8a 0%, #7c3aed 100%); border-radius: 12px; padding: 32px; text-align: center; margin-bottom: 32px;">
    <div style="background: white; border-radius: 50%; width: 64px; height: 64px; margin: 0 auto 16px; display: flex; align-items: center; justify-content: center;">
      <span style="font-size: 32px;">🔐</span>
    </div>
    <h2 style="color: white; font-size: 24px; margin: 0 0 8px;">Recupera tu contraseña</h2>
    <p style="color: rgba(255,255,255,0.85); font-size: 15px; margin: 0;">Hemos recibido una solicitud para restablecer la contraseña de tu cuenta.</p>
  </div>

  <p style="color: #374151; font-size: 16px; line-height: 1.6; margin-bottom: 8px;">
    Haz clic en el botón de abajo para crear una nueva contraseña. El enlace es válido durante <strong>{{expiry_hours}} hora(s)</strong>.
  </p>

  <div style="text-align: center; margin: 32px 0;">
    <a href="{{reset_url}}"
       style="background: linear-gradient(135deg, #1e3a8a 0%, #7c3aed 100%); color: white; padding: 16px 40px; text-decoration: none; border-radius: 8px; font-weight: bold; font-size: 16px; display: inline-block;">
      Restablecer contraseña
    </a>
  </div>

  <div style="background: #f9fafb; border-radius: 8px; padding: 16px; margin-bottom: 24px;">
    <p style="color: #6b7280; font-size: 13px; margin: 0;">
      Si el botón no funciona, copia y pega este enlace en tu navegador:<br/>
      <a href="{{reset_url}}" style="color: #1e3a8a; word-break: break-all;">{{reset_url}}</a>
    </p>
  </div>

  <p style="color: #9ca3af; font-size: 13px; line-height: 1.5;">
    Si no solicitaste este cambio, puedes ignorar este email. Tu contraseña seguirá siendo la misma.<br/>
    Este enlace expirará en {{expiry_hours}} hora(s) por motivos de seguridad.
  </p>

  <hr style="border: none; border-top: 1px solid #e5e7eb; margin: 32px 0;" />
  <p style="color: #9ca3af; font-size: 12px; text-align: center;">
    © SkiFlow Rental · <a href="https://skiflowrental.com" style="color: #9ca3af;">skiflowrental.com</a>
  </p>
</div>""",
}


async def main():
    client = AsyncIOMotorClient(MONGO_URL)
    db = client[DB_NAME]

    existing = await db.email_templates.find_one({"alias": "password_reset"})
    if existing:
        await db.email_templates.update_one({"alias": "password_reset"}, {"$set": TEMPLATE})
        print("Updated password_reset template")
    else:
        await db.email_templates.insert_one(TEMPLATE)
        print("Created password_reset template")

    # Create TTL index for reset tokens (auto-expire after 2 hours)
    await db.password_reset_tokens.create_index(
        "expires_at",
        expireAfterSeconds=0,
        background=True,
    )
    print("TTL index on password_reset_tokens ensured")
    client.close()


asyncio.run(main())
