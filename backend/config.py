"""Application configuration.

All settings are environment-driven so the same code runs in the demo,
in Docker, or against a managed PostgreSQL instance.
"""

from __future__ import annotations

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
SCHEMES_DIR = BASE_DIR / "schemes"
CONTENT_DIR = BASE_DIR / "content"
INTEGRATIONS_DIR = BASE_DIR / "integrations"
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

# Worker authentication is opt-in so the public demo keeps its zero-friction
# worker switcher. Production deployments set AUTH_REQUIRED=true.
AUTH_REQUIRED = os.getenv("AUTH_REQUIRED", "false").lower() in {"1", "true", "yes"}
STAFF_SESSION_ONLY = os.getenv("STAFF_SESSION_ONLY", "false").lower() in {"1", "true", "yes"}
STAFF_DEMO_ROLE = os.getenv("STAFF_DEMO_ROLE", "platform-admin")
OTP_TTL_SECONDS = int(os.getenv("OTP_TTL_SECONDS", "300"))
OTP_RESEND_SECONDS = int(os.getenv("OTP_RESEND_SECONDS", "60"))
OTP_MAX_ATTEMPTS = int(os.getenv("OTP_MAX_ATTEMPTS", "6"))
OTP_LOCK_SECONDS = int(os.getenv("OTP_LOCK_SECONDS", "900"))
OTP_DEMO_CODE = os.getenv("OTP_DEMO_CODE", "")
ACCESS_TOKEN_TTL_SECONDS = int(os.getenv("ACCESS_TOKEN_TTL_SECONDS", "1800"))
REFRESH_TOKEN_TTL_SECONDS = int(os.getenv("REFRESH_TOKEN_TTL_SECONDS", "2592000"))
SESSION_ABSOLUTE_TTL_SECONDS = int(os.getenv("SESSION_ABSOLUTE_TTL_SECONDS", "7776000"))
COOKIE_SECURE = os.getenv("COOKIE_SECURE", "true").lower() in {"1", "true", "yes"}
AUDIT_PEPPER = os.getenv("AUDIT_PEPPER", "demo-audit-pepper")
TOKEN_PEPPER = os.getenv("TOKEN_PEPPER", "demo-token-pepper")
RATE_LIMIT_ENABLED = os.getenv("RATE_LIMIT_ENABLED", "true").lower() in {"1", "true", "yes"}
MAX_JSON_BYTES = int(os.getenv("MAX_JSON_BYTES", str(2 * 1024 * 1024)))


def auth_required() -> bool:
    """Read at request time so tests and operators can toggle enforcement."""

    return os.getenv("AUTH_REQUIRED", str(AUTH_REQUIRED)).lower() in {"1", "true", "yes"}


def cookie_secure() -> bool:
    return os.getenv("COOKIE_SECURE", str(COOKIE_SECURE)).lower() in {"1", "true", "yes"}
# Browser origins allowed to call the API from another site. The default allows
# the split Vercel frontend; set this to a comma-separated allowlist to tighten.
CORS_ORIGINS = [
    origin.strip()
    for origin in os.getenv("CORS_ORIGINS", "*").split(",")
    if origin.strip()
]
TRUSTED_ORIGINS = CORS_ORIGINS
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

# External integration adapters. Nothing is live by default: the registry is
# the source of truth, and an adapter must be both registered as live and
# allowlisted here before the UI may advertise it. Sandbox adapters are only
# reachable from staff tooling and never from the worker submission flow.
INTEGRATION_SANDBOX = os.getenv("INTEGRATION_SANDBOX", "false").lower() in {"1", "true", "yes"}
INTEGRATION_ENABLED = {
    item.strip()
    for item in os.getenv("INTEGRATION_ENABLED", "").split(",")
    if item.strip()
}
INTEGRATION_SCOPES: dict[str, dict[str, list[str]]] = {}
_raw_scopes = os.getenv("INTEGRATION_SCOPES", "").strip()
if _raw_scopes:
    try:
        import json as _json

        _parsed = _json.loads(_raw_scopes)
        if isinstance(_parsed, dict):
            INTEGRATION_SCOPES = {
                str(key): {
                    "districts": [str(item) for item in (value or {}).get("districts", [])],
                    "schemes": [str(item) for item in (value or {}).get("schemes", [])],
                }
                for key, value in _parsed.items()
                if isinstance(value, dict)
            }
    except ValueError:
        INTEGRATION_SCOPES = {}
INTEGRATION_MAX_RETRIES = int(os.getenv("INTEGRATION_MAX_RETRIES", "2"))
INTEGRATION_RETRY_BACKOFF_SECONDS = float(os.getenv("INTEGRATION_RETRY_BACKOFF_SECONDS", "0.05"))
INTEGRATION_CONTRACT_MAX_AGE_DAYS = int(os.getenv("INTEGRATION_CONTRACT_MAX_AGE_DAYS", "180"))

for directory in (DATA_DIR, UPLOAD_DIR, UPLOAD_DIR / "demo"):
    directory.mkdir(parents=True, exist_ok=True)
