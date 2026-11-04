"""Outbound Call Initiator for NEXUS Voice Agent
================================================
Triggers an outbound call using Twilio, connecting the callee to the
real-time NEXUS conversational AI voice server via ngrok.

Usage:
    python agent_sandbox/make_call.py --ngrok "https://xxxx.ngrok-free.app"
"""

import argparse
import os
import sys
from pathlib import Path
from dotenv import load_dotenv

sys.path.insert(0, str(Path(__file__).parent.parent))
load_dotenv(Path(__file__).parent.parent / ".env")

from twilio.rest import Client

ACCOUNT_SID = os.getenv("ESTATE360_TELEPHONY_ACCOUNT_SID", "")
AUTH_TOKEN = os.getenv("ESTATE360_TELEPHONY_AUTH_TOKEN", "")
TWILIO_NUMBER = os.getenv("ESTATE360_TWILIO_FROM_NUMBER", "")
# Destination for manual test calls. Override with --to or ESTATE360_TEST_TARGET_NUMBER.
TARGET_NUMBER = os.getenv("ESTATE360_TEST_TARGET_NUMBER", "+918237488172")


def initiate_call(ngrok_url: str, to_number: str = TARGET_NUMBER):
    if not ACCOUNT_SID or not AUTH_TOKEN or not TWILIO_NUMBER:
        raise SystemExit(
            "[Twilio] Missing credentials: set ESTATE360_TELEPHONY_ACCOUNT_SID, "
            "ESTATE360_TELEPHONY_AUTH_TOKEN and ESTATE360_TWILIO_FROM_NUMBER in backend/.env"
        )
    clean_url = ngrok_url.rstrip("/")
    twiml_url = f"{clean_url}/twiml"

    print(f"\n[Twilio] Initializing outbound call...")
    print(f"  From:  {TWILIO_NUMBER}")
    print(f"  To:    {to_number}")
    print(f"  TwiML: {twiml_url}\n")

    client = Client(ACCOUNT_SID, AUTH_TOKEN)
    call = client.calls.create(
        from_=TWILIO_NUMBER,
        to=to_number,
        url=twiml_url,
    )

    print(f"[Success] Call initiated! Call SID: {call.sid}")
    print("Answer your phone to start speaking with NEXUS AI!\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Make outbound AI voice call")
    parser.add_argument(
        "--ngrok",
        required=True,
        help="Your active ngrok public URL (e.g., https://xxxx.ngrok-free.app)",
    )
    parser.add_argument(
        "--to",
        default=TARGET_NUMBER,
        help="Destination phone number (default: your number)",
    )
    args = parser.parse_args()

    initiate_call(args.ngrok, args.to)
