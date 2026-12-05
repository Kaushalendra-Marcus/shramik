"""Application configuration.

All settings are environment-driven so the same code runs in the demo,
in Docker, or against a managed PostgreSQL instance.
"""

from __future__ import annotations

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
SCHEMES_DIR = BASE_DIR / "schemes"
STATIC_DIR = BASE_DIR / "static"
DATA_DIR = Path(os.getenv("SHRAMIK_DATA_DIR", BASE_DIR / "data"))
UPLOAD_DIR = DATA_DIR / "uploads"

DATABASE_URL = os.getenv(
    "DATABASE_URL",
    f"sqlite:///{(DATA_DIR / 'shramik.db').as_posix()}",
)

APP_NAME = "Shramik Saathi AI"
APP_TAGLINE = "आपका AI कल्याण सहायक"
APP_VERSION = "1.0.0"

STAFF_KEY = os.getenv("SHRAMIK_STAFF_KEY", "demo-staff")
# Optional release-manifest guard. When set, startup requires this revision.
EXPECTED_DB_REVISION = os.getenv("SHRAMIK_EXPECTED_DB_REVISION", "")
# Browser origins allowed to call the API from another site. The default allows
# the split Vercel frontend; set this to a comma-separated allowlist to tighten.
CORS_ORIGINS = [
    origin.strip()
    for origin in os.getenv("CORS_ORIGINS", "*").split(",")
    if origin.strip()
]
WHATSAPP_VERIFY_TOKEN = os.getenv("WHATSAPP_VERIFY_TOKEN", "shramik-demo-verify")
WHATSAPP_TOKEN = os.getenv("WHATSAPP_TOKEN", "")
WHATSAPP_PHONE_NUMBER_ID = os.getenv("WHATSAPP_PHONE_NUMBER_ID", "")
WHATSAPP_APP_SECRET = os.getenv("WHATSAPP_APP_SECRET", "")
WHATSAPP_API_VERSION = os.getenv("WHATSAPP_API_VERSION", "v21.0")

# Optional multilingual LLM layer. The deterministic agent works without it.
LLM_ENABLED = os.getenv("LLM_ENABLED", "false").lower() in {"1", "true", "yes"}
LLM_BASE_URL = os.getenv("LLM_BASE_URL", "https://api.openai.com/v1")
LLM_API_KEY = os.getenv("LLM_API_KEY", "")
LLM_MODEL = os.getenv("LLM_MODEL", "gpt-4o-mini")

# Optional speech layer. Browser voice is the default demo path.
BHASHINI_STT_URL = os.getenv("BHASHINI_STT_URL", "")
BHASHINI_TTS_URL = os.getenv("BHASHINI_TTS_URL", "")
BHASHINI_API_KEY = os.getenv("BHASHINI_API_KEY", "")
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")

TESSERACT_CMD = os.getenv("TESSERACT_CMD", "")
MAX_UPLOAD_BYTES = int(os.getenv("MAX_UPLOAD_BYTES", str(10 * 1024 * 1024)))
VOICE_ENABLED = os.getenv("VOICE_ENABLED", "true").lower() in {"1", "true", "yes"}

RETURNING_WORKER_HOURS = int(os.getenv("RETURNING_WORKER_HOURS", "12"))

for directory in (DATA_DIR, UPLOAD_DIR, UPLOAD_DIR / "demo"):
    directory.mkdir(parents=True, exist_ok=True)
