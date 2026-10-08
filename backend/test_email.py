import asyncio
import os
from dotenv import load_dotenv
from app.services.channels.providers import get_email_provider
from app.services.channels.schemas import Attachment

# Load environment variables from .env
load_dotenv()

async def test_email():
    provider = get_email_provider()
    
    # We will send the test email to the verified sender email itself
    # to avoid needing a separate destination address for the test.
    test_email_address = os.getenv("ESTATE360_SMTP_FROM") or os.getenv("ESTATE360_SMTP_USER")
    
    print(f"Using provider: {provider.name}")
    if provider.name == "simulated-email":
        print("Warning: SMTP_HOST is not set properly, using SIMULATED email.")
        return

    print(f"Attempting to send a test email to: {test_email_address}")
    
    try:
        result = await provider.send(
            to=test_email_address,
            subject="Estate360: Test Email Configuration",
            body="If you are seeing this, your Brevo SMTP configuration for Estate360 is working perfectly!\n\n- The Estate360 Backend",
            attachments=[]
        )
        print(f"Success! Result: {result.status.value}")
    except Exception as e:
        print(f"Failed to send email. Error: {e}")

if __name__ == "__main__":
    asyncio.run(test_email())
