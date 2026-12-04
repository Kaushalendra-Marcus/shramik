"""Demo controls and health information."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.agent.graph import LANGGRAPH_AVAILABLE, bootstrap
from backend.config import LLM_ENABLED, VOICE_ENABLED
from backend.database import get_db
from backend.models import Worker
from backend.services import memory, seed
from backend.services.schemes import store

router = APIRouter(tags=["demo"])


@router.get("/health")
def health(db: Session = Depends(get_db)):
    return {
        "status": "ok",
        "langgraph": LANGGRAPH_AVAILABLE,
        "llm_enabled": LLM_ENABLED,
        "voice_enabled": VOICE_ENABLED,
        "workers": len(db.scalars(select(Worker)).all()),
        "schemes": store.version_stamp(),
    }


@router.post("/demo/reset")
def reset_demo(db: Session = Depends(get_db)):
    seed.reset(db)
    payload = bootstrap(db, worker_id="ram-singh-demo")
    return {
        "ok": True,
        "message": "Demo data reset. Ram Singh is returning after 14 days.",
        "bootstrap": payload,
    }


@router.get("/demo/workers")
def demo_workers(db: Session = Depends(get_db)):
    workers = db.scalars(select(Worker).order_by(Worker.created_at)).all()
    tags = {
        "ram-singh-demo": "14 दिन बाद लौटे — शिक्षा आवेदन अधूरा",
        "sunita-devi-demo": "लेबर कार्ड नवीनीकरण",
        "arjun-kumar-demo": "लेबर कार्ड नहीं",
        "meena-devi-demo": "मातृत्व सहायता",
    }
    return {
        "workers": [
            {
                "id": worker.id,
                "name": worker.name,
                "district": worker.district,
                "tag": tags.get(worker.id, ""),
                "last_active_label": memory.format_last_active(worker.last_active_at),
                "returning": memory.is_returning(worker),
            }
            for worker in workers
        ]
    }
