"""Instant Collateral Dispatch Service.
Sends project brochures, floor plans, and pricing sheets via Brevo SMTP email.
"""
import asyncio
import logging
import os
from pathlib import Path
from typing import Any

from app.core.config import settings
from app.services.channels.providers import get_email_provider
from app.services.channels.schemas import Attachment

logger = logging.getLogger(__name__)

ASSETS_DIR = Path(__file__).parent.parent.parent / "assets"
DEFAULT_BROCHURE_FILENAME = "Estate360_Grandeur_Thane_Brochure.pdf"


def get_brochure_bytes(filename: str = DEFAULT_BROCHURE_FILENAME) -> bytes | None:
    """Reads project brochure PDF bytes from the assets directory."""
    path = ASSETS_DIR / filename
    if path.exists():
        try:
            return path.read_bytes()
        except Exception as e:
            logger.error("Failed to read brochure at %s: %s", path, e)
    return None


async def send_brochure_collateral(
    to_email: str,
    lead_name: str = "Valued Customer",
    project_name: str = "Estate360 Grandeur Thane",
    custom_note: str | None = None,
) -> dict[str, Any]:
    """Sends a project brochure PDF via email to a prospective lead."""
    if not to_email or "@" not in to_email:
        return {"success": False, "error": "Invalid email address"}

    provider = get_email_provider()
    brochure_data = get_brochure_bytes()

    attachments = []
    if brochure_data:
        attachments.append(
            Attachment(
                filename="Estate360_Grandeur_Thane_Brochure.pdf",
                content_type="application/pdf",
                data=brochure_data,
            )
        )

    subject = f"Official Brochure & Details: {project_name}"
    
    html_content = f"""
    <!DOCTYPE html>
    <html>
    <head>
        <meta charset="utf-8">
        <style>
            body {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif; line-height: 1.6; color: #333; }}
            .container {{ max-width: 600px; margin: 0 auto; padding: 20px; border: 1px solid #e2e8f0; border-radius: 8px; }}
            .header {{ background-color: #0f172a; color: white; padding: 24px; border-radius: 6px 6px 0 0; text-align: center; }}
            .content {{ padding: 24px; background-color: #ffffff; }}
            .badge {{ display: inline-block; background-color: #e0f2fe; color: #0369a1; padding: 4px 10px; border-radius: 4px; font-weight: bold; font-size: 13px; }}
            .feature-box {{ background-color: #f8fafc; border-left: 4px solid #3b82f6; padding: 14px; margin: 16px 0; }}
            .footer {{ font-size: 12px; color: #64748b; margin-top: 24px; padding-top: 16px; border-top: 1px solid #e2e8f0; }}
        </style>
    </head>
    <body>
        <div class="container">
            <div class="header">
                <h1 style="margin: 0; font-size: 24px;">Estate360</h1>
                <p style="margin: 4px 0 0 0; font-size: 14px; opacity: 0.85;">Luxury Real Estate Residences</p>
            </div>
            <div class="content">
                <p>Dear {lead_name},</p>
                <p>Thank you for speaking with our property specialist regarding <strong>{project_name}</strong>. As requested during our conversation, we have attached the official project brochure and specifications to this email.</p>
                
                <div class="feature-box">
                    <p style="margin: 0 0 6px 0;"><strong>Project Overview:</strong></p>
                    <ul style="margin: 0; padding-left: 20px;">
                        <li><strong>Location:</strong> Prime Thane West (Ghodbunder & Majiwada Junction)</li>
                        <li><strong>Configurations:</strong> Luxury 1, 2, and 3 BHK Apartments</li>
                        <li><strong>Amenities:</strong> Rooftop Infinity Pool, Grand Clubhouse, State-of-the-Art Gym, 24/7 Security & EV Stations</li>
                        <li><strong>MahaRERA:</strong> DEMO-RERA-001 (Fully RERA Approved)</li>
                        <li><strong>Possession:</strong> December 2026</li>
                    </ul>
                </div>

                <p>Please find the complete brochure attached as a PDF for floor plans, carpet areas, and detailed tower layouts.</p>
                <p>If you would like to schedule an exclusive site visit or explore tailored financial payment plans, simply reply directly to this email or speak with your assigned advisor.</p>
                
                <div class="footer">
                    <p style="margin: 0;">Estate360 CRM & Property Advisory • MahaRERA Reg. DEMO-RERA-001<br>
                    This is an authorized customer communication regarding your property inquiry.</p>
                </div>
            </div>
        </div>
    </body>
    </html>
    """

    plain_body = (
        f"Dear {lead_name},\n\n"
        f"Thank you for speaking with us regarding {project_name}. "
        f"As requested, please find attached the official project brochure containing floor plans, "
        f"pricing, and amenities.\n\n"
        f"Project: {project_name}\n"
        f"Location: Thane West\n"
        f"RERA: DEMO-RERA-001\n\n"
        f"Best regards,\nEstate360 Advisory Team"
    )

    try:
        res = await provider.send(
            to=to_email,
            subject=subject,
            body=plain_body,
            attachments=attachments,
            html=html_content,
        )
        logger.info("Sent brochure email for %r to %r status=%r", project_name, to_email, res.status)
        return {"success": True, "status": res.status.value, "recipient": to_email, "project": project_name}
    except Exception as e:
        logger.error("Failed to send brochure email to %r: %s", to_email, e)
        return {"success": False, "error": str(e), "recipient": to_email}
