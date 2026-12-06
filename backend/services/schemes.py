"""Versioned JSON scheme definitions and the document catalogue."""

from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path
from typing import Any

from backend.config import SCHEMES_DIR
from backend.services import rules


class SchemeStore:
    """Loads the versioned JSON files once and exposes read-only views."""

    def __init__(self, directory: Path = SCHEMES_DIR) -> None:
        self.directory = directory
        self._schemes: dict[str, dict[str, Any]] | None = None
        self._documents: dict[str, dict[str, Any]] | None = None

    def _load(self) -> None:
        schemes: dict[str, dict[str, Any]] = {}
        for path in sorted(self.directory.glob("*.json")):
            if path.name == "documents.json":
                continue
            with path.open("r", encoding="utf-8") as handle:
                scheme = json.load(handle)
            missing = {"id", "name_hi", "name_en", "eligibility", "required_documents", "application_steps"} - set(scheme)
            if missing:
                raise ValueError(f"{path.name} is missing keys: {sorted(missing)}")
            if scheme["id"] in schemes:
                raise ValueError(f"Duplicate scheme id: {scheme['id']}")
            rules.validate_criteria(scheme["eligibility"], scheme_id=scheme["id"])
            rules.validate_effective_dates(scheme)
            scheme["_file"] = path.name
            schemes[scheme["id"]] = scheme

        docs_path = self.directory / "documents.json"
        with docs_path.open("r", encoding="utf-8") as handle:
            documents = json.load(handle)

        for scheme in schemes.values():
            for doc_type in scheme["required_documents"] + scheme.get("supporting_documents", []):
                if doc_type not in documents:
                    raise ValueError(f"Unknown document '{doc_type}' in scheme {scheme['id']}")

        self._schemes = schemes
        self._documents = documents

    @property
    def schemes(self) -> dict[str, dict[str, Any]]:
        if self._schemes is None:
            self._load()
        return self._schemes or {}

    @property
    def documents(self) -> dict[str, dict[str, Any]]:
        if self._documents is None:
            self._load()
        return self._documents or {}

    def all(self, *, include_inactive: bool = False) -> list[dict[str, Any]]:
        return [
            deepcopy(scheme)
            for scheme in self.schemes.values()
            if include_inactive or rules.is_effective(scheme)
        ]

    def get(self, scheme_id: str, *, include_inactive: bool = False) -> dict[str, Any] | None:
        scheme = self.schemes.get(scheme_id)
        if scheme is None:
            return None
        if not include_inactive and not rules.is_effective(scheme):
            return None
        return deepcopy(scheme)

    def require(self, scheme_id: str, *, include_inactive: bool = True) -> dict[str, Any]:
        scheme = self.get(scheme_id, include_inactive=include_inactive)
        if scheme is None:
            raise KeyError(f"Unknown scheme: {scheme_id}")
        return scheme

    def document(self, doc_type: str) -> dict[str, Any]:
        return self.documents.get(doc_type, {})

    def by_category(self, category: str) -> list[dict[str, Any]]:
        return [s for s in self.all() if s.get("category") == category]

    def version_stamp(self) -> dict[str, Any]:
        return {
            "loaded_schemes": len(self.schemes),
            "versions": {
                scheme_id: {
                    "version": scheme.get("version", "1.0"),
                    "last_verified": scheme.get("last_verified"),
                    "source": scheme.get("source_url"),
                }
                for scheme_id, scheme in self.schemes.items()
            },
        }

    def name(self, scheme: dict[str, Any], language: str = "hi") -> str:
        return scheme["name_hi"] if language == "hi" else scheme["name_en"]

    def short(self, scheme: dict[str, Any], language: str = "hi") -> str:
        return scheme.get("short_hi" if language == "hi" else "short_en", "")

    def document_name(self, doc_type: str, language: str = "hi") -> str:
        doc = self.document(doc_type)
        key = "name_hi" if language == "hi" else "name_en"
        return doc.get(key) or doc_type.replace("_", " ").title()


store = SchemeStore()


def get_scheme_store() -> SchemeStore:
    return store
