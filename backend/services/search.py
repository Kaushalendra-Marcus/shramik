"""Multilingual search over schemes, document guidance and help content.

The index is derived from the source-of-truth JSON files and can be rebuilt at
any time. If the index cannot refresh, the last good snapshot is searched and
the response says so. No chat transcript or document content is indexed.
"""

from __future__ import annotations

import difflib
import json
import re
import unicodedata
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.config import CONTENT_DIR
from backend.models import Worker
from backend.services import applications as apps
from backend.services import rules
from backend.services.schemes import SchemeStore, store

TOKEN = re.compile(r"[a-z0-9\u0900-\u097f]+", re.IGNORECASE)

SYNONYMS = {
    "yojna": "yojana",
    "yojana": "scheme",
    "yojnaon": "yojana",
    "scholership": "scholarship",
    "chatravriti": "scholarship",
    "chhatravriti": "scholarship",
    "chhatravritti": "scholarship",
    "छात्रवृति": "छात्रवृत्ति",
    "छात्रवृत्ति": "scholarship",
    "शिक्षा": "education",
    "scholarship": "education",
    "kanya": "marriage",
    "vivah": "marriage",
    "shaadi": "marriage",
    "मातृत्व": "maternity",
    "maternity": "maternity",
    "गर्भ": "maternity",
    "ilaaj": "medical",
    "ilaj": "medical",
    "bimari": "medical",
    "बीमारी": "medical",
    "health": "medical",
    "aawas": "housing",
    "awas": "housing",
    "आवास": "housing",
    "housing": "housing",
    "mrtyu": "death",
    "mrityu": "death",
    "मृत्यु": "death",
    "death": "death",
    "divyang": "disability",
    "दिव्यांग": "disability",
    "disability": "disability",
    "labour": "labour",
    "labor": "labour",
    "shramik": "worker",
    "mazdoor": "worker",
    "श्रमिक": "worker",
    "worker": "worker",
    "kagaz": "document",
    "kagaj": "document",
    "dastavez": "document",
    "दस्तावेज": "document",
    "दस्तावेज़": "document",
    "document": "document",
    "paisa": "benefit",
    "paise": "benefit",
    "rakam": "benefit",
    "राशि": "benefit",
    "benefit": "benefit",
    "apply": "application",
    "aavedan": "application",
    "आवेदन": "application",
    "application": "application",
}

KIND_ORDER = {"scheme": 0, "document": 1, "help": 2}


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFC", text or "").lower()
    text = text.replace("’", "'").replace("–", "-")
    return " ".join(TOKEN.findall(text))


def tokens(text: str) -> list[str]:
    return [_canonical(token) for token in normalize(text).split()]


def _canonical(token: str) -> str:
    for _ in range(4):
        mapped = SYNONYMS.get(token)
        if not mapped or mapped == token:
            break
        token = mapped
    return token


def _close(left: str, right: str) -> float:
    if left == right:
        return 1.0
    if len(left) < 3 or len(right) < 3:
        return 0.0
    if left.startswith(right) or right.startswith(left):
        return 0.8
    return difflib.SequenceMatcher(None, left, right).ratio()


@dataclass
class Entry:
    kind: str
    id: str
    title_hi: str
    title_en: str
    text_hi: str
    text_en: str
    category: str | None = None
    doc_type: str | None = None
    source_url: str | None = None
    published: bool = True
    updated_at: str | None = None
    districts: list[str] | None = None

    def payload(self, language: str) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "id": self.id,
            "title": self.title_hi if language == "hi" else self.title_en,
            "title_hi": self.title_hi,
            "title_en": self.title_en,
            "summary": (self.text_hi if language == "hi" else self.text_en)[:280],
            "category": self.category,
            "doc_type": self.doc_type,
            "source_url": self.source_url,
            "districts": self.districts or [],
            "updated_at": self.updated_at,
        }


def _scheme_entries(scheme_store: SchemeStore) -> list[Entry]:
    entries: list[Entry] = []
    for scheme in scheme_store.all(include_inactive=True):
        published = scheme.get("published", True) is not False
        if scheme.get("status") in {"draft", "retired"}:
            published = False
        entries.append(
            Entry(
                kind="scheme",
                id=scheme["id"],
                title_hi=scheme.get("name_hi", scheme["id"]),
                title_en=scheme.get("name_en", scheme["id"]),
                text_hi=" ".join(
                    filter(
                        None,
                        [
                            scheme.get("short_hi"),
                            scheme.get("description_hi"),
                            scheme.get("benefit_hi"),
                            " ".join(scheme.get("required_documents", [])),
                        ],
                    )
                ),
                text_en=" ".join(
                    filter(
                        None,
                        [
                            scheme.get("short_en"),
                            scheme.get("description_en"),
                            scheme.get("benefit_en"),
                            " ".join(scheme.get("required_documents", [])),
                        ],
                    )
                ),
                category=scheme.get("category"),
                source_url=scheme.get("source_url"),
                published=published and rules.is_effective(scheme),
                updated_at=scheme.get("last_verified"),
                districts=scheme.get("districts") or [],
            )
        )
    return entries


def _document_entries(scheme_store: SchemeStore) -> list[Entry]:
    entries: list[Entry] = []
    for doc_type, document in scheme_store.documents.items():
        entries.append(
            Entry(
                kind="document",
                id=doc_type,
                title_hi=document.get("name_hi", doc_type),
                title_en=document.get("name_en", doc_type),
                text_hi=" ".join(
                    filter(None, [document.get("where_hi"), document.get("fallback_hi")])
                ),
                text_en=" ".join(
                    filter(None, [document.get("where_en"), document.get("fallback_en")])
                ),
                category="documents",
                doc_type=doc_type,
                source_url=document.get("official_url") or None,
                published=True,
            )
        )
    return entries


def _help_entries(content_dir: Path = CONTENT_DIR) -> list[Entry]:
    path = content_dir / "help.json"
    if not path.is_file():
        return []
    payload = json.loads(path.read_text(encoding="utf-8"))
    rows = payload.get("help_articles", payload if isinstance(payload, list) else [])
    return [
        Entry(
            kind="help",
            id=row["id"],
            title_hi=row.get("title_hi", row["id"]),
            title_en=row.get("title_en", row["id"]),
            text_hi=row.get("body_hi", ""),
            text_en=row.get("body_en", ""),
            category=row.get("category"),
            source_url=row.get("source_url") or None,
            published=row.get("published", True) is not False,
        )
        for row in rows
    ]


class SearchIndex:
    def __init__(
        self,
        scheme_store: SchemeStore = store,
        content_dir: Path = CONTENT_DIR,
    ) -> None:
        self.scheme_store = scheme_store
        self.content_dir = content_dir
        self._entries: list[Entry] = []
        self._stamp: tuple[float, ...] = ()
        self._degraded = False
        self._last_refresh: datetime | None = None

    def _source_stamp(self) -> tuple[float, ...]:
        paths = list(self.scheme_store.directory.glob("*.json")) + [
            self.content_dir / "help.json"
        ]
        return tuple(path.stat().st_mtime if path.exists() else 0 for path in paths)

    def refresh(self) -> None:
        self._entries = (
            _scheme_entries(self.scheme_store)
            + _document_entries(self.scheme_store)
            + _help_entries(self.content_dir)
        )
        self._stamp = self._source_stamp()
        self._degraded = False
        self._last_refresh = datetime.utcnow()

    def _ensure_fresh(self) -> None:
        if not self._entries or self._source_stamp() != self._stamp:
            self.refresh()

    def _search_entries(
        self,
        query: str,
        language: str,
        *,
        category: str | None,
        doc_type: str | None,
        kinds: set[str] | None,
        limit: int,
    ) -> list[dict[str, Any]]:
        query_tokens = tokens(query)
        if not query_tokens:
            return []
        phrase = normalize(query)
        scored: list[tuple[float, Entry, list[str]]] = []
        for entry in self._entries:
            if not entry.published:
                continue
            if kinds and entry.kind not in kinds:
                continue
            if category and entry.category != category:
                continue
            if doc_type and entry.doc_type != doc_type:
                continue
            haystack = f"{entry.title_hi} {entry.title_en} {entry.text_hi} {entry.text_en}"
            hay_tokens = tokens(haystack)
            score = 0.0
            matched: list[str] = []
            title_norm = normalize(f"{entry.title_hi} {entry.title_en}")
            if phrase and phrase in title_norm:
                score += 10.0
                matched.extend(query_tokens)
            for token in query_tokens:
                best = 0.0
                for candidate in hay_tokens:
                    closeness = _close(token, candidate)
                    if closeness > best:
                        best = closeness
                if best >= 0.72:
                    score += 5.0 * best
                    matched.append(token)
                elif token in title_norm:
                    score += 3.0
            if not matched:
                continue
            if entry.kind == "scheme":
                score += 1.5
            if entry.kind == "document":
                score += 0.8
            scored.append((score, entry, sorted(set(matched))))
        scored.sort(key=lambda item: (-item[0], KIND_ORDER[item[1].kind], item[1].id))
        return [
            {
                **entry.payload(language),
                "score": round(score, 2),
                "matched_terms": matched,
                "highlight": _snippet(entry, query_tokens, language),
            }
            for score, entry, matched in scored[:limit]
        ]

    def search(
        self,
        query: str,
        language: str = "hi",
        *,
        category: str | None = None,
        doc_type: str | None = None,
        kinds: set[str] | None = None,
        limit: int = 20,
    ) -> dict[str, Any]:
        self._degraded = False
        try:
            self._ensure_fresh()
        except Exception:
            self._degraded = True
        results = self._search_entries(
            query,
            language,
            category=category,
            doc_type=doc_type,
            kinds=kinds,
            limit=limit,
        )
        facets: dict[str, dict[str, int]] = {"kind": {}, "category": {}, "doc_type": {}}
        for entry in self._entries:
            if not entry.published:
                continue
            facets["kind"][entry.kind] = facets["kind"].get(entry.kind, 0) + 1
            if entry.category:
                facets["category"][entry.category] = facets["category"].get(entry.category, 0) + 1
            if entry.doc_type:
                facets["doc_type"][entry.doc_type] = facets["doc_type"].get(entry.doc_type, 0) + 1
        return {
            "query": query,
            "language": language,
            "results": results,
            "count": len(results),
            "facets": facets,
            "engine": "in_process_index",
            "degraded": self._degraded,
            "refresh_policy": "mtime-checked on every query; publish/retire picks up within one request",
            "last_refresh": self._last_refresh.isoformat(timespec="seconds") + "Z"
            if self._last_refresh
            else None,
        }


def _snippet(entry: Entry, query_tokens: Iterable[str], language: str) -> str:
    text = (entry.text_hi if language == "hi" else entry.text_en) or ""
    normalized = normalize(text)
    for token in query_tokens:
        index = normalized.find(token)
        if index >= 0:
            start = max(0, index - 60)
            return text[start : start + 200].strip()
    return text[:200].strip()


search_index = SearchIndex()


def search_content(
    query: str,
    language: str = "hi",
    *,
    category: str | None = None,
    doc_type: str | None = None,
    limit: int = 20,
) -> dict[str, Any]:
    return search_index.search(
        query,
        language,
        category=category,
        doc_type=doc_type,
        limit=max(1, min(limit, 50)),
    )


def staff_case_search(
    db: Session,
    principal,
    query: str,
    *,
    limit: int = 20,
) -> dict[str, Any]:
    """Search only cases in the staff member's caseload.

    Returns identifiers and case status, never transcripts, full phone numbers
    or document content. The query is not logged.
    """

    from backend.services import staff_auth

    staff_auth.require_permission(principal, "staff.read")
    needle = normalize(query)
    rows = []
    workers = db.scalars(select(Worker).order_by(Worker.last_active_at.desc())).all()
    for worker in workers:
        if not staff_auth.assigned(db, principal, worker.id):
            continue
        phone_tail = (worker.phone or "")[-4:]
        haystack = normalize(
            " ".join(
                filter(
                    None,
                    [
                        worker.name,
                        worker.district,
                        worker.id,
                        phone_tail,
                        "registered" if worker.registered_worker else "",
                    ],
                )
            )
        )
        if needle and needle not in haystack and not any(
            _close(token, candidate) >= 0.82
            for token in needle.split()
            for candidate in haystack.split()
        ):
            continue
        application = apps.open_application(worker)
        rows.append(
            {
                "worker_id": worker.id,
                "name": worker.name,
                "name_masked": (worker.name or "")[:1] + "…" if worker.name else None,
                "district": worker.district,
                "phone_last4": phone_tail,
                "registered": bool(worker.registered_worker),
                "application_status": application.status if application else None,
                "scheme_id": application.scheme_id if application else None,
                "last_active_at": worker.last_active_at.isoformat(timespec="seconds") + "Z",
            }
        )
        if len(rows) >= max(1, min(limit, 50)):
            break
    return {
        "query": query,
        "results": rows,
        "count": len(rows),
        "scope": f"role:{principal.role}; caseload only",
        "pii": "name, district and phone last four digits only",
    }
