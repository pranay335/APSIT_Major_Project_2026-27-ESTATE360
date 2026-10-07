"""CLI Runner Script for Estate360 Voice Agent Simulator.
Phase 19 entry point.

Usage:
    python backend/scripts/run_cli_agent.py
or:
    python -m app.cli
"""
import os
import sys
from pathlib import Path

# Ensure stdout and stderr support UTF-8 (e.g. Rupee symbol ₹) on Windows consoles
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

# Ensure backend root is on sys.path
backend_dir = Path(__file__).resolve().parent.parent
if str(backend_dir) not in sys.path:
    sys.path.insert(0, str(backend_dir))

from app.cli import main

if __name__ == "__main__":
    main()
