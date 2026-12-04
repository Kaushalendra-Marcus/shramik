"""Readable English labels for the seeded demo workers.

User-entered names are always shown exactly as typed. The seeded profiles are
stored in Hindi because that is the default demo language, so English mode maps
the four known names to their transliterations.
"""

from __future__ import annotations

from backend.models import Worker

EN_WORKER_NAMES = {
    "राम सिंह": "Ram Singh",
    "सुनीता देवी": "Sunita Devi",
    "अर्जुन कुमार": "Arjun Kumar",
    "मीना देवी": "Meena Devi",
}


def display_worker_name(worker: Worker, language: str = "hi") -> str:
    if language == "en":
        return EN_WORKER_NAMES.get(worker.name or "", worker.name or "worker")
    return worker.name or "श्रमिक"
