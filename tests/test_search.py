"""Search relevance, language tolerance, freshness and staff scoping."""

from __future__ import annotations

import json
import shutil
import time
from pathlib import Path

from backend.database import SessionLocal
from backend.models import AgentAssignment, StaffUser
from backend.services import auth
from backend.services.search import SearchIndex
from backend.services.schemes import SchemeStore, store
from tests.conftest import STAFF_HEADERS


def test_hindi_spelling_variant_finds_scheme(client):
    response = client.get("/api/search", params={"q": "छात्रवृति", "language": "hi"})
    assert response.status_code == 200, response.text
    payload = response.json()
    ids = [item["id"] for item in payload["results"]]
    assert "sant_ravidas_shiksha" in ids
    assert payload["engine"] == "in_process_index"
    assert payload["degraded"] is False


def test_transliterated_and_english_queries_find_scheme(client):
    for query in ("chatravriti", "scholarship", "education"):
        response = client.get("/api/search", params={"q": query, "language": "en"})
        assert response.status_code == 200
        ids = [item["id"] for item in response.json()["results"]]
        assert "sant_ravidas_shiksha" in ids, query


def test_document_and_help_search_with_facets(client):
    documents = client.get("/api/search", params={"q": "school certificate", "language": "en"})
    assert documents.status_code == 200
    payload = documents.json()
    kinds = {item["kind"] for item in payload["results"]}
    assert "document" in kinds
    assert payload["facets"]["kind"]["document"] >= 1

    help_response = client.get("/api/search", params={"q": "labour card", "language": "en"})
    assert help_response.status_code == 200
    assert any(item["kind"] == "help" for item in help_response.json()["results"])


def test_draft_and_retired_schemes_are_hidden(tmp_path):
    source = Path(store.directory)
    target = tmp_path / "schemes"
    target.mkdir()
    for path in source.glob("*.json"):
        shutil.copy(path, target / path.name)
    draft = json.loads((target / "sant_ravidas_shiksha.json").read_text(encoding="utf-8"))
    draft["published"] = False
    (target / "sant_ravidas_shiksha.json").write_text(json.dumps(draft, ensure_ascii=False), encoding="utf-8")

    retired = json.loads((target / "kanya_vivah.json").read_text(encoding="utf-8"))
    retired["effective_to"] = "2020-01-01"
    (target / "kanya_vivah.json").write_text(json.dumps(retired, ensure_ascii=False), encoding="utf-8")

    index = SearchIndex(SchemeStore(target), content_dir=tmp_path)
    result = index.search("scholarship", "en")
    assert all(item["id"] != "sant_ravidas_shiksha" for item in result["results"])
    retired_result = index.search("kanya vivah", "en")
    assert all(item["id"] != "kanya_vivah" for item in retired_result["results"])


def test_index_refreshes_without_restart(tmp_path):
    content = tmp_path / "content"
    content.mkdir()
    help_file = content / "help.json"
    help_file.write_text(
        json.dumps(
            {
                "help_articles": [
                    {
                        "id": "first",
                        "title_hi": "पहला लेख",
                        "title_en": "First article",
                        "body_hi": "लेबर कार्ड की जानकारी",
                        "body_en": "Labour card information",
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    index = SearchIndex(store, content_dir=content)
    assert index.search("article", "en")["results"]
    help_file.write_text(
        json.dumps(
            {
                "help_articles": [
                    {
                        "id": "second",
                        "title_hi": "दूसरा लेख",
                        "title_en": "Second article",
                        "body_hi": "नया विषय",
                        "body_en": "New topic",
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    result = index.search("article", "en")
    assert [item["id"] for item in result["results"]] == ["second"]


def test_search_latency_budget(client):
    client.get("/api/search", params={"q": "scholarship"})  # warm
    timings = []
    for _ in range(12):
        started = time.perf_counter()
        response = client.get("/api/search", params={"q": "labour card", "language": "en"})
        timings.append(time.perf_counter() - started)
        assert response.status_code == 200
    timings.sort()
    p95 = timings[int(len(timings) * 0.95) - 1]
    assert p95 < 0.15, f"p95={p95:.3f}s"


def test_staff_search_is_scoped_and_minimised(client):
    response = client.get(
        "/api/staff/search",
        params={"q": "Ram"},
        headers=STAFF_HEADERS,
    )
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["results"]
    item = payload["results"][0]
    assert item["worker_id"] == "ram-singh-demo"
    assert "phone" not in item
    assert len(item["phone_last4"]) == 4
    assert "caseload" in payload["scope"]

    with SessionLocal() as db:
        staff = StaffUser(
            issuer="test",
            subject="search-viewer",
            name="Search viewer",
            role="viewer",
            active=True,
        )
        db.add(staff)
        db.flush()
        db.add(AgentAssignment(staff_user_id=staff.id, worker_id="ram-singh-demo", relationship="caseworker"))
        db.commit()
        tokens = auth.create_session(db, staff_user_id=staff.id)
        db.commit()
        token = tokens[1]["access_token"]
        staff_id = staff.id

    try:
        scoped = client.get(
            "/api/staff/search",
            params={"q": "Sunita"},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert scoped.status_code == 200
        assert scoped.json()["results"] == []
        allowed = client.get(
            "/api/staff/search",
            params={"q": "Ram"},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert allowed.status_code == 200
        assert allowed.json()["results"][0]["worker_id"] == "ram-singh-demo"
    finally:
        with SessionLocal() as db:
            staff = db.get(StaffUser, staff_id)
            if staff:
                db.query(AgentAssignment).filter(AgentAssignment.staff_user_id == staff.id).delete()
                db.delete(staff)
            db.commit()
