"""Sandbox config — reads from backend/.env directly using python-dotenv.
Keeps the sandbox independent of the main FastAPI app wiring.
"""
import os
from pathlib import Path
from dotenv import load_dotenv

# backend/.env is one directory up from agent_sandbox/
_env_path = Path(__file__).parent.parent / ".env"
load_dotenv(dotenv_path=_env_path, override=False)


def get_groq_api_key() -> str:
    key = os.getenv("ESTATE360_GROQ_API_KEY", "")
    if not key:
        raise RuntimeError(
            "\n\n[NEXUS Sandbox] ESTATE360_GROQ_API_KEY is not set in backend/.env\n"
            "Add your Groq API key (get one free at https://console.groq.com) to:\n"
            f"  {_env_path}\n"
            "Like this:  ESTATE360_GROQ_API_KEY=gsk_xxxxxxxxxxxxxxxxxxxx\n"
        )
    return key
