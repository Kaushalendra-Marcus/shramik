"""Search endpoints for workers and staff."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.services import search, staff_auth
from backend.services.staff_auth import StaffPrincipal

router = APIRouter(tags=["search"])


@router.get("/search")
def content_search(
    q: str = Query(min_length=2, max_length=120),
    language: Literal["hi", "en"] = "hi",
    category: str | None = Query(default=None, max_length=40),
    doc_type: str | None = Query(default=None, max_length=80),
    limit: int = 20,
):
    return search.search_content(
        q,
        language,
        category=category,
        doc_type=doc_type,
        limit=limit,
    )
