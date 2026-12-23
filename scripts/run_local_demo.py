#!/usr/bin/env python
"""
Start TakeMyTicket locally without Docker/YDB using in-memory store + demo data.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
APP_DIR = ROOT_DIR / "app"
sys.path.insert(0, str(APP_DIR))

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
os.environ["APP_STORAGE_BACKEND"] = "memory"
os.environ["APP_DEMO_SEED"] = "1"
os.environ.setdefault("DJANGO_DEBUG", "true")

from django.core.management import execute_from_command_line  # noqa: E402

if __name__ == "__main__":
    print("Starting local demo at http://127.0.0.1:8000/")
    print("Organizer login: organizer@takemyticket.local / ChangeMe123!")
    execute_from_command_line(["manage.py", "runserver", "127.0.0.1:8000", "--noreload"])
