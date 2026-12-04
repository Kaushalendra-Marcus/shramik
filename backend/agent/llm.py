"""Optional multilingual LLM extraction layer.

Disabled by default. Deterministic rules remain the source of truth; the LLM
can only fill in profile slots that the rule engine did not catch.
"""

from __future__ import annotations

import json
import logging
from typing import Any

import httpx

from backend.config import LLM_API_KEY, LLM_BASE_URL, LLM_ENABLED, LLM_MODEL
from backend.models import Worker

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """You extract worker profile facts for an Indian welfare assistant.
Return ONLY a JSON object with these keys:
name (string or null), district (string or null), age (int or null),
days_worked_12m (int or null), registered_worker (bool or null),
registration_active (bool or null), membership_months (int or null),
children (array of objects with age, gender, in_school, class_level, or null),
facts (object that may include recent_childbirth, institutional_delivery,
medical_treatment, ayushman_covered, hospital_empanelled,
death_disability_event, daughter_married, birth_order, spouse_age).
Do not guess. Use null when the message does not clearly state a value.
Districts are in Uttar Pradesh. Return no prose."""


def enrich(worker: Worker, message: str) -> dict[str, Any]:
    if not LLM_ENABLED or not LLM_API_KEY:
        return {}
    try:
        response = httpx.post(
            f"{LLM_BASE_URL.rstrip('/')}/chat/completions",
            headers={"Authorization": f"Bearer {LLM_API_KEY}"},
            json={
                "model": LLM_MODEL,
                "temperature": 0,
                "response_format": {"type": "json_object"},
                "messages": [
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {
                        "role": "user",
                        "content": f"Known profile: {json.dumps({
                            'name': worker.name,
                            'district': worker.district,
                            'age': worker.age,
                            'days_worked_12m': worker.days_worked_12m,
                            'registered_worker': worker.registered_worker,
                            'children': worker.children,
                        }, ensure_ascii=False)}\nMessage: {message}",
                    },
                ],
            },
            timeout=6.0,
        )
        response.raise_for_status()
        content = response.json()["choices"][0]["message"]["content"]
        data = json.loads(content)
        if not isinstance(data, dict):
            return {}
        allowed = {
            "name", "district", "age", "days_worked_12m", "registered_worker",
            "registration_active", "membership_months", "children", "facts",
        }
        clean: dict[str, Any] = {}
        for key, value in data.items():
            if key not in allowed or value is None:
                continue
            if key == "age" and isinstance(value, int) and not 14 <= value <= 90:
                continue
            if key == "days_worked_12m" and isinstance(value, int) and not 0 <= value <= 365:
                continue
            clean[key] = value
        return clean
    except Exception as exc:  # pragma: no cover - network dependent
        logger.warning("Optional LLM extraction failed: %s", exc)
        return {}
