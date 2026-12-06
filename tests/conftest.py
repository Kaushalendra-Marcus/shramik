"""Shared pytest fixtures.

The test suite runs against a throwaway SQLite database so it never touches
the demo database in ``data/``. Environment variables must be set before the
backend modules import configuration and create the engine.
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

TEST_DIR = Path(tempfile.mkdtemp(prefix="shramik-saathi-tests-"))
os.environ["DATABASE_URL"] = f"sqlite:///{(TEST_DIR / 'test.db').as_posix()}"
os.environ["SHRAMIK_DATA_DIR"] = str(TEST_DIR / "data")
os.environ["SHRAMIK_STAFF_KEY"] = "test-staff"
os.environ["WHATSAPP_VERIFY_TOKEN"] = "test-verify"
os.environ["LLM_ENABLED"] = "false"
os.environ["AUTH_REQUIRED"] = "false"
os.environ["STAFF_DEMO_ROLE"] = "platform-admin"
os.environ["COOKIE_SECURE"] = "false"
os.environ["RATE_LIMIT_ENABLED"] = "false"
os.environ["OTP_DEMO_CODE"] = "123456"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from backend.main import app  # noqa: E402
from backend.migrations import upgrade_database  # noqa: E402

STAFF_HEADERS = {"X-Staff-Key": "test-staff"}


@pytest.fixture(scope="session")
def client():
    upgrade_database()
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture(autouse=True)
def fresh_demo(client):
    response = client.post("/api/demo/reset")
    assert response.status_code == 200, response.text
    return response.json()


def chat(client, worker_id: str, message: str, language: str = "hi") -> dict:
    response = client.post(
        "/api/chat",
        json={"worker_id": worker_id, "message": message, "language": language},
    )
    assert response.status_code == 200, response.text
    return response.json()
