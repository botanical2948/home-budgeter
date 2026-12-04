"""Where the app keeps its data. Override with environment variables if needed."""

import os
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("BUDGET_DATA_DIR", PROJECT_DIR / "data"))
BACKUPS_TO_KEEP = 30


def db_url() -> str:
    return os.environ.get("BUDGET_DB_URL") or f"sqlite:///{DATA_DIR / 'budget.db'}"


def backup_check_seconds() -> float:
    """How often the running app checks whether today's backup exists yet."""
    return float(os.environ.get("BUDGET_BACKUP_CHECK_SECONDS", 3600))


def backups_enabled() -> bool:
    return os.environ.get("BUDGET_BACKUP", "1") != "0"


def allowed_hosts() -> list[str]:
    """Host names the app answers to. Add more (comma-separated) with BUDGET_ALLOWED_HOSTS, e.g.
    to reach it by this machine's name: BUDGET_ALLOWED_HOSTS=mypc.local"""
    extra = os.environ.get("BUDGET_ALLOWED_HOSTS", "")
    return ["localhost", "127.0.0.1", "[::1]", *(h.strip() for h in extra.split(",") if h.strip())]
