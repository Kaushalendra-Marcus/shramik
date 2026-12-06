"""LangGraph conversation agent for Shramik Saathi.

AI handles understanding and communication; plain Python owns eligibility,
percentages, document gaps and application stages.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, TypedDict

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.agent import copy
from backend.agent import llm as optional_llm
from backend.agent.understanding import Understanding, analyze
from backend.models import Message, Worker, utcnow
from backend.services import applications as apps
from backend.services import documents as docs
from backend.services import eligibility as elig
from backend.services import integrations
from backend.services import memory
from backend.services.names import display_worker_name
from backend.services.schemes import store
from backend.services.serializers import message_out, worker_full

logger = logging.getLogger(__name__)

try:  # LangGraph is a first-class dependency, but the fallback keeps setup easy.
    from langgraph.graph import END, START, StateGraph

    LANGGRAPH_AVAILABLE = True
except Exception:  # pragma: no cover - optional import
    StateGraph = None  # type: ignore
    START = END = None  # type: ignore
    LANGGRAPH_AVAILABLE = False


class AgentState(TypedDict, total=False):
    db: Any
    worker: Worker
    worker_id: str
    phone: str
    message: str
    channel: str
    language: str
    understanding: Understanding
    pending_before: str | None
    pending_after: str | None
    next_action: str
    reply_text: str
    reply_blocks: list[dict[str, Any]]
    suggestions: list[str]
    selected_scheme: str | None
    was_returning: bool
    new_worker: bool
    assistant_message_id: int | None
    extracted_fields: list[str]


CORE_ORDER = ["name", "district", "age", "days_worked", "labour_card", "children"]


def _compute_pending(worker: Worker) -> str | None:
    if not worker.name:
        return "name"
    if not worker.district:
        return "district"
    if worker.age is None:
        return "age"
    if worker.days_worked_12m is None:
        return "days_worked"
    if worker.registered_worker is None:
        return "labour_card"
    if worker.children is None:
        return "children"
    return None


def _reply(state: AgentState, text: str, blocks: list[dict[str, Any]] | None = None, suggestions: list[str] | None = None) -> dict[str, Any]:
    return {
        "reply_text": text,
        "reply_blocks": blocks or [],
        "suggestions": suggestions or [],
    }


def _scheme_id_for(state: AgentState, *, prefer_application: bool = False) -> str | None:
    worker: Worker = state["worker"]
    understanding: Understanding = state["understanding"]
    if understanding.detected_scheme:
        return understanding.detected_scheme
    if prefer_application:
        application = apps.open_application(worker)
        if application:
            return application.scheme_id
    selected = worker.state.get("selected_scheme") if worker.state else None
    if selected and selected in store.schemes:
        return selected
    results = elig.evaluate_all(worker, state["language"])
    if results:
        return results[0]["id"]
    return None


def _select_scheme(state: AgentState, *, prefer_application: bool = False) -> dict[str, Any] | None:
    scheme_id = _scheme_id_for(state, prefer_application=prefer_application)
    if not scheme_id:
        return None
    scheme = store.get(scheme_id)
    if scheme:
        state["selected_scheme"] = scheme_id
        worker = state["worker"]
        state_payload = dict(worker.state or {})
        state_payload["selected_scheme"] = scheme_id
        worker.state = state_payload
    return scheme


def _scheme_suggestions(worker: Worker, scheme: dict[str, Any], language: str, *, include_apply: bool = True) -> list[str]:
    if language == "hi":
        suggestions = [
            f"{scheme['name_hi']} के बारे में और बताइए",
            "दस्तावेज़ कहाँ से मिलेंगे?",
            "दस्तावेज़ सूची दिखाइए",
        ]
        if include_apply:
            suggestions.append("आवेदन शुरू करें")
        if worker.registered_worker is False:
            suggestions.append("लेबर कार्ड कैसे बनवाएँ?")
        return suggestions
    suggestions = [
        f"Tell me more about {scheme['name_en']}",
        "Where do I get the documents?",
        "Show the document checklist",
    ]
    if include_apply:
        suggestions.append("Start the application")
    if worker.registered_worker is False:
        suggestions.append("How do I get a labour card?")
    return suggestions


def _append_question(text: str, suggestions: list[str], pending: str | None, language: str) -> tuple[str, list[str]]:
    if not pending:
        return text, suggestions
    question, question_suggestions = copy.question_for(pending, language)
    return f"{text}\n\n{question}", question_suggestions


def _profile_text(worker: Worker, language: str) -> str:
    items = memory.profile_items(worker, language)
    summary = memory.build_memory_summary(worker, language)
    if language == "hi":
        lines = [f"• {item['label_hi']}: {item['value'] or '—'}" for item in items]
        text = "आपकी प्रोफ़ाइल:\n" + "\n".join(lines)
        text += f"\n\nप्रोफ़ाइल पूरी: {memory.profile_completion(worker)}%"
        if summary:
            text += f"\n\nमेरी याद: {summary}"
        return text
    lines = [f"• {item['label_en']}: {item['value'] or '—'}" for item in items]
    text = "Your profile:\n" + "\n".join(lines)
    text += f"\n\nProfile complete: {memory.profile_completion(worker)}%"
    if summary:
        text += f"\n\nWhat I remember: {summary}"
    return text


# ---------------------------------------------------------------------------
# Graph nodes
# ---------------------------------------------------------------------------


def load_context(state: AgentState) -> dict[str, Any]:
    db: Session = state["db"]
    worker: Worker | None = None
    if state.get("worker_id"):
        worker = db.get(Worker, state["worker_id"])
    if worker is None and state.get("phone"):
        worker = db.scalar(select(Worker).where(Worker.phone == state["phone"]))
    new_worker = False
    if worker is None:
        phone = state.get("phone") or f"web-{utcnow().strftime('%H%M%S%f')}"
        worker = Worker(
            phone=phone,
            language=state.get("language") or "hi",
            is_construction_worker=True,
            source=state.get("channel", "web"),
            state={"onboarding_done": False, "pending": "name", "last_intent": "new"},
        )
        db.add(worker)
        db.flush()
        new_worker = True

    language = state.get("language") or worker.language or "hi"
    if language not in {"hi", "en"}:
        language = "hi"
    worker.language = language
    was_returning = memory.is_returning(worker)
    return {
        "worker": worker,
        "new_worker": new_worker,
        "was_returning": was_returning,
        "language": language,
        "worker_id": worker.id,
    }


def understand(state: AgentState) -> dict[str, Any]:
    worker: Worker = state["worker"]
    understanding = analyze(worker, state["message"], state["language"])

    if optional_llm.LLM_ENABLED:
        enriched = optional_llm.enrich(worker, state["message"])
        if enriched:
            understanding.llm_used = True
            for key in ["name", "district", "age", "days_worked_12m", "registered_worker", "registration_active"]:
                if key not in understanding.extracted and enriched.get(key) is not None:
                    understanding.extracted[key] = enriched[key]
            if "membership_months" in enriched and "membership_days" not in understanding.extracted:
                try:
                    understanding.extracted["membership_days"] = int(enriched["membership_months"]) * 30
                except (TypeError, ValueError):
                    pass
            if understanding.extracted.get("district"):
                understanding.extracted["up_resident"] = True
            if "children" in enriched and "children" not in understanding.extracted:
                children = enriched.get("children")
                if isinstance(children, list):
                    understanding.extracted["children"] = children
            facts = enriched.get("facts")
            if isinstance(facts, dict):
                for key, value in facts.items():
                    understanding.facts.setdefault(key, value)

    return {
        "understanding": understanding,
        "pending_before": understanding.pending_before,
        "language": understanding.language,
    }


def update_profile(state: AgentState) -> dict[str, Any]:
    worker: Worker = state["worker"]
    understanding: Understanding = state["understanding"]
    language = understanding.language
    extracted = dict(understanding.extracted)

    if understanding.intent == "language":
        if "english" in understanding.norm or "angrezi" in understanding.norm or "अंग्रे" in understanding.text:
            language = "en"
        else:
            language = "hi"
        worker.language = language

    applied: list[str] = []
    if extracted.get("name"):
        worker.name = extracted["name"]
        applied.append("name")
    if extracted.get("district"):
        worker.district = extracted["district"]
        applied.append("district")
        if extracted.get("up_resident") is not None:
            worker.up_resident = bool(extracted["up_resident"])
        else:
            worker.up_resident = True
    if extracted.get("age") is not None:
        worker.age = int(extracted["age"])
        applied.append("age")
    if extracted.get("days_worked_12m") is not None:
        worker.days_worked_12m = min(365, max(0, int(extracted["days_worked_12m"])))
        applied.append("days_worked")
    if "registered_worker" in extracted:
        worker.registered_worker = bool(extracted["registered_worker"])
        applied.append("labour_card")
    if "registration_active" in extracted:
        worker.registration_active = bool(extracted["registration_active"])
    if "membership_days" in extracted and extracted["membership_days"] is not None:
        worker.membership_days = max(0, int(extracted["membership_days"]))
    if extracted.get("children") is not None:
        children = extracted["children"]
        if isinstance(children, list):
            worker.children = children
            applied.append("children")
    if extracted.get("gender"):
        worker.gender = extracted["gender"]
    if extracted.get("up_resident") is not None:
        worker.up_resident = bool(extracted["up_resident"])
    if worker.is_construction_worker is None:
        worker.is_construction_worker = True

    facts = dict(worker.facts or {})
    for key, value in (understanding.facts or {}).items():
        facts[key] = value
    worker.facts = facts

    if worker.district and worker.up_resident is None:
        worker.up_resident = True

    pending_after = _compute_pending(worker)
    onboarding_done = pending_after is None

    if understanding.intent == "language":
        next_action = "language"
    elif understanding.intent == "help":
        next_action = "help"
    elif understanding.intent == "registration":
        next_action = "registration"
    elif understanding.intent in {
        "doc_guidance",
        "documents",
        "status",
        "profile",
        "scheme_detail",
        "ask_schemes",
    }:
        # Informational requests stay available while the profile is still
        # being collected; the pending onboarding question is preserved.
        next_action = {
            "doc_guidance": "doc_guidance",
            "documents": "documents",
            "status": "status",
            "profile": "profile",
            "scheme_detail": "scheme_detail",
            "ask_schemes": "schemes",
        }[understanding.intent]
    elif not onboarding_done:
        next_action = "onboarding"
    elif understanding.intent == "document_received":
        next_action = "document_received"
    elif understanding.intent == "document_not_received":
        next_action = "document_not_received"
    elif understanding.intent == "step_done":
        next_action = "step_done"
    elif understanding.intent == "apply":
        next_action = "apply"
    elif understanding.intent == "greeting":
        next_action = "greeting"
    elif understanding.intent == "thanks":
        next_action = "thanks"
    elif understanding.intent == "ack":
        next_action = "ack"
    elif understanding.yes_no in {"yes", "no"} and not extracted:
        application = apps.open_application(worker)
        if application is not None:
            scheme = store.get(application.scheme_id)
            if scheme and docs.missing_documents(worker, scheme):
                next_action = (
                    "document_received"
                    if understanding.yes_no == "yes"
                    else "document_not_received"
                )
            else:
                next_action = "status"
        else:
            next_action = "fallback"
    elif understanding.intent == "provide_info":
        next_action = "schemes" if understanding.extracted else "profile"
    else:
        next_action = "fallback"

    logger.debug("intent=%s pending=%s->%s next=%s", understanding.intent, state.get("pending_before"), pending_after, next_action)
    return {
        "worker": worker,
        "language": language,
        "pending_after": pending_after,
        "next_action": next_action,
        "extracted_fields": applied,
    }


def onboarding(state: AgentState) -> dict[str, Any]:
    worker: Worker = state["worker"]
    understanding: Understanding = state["understanding"]
    language = state["language"]
    pending = state.get("pending_after")
    extracted = understanding.extracted
    pending_before = understanding.pending_before

    if not pending:
        return schemes(state)

    question, suggestions = copy.question_for(pending, language)

    if pending_before and extracted:
        field = pending_before if pending_before in extracted else next(iter(extracted))
        ack = copy.acknowledgement(field, worker, language)
        # Avoid "Namaste" twice when the very first message is a name.
        text = f"{ack}\n\n{question}"
        return _reply(state, text, [], suggestions)

    if not worker.name or understanding.intent in {"greeting", "unknown", "ack"}:
        if extracted:
            text = f"{copy.acknowledgement(next(iter(extracted)), worker, language)}\n\n{question}"
        elif understanding.intent == "greeting" or not extracted:
            text = copy.intro(language)
            if worker.name:
                display = display_worker_name(worker, language)
                text = copy.t(f"नमस्ते {display} जी! 🙏\n\n{question}", f"Namaste {display} ji! 🙏\n\n{question}", language)
        else:
            text = question
        return _reply(state, text, [], suggestions)

    ack = copy.acknowledgement(pending_before or "", worker, language)
    if ack and pending_before:
        text = f"{ack}\n\n{question}"
    else:
        text = question
    return _reply(state, text, [], suggestions)


def schemes(state: AgentState) -> dict[str, Any]:
    worker: Worker = state["worker"]
    language = state["language"]
    results = elig.recommend(worker, language, limit=3)
    if not results:
        results = elig.evaluate_all(worker, language)[:3]

    blocks: list[dict[str, Any]] = []
    if results:
        blocks.append(copy.scheme_cards_block(results, language))
        blocks.append(copy.eligibility_block(results[0], language))

    text = copy.recommendation_text(worker, results, language)
    if worker.registered_worker is False:
        blocks.append(copy.registration_block(language))

    if language == "hi":
        suggestions = [
            f"{results[0]['name_hi']} के बारे में और बताइए" if results else "मेरी प्रोफ़ाइल दिखाइए",
            "दस्तावेज़ सूची दिखाइए",
            "आवेदन शुरू करें",
            "मेरी प्रोफ़ाइल",
        ]
    else:
        suggestions = [
            f"Tell me more about {results[0]['name_en']}" if results else "Show my profile",
            "Show the document checklist",
            "Start the application",
            "My profile",
        ]

    state["worker"].state = {**(worker.state or {}), "schemes_shown": True}
    return _reply(state, text, blocks, suggestions)


def scheme_detail(state: AgentState) -> dict[str, Any]:
    worker: Worker = state["worker"]
    language = state["language"]
    scheme = _select_scheme(state)
    if not scheme:
        return fallback(state)
    result = elig.evaluate_scheme(worker, scheme, language)
    blocks = [copy.eligibility_block(result, language)]
    blocks.append(copy.checklist_block(worker, scheme, language))
    application = apps.get_application(worker, scheme["id"])
    if application:
        blocks.append(copy.tracker_block(worker, application, language))

    text = copy.detail_text(result, language)
    if language == "hi":
        suggestions = _scheme_suggestions(worker, scheme, language)
        suggestions.insert(0, "दस्तावेज़ कहाँ से मिलेंगे?")
    else:
        suggestions = _scheme_suggestions(worker, scheme, language)
        suggestions.insert(0, "Where do I get the documents?")
    return _reply(state, text, blocks, suggestions[:4])


def documents(state: AgentState) -> dict[str, Any]:
    worker: Worker = state["worker"]
    language = state["language"]
    scheme = _select_scheme(state, prefer_application=True)
    if not scheme:
        return fallback(state)
    text = copy.documents_text(worker, scheme, language)
    blocks = [copy.checklist_block(worker, scheme, language)]
    application = apps.get_application(worker, scheme["id"])
    if application:
        blocks.append(copy.tracker_block(worker, application, language))
    suggestions = _scheme_suggestions(worker, scheme, language, include_apply=not bool(docs.missing_documents(worker, scheme)))
    return _reply(state, text, blocks, suggestions[:4])


def doc_guidance(state: AgentState) -> dict[str, Any]:
    worker: Worker = state["worker"]
    understanding: Understanding = state["understanding"]
    language = state["language"]
    doc_type = understanding.doc_type
    if not doc_type:
        return documents(state)
    scheme = _select_scheme(state, prefer_application=True)
    text = copy.guidance_text(doc_type, language)
    blocks: list[dict[str, Any]] = []
    if scheme:
        blocks.append(copy.checklist_block(worker, scheme, language))
    suggestions = (
        ["दस्तावेज़ सूची दिखाइए", "आवेदन शुरू करें", "मेरी योजनाएँ"]
        if language == "hi"
        else ["Show document checklist", "Start application", "My schemes"]
    )
    return _reply(state, text, blocks, suggestions)


def _mark_next_missing_document(worker: Worker, db: Session, doc_type: str | None) -> tuple[str | None, dict[str, Any] | None, Any]:
    application = apps.open_application(worker)
    scheme = store.require(application.scheme_id) if application else _select_scheme(
        {"worker": worker, "language": worker.language, "understanding": Understanding("", "", worker.language, "", None)}
    )
    if not scheme:
        return None, None, None
    missing = docs.missing_documents(worker, scheme)
    chosen = doc_type if doc_type in scheme.get("required_documents", []) else (missing[0] if missing else None)
    if chosen is None:
        return None, scheme, application
    docs.upsert_document(
        db,
        worker,
        chosen,
        "reported",
        note="Worker self-reported in chat; staff verification pending.",
    )
    if application:
        apps.sync_application(db, worker, application)
    apps.sync_all_applications(db, worker)
    memory.refresh_memory(db, worker)
    return chosen, scheme, application


def document_received(state: AgentState) -> dict[str, Any]:
    worker: Worker = state["worker"]
    db: Session = state["db"]
    language = state["language"]
    understanding: Understanding = state["understanding"]
    chosen, scheme, application = _mark_next_missing_document(worker, db, understanding.doc_type)
    if not chosen or not scheme:
        text = (
            "इस समय कोई बाकी ज़रूरी दस्तावेज़ नहीं मिला। अगर आप नई जानकारी देना चाहते हैं, बताइए।"
            if language == "hi"
            else "I could not find a pending required document. Tell me if you want to share new information."
        )
        return _reply(state, text, [], ["मेरी योजनाएँ", "मेरी प्रोफ़ाइल"] if language == "hi" else ["My schemes", "My profile"])

    text = copy.document_received_text(worker, chosen, scheme, application, language)
    blocks: list[dict[str, Any]] = [copy.checklist_block(worker, scheme, language)]
    if application:
        blocks.append(copy.tracker_block(worker, application, language))
    if language == "hi":
        suggestions = ["अगला कदम क्या है?", "दस्तावेज़ सूची दिखाइए", "आवेदन कैसे करें?"]
    else:
        suggestions = ["What is the next step?", "Show document checklist", "How do I apply?"]
    return _reply(state, text, blocks, suggestions)


def document_not_received(state: AgentState) -> dict[str, Any]:
    worker: Worker = state["worker"]
    language = state["language"]
    understanding: Understanding = state["understanding"]
    application = apps.open_application(worker)
    scheme = store.require(application.scheme_id) if application else _select_scheme(state)
    if not scheme:
        return fallback(state)
    missing = docs.missing_documents(worker, scheme)
    doc_type = understanding.doc_type if understanding.doc_type in missing else (missing[0] if missing else None)
    if not doc_type:
        return documents(state)
    text = copy.document_not_received_text(doc_type, language)
    blocks = [copy.checklist_block(worker, scheme, language)]
    if application:
        blocks.append(copy.tracker_block(worker, application, language))
    suggestions = (
        [f"{store.document_name(doc_type, 'hi')} कहाँ से मिलेगा?", "दूसरी योजना दिखाइए", "मेरी प्रोफ़ाइल"]
        if language == "hi"
        else [f"Where do I get {store.document_name(doc_type, 'en')}?", "Show another scheme", "My profile"]
    )
    return _reply(state, text, blocks, suggestions)


def apply(state: AgentState) -> dict[str, Any]:
    worker: Worker = state["worker"]
    db: Session = state["db"]
    language = state["language"]
    scheme = _select_scheme(state)
    if not scheme:
        return fallback(state)
    result = elig.evaluate_scheme(worker, scheme, language)
    application = apps.get_application(worker, scheme["id"])
    if application is None and result["status"] == "not_eligible":
        text = (
            "इस योजना की कुछ ज़रूरी शर्तें अभी पूरी नहीं हैं, इसलिए मैंने आवेदन शुरू नहीं किया।\n"
            "आप दूसरी योजनाएँ देख सकते हैं या पहले बाकी शर्तें पूरी कर सकते हैं।"
            if language == "hi"
            else "Some required conditions are not met yet, so I did not start the application.\nYou can explore other schemes or complete the pending conditions first."
        )
        return _reply(state, text, [copy.eligibility_block(result, language)], _scheme_suggestions(worker, scheme, language, include_apply=False))

    application = apps.start_application(db, worker, scheme["id"])
    apps.sync_application(db, worker, application)
    memory.refresh_memory(db, worker)
    text = copy.apply_text(worker, application, scheme, language)
    blocks: list[dict[str, Any]] = [copy.tracker_block(worker, application, language)]
    if docs.missing_documents(worker, scheme):
        blocks.append(copy.checklist_block(worker, scheme, language))
    suggestions = (
        ["कदम पूरा हो गया", "दस्तावेज़ सूची दिखाइए", "आधिकारिक लिंक"]
        if language == "hi"
        else ["Mark step complete", "Show document checklist", "Official link"]
    )
    return _reply(state, text, blocks, suggestions)


def step_done(state: AgentState) -> dict[str, Any]:
    worker: Worker = state["worker"]
    db: Session = state["db"]
    language = state["language"]
    application = apps.open_application(worker)
    if not application:
        scheme = _select_scheme(state)
        if scheme:
            return apply(state)
        return fallback(state)
    scheme = store.require(application.scheme_id)
    missing = docs.missing_documents(worker, scheme)
    if missing and application.current_step == 0:
        text = (
            "पहले ये ज़रूरी दस्तावेज़ पूरे करें: "
            + ", ".join(store.document_name(doc, language) for doc in missing)
            if language == "hi"
            else "Please complete these required documents first: "
            + ", ".join(store.document_name(doc, language) for doc in missing)
        )
        return _reply(state, text, [copy.checklist_block(worker, scheme, language)], ["दस्तावेज़ कहाँ से मिलेंगे?"] if language == "hi" else ["Where do I get the documents?"])

    ok, error = apps.mark_current_step_done(db, worker, application)
    if not ok:
        return _reply(state, error, [copy.tracker_block(worker, application, language)])
    apps.sync_application(db, worker, application)
    memory.refresh_memory(db, worker)
    text = copy.step_done_text(worker, application, scheme, language)
    blocks = [copy.tracker_block(worker, application, language)]
    if docs.missing_documents(worker, scheme):
        blocks.append(copy.checklist_block(worker, scheme, language))
    suggestions = (
        ["कदम पूरा हो गया", "दस्तावेज़ सूची दिखाइए", "आवेदन की स्थिति"]
        if language == "hi"
        else ["Mark step complete", "Show document checklist", "Application status"]
    )
    return _reply(state, text, blocks, suggestions)


def registration(state: AgentState) -> dict[str, Any]:
    worker: Worker = state["worker"]
    language = state["language"]
    block = copy.registration_block(language)
    if language == "hi":
        text = (
            "लेबर कार्ड बनवाना पहला कदम है। इसके लिए 90 दिन के निर्माण कार्य का प्रमाण/स्व-घोषणा, "
            "आयु प्रमाण, यूपी निवास प्रमाण, आधार, बैंक पासबुक और फोटो चाहिए।\n\n"
            "आवेदन upbocw.in या नज़दीकी श्रम कार्यालय/CSC से करें। पंजीकरण के बाद अंशदान जमा करके कार्ड सक्रिय रखें।"
        )
        suggestions = ["लेबर कार्ड की शर्तें बताइए", "ज़रूरी दस्तावेज़ दिखाइए", "मेरी योजनाएँ"]
    else:
        text = (
            "A labour card is the first step. You need 90 days of construction work proof/self-declaration, "
            "age proof, UP residence proof, Aadhaar, bank passbook and a photograph.\n\n"
            "Apply at upbocw.in or the nearest labour office/CSC. Keep the card active by paying the contribution."
        )
        suggestions = ["Explain labour card conditions", "Show required documents", "My schemes"]
    text, suggestions = _append_question(text, suggestions, state.get("pending_after"), language)
    return _reply(state, text, [block], suggestions)


def help_node(state: AgentState) -> dict[str, Any]:
    language = state["language"]
    text = copy.help_text(language)
    text, suggestions = _append_question(text, suggestions_for_help(language), state.get("pending_after"), language)
    return _reply(state, text, [], suggestions)


def suggestions_for_help(language: str) -> list[str]:
    if language == "hi":
        return ["मेरे लिए योजनाएँ दिखाइए", "दस्तावेज़ सूची", "मेरी प्रोफ़ाइल"]
    return ["Show my schemes", "Document checklist", "My profile"]


def language_node(state: AgentState) -> dict[str, Any]:
    worker: Worker = state["worker"]
    language = state["language"]
    pending = state.get("pending_after")
    if language == "hi":
        text = "अब मैं हिंदी में बात करूँगा। 🙏"
        if pending:
            question, suggestions = copy.question_for(pending, language)
            return _reply(state, f"{text}\n\n{question}", [], suggestions)
        results = elig.recommend(worker, language, limit=1)
        if results:
            text += f"\n\nआपकी सबसे मज़बूत योजना: {results[0]['name_hi']} — {results[0]['percent']}% शर्तें पूरी।"
        return _reply(state, text, [], ["मेरी योजनाएँ", "दस्तावेज़ सूची", "मेरी प्रोफ़ाइल"])
    text = "I will continue in English. 🙏"
    if pending:
        question, suggestions = copy.question_for(pending, language)
        return _reply(state, f"{text}\n\n{question}", [], suggestions)
    results = elig.recommend(worker, language, limit=1)
    if results:
        text += f"\n\nYour strongest match: {results[0]['name_en']} — {results[0]['percent']}% conditions met."
    return _reply(state, text, [], ["My schemes", "Document checklist", "My profile"])


def greeting(state: AgentState) -> dict[str, Any]:
    worker: Worker = state["worker"]
    language = state["language"]
    if state.get("pending_after"):
        return onboarding(state)
    if state.get("was_returning") and memory.returning_context(worker, language):
        text, blocks, suggestions = copy.returning_greeting(worker, language)
        return _reply(state, text, blocks, suggestions)
    results = elig.recommend(worker, language, limit=1)
    name = display_worker_name(worker, language)
    if language == "hi":
        text = f"नमस्ते {name} जी! 🙏\nआपकी प्रोफ़ाइल तैयार है।"
        if results:
            text += f"\nसबसे मज़बूत योजना: *{results[0]['name_hi']}* — {results[0]['percent']}% शर्तें पूरी।"
        text += "\nआप क्या जानना चाहेंगे?"
        suggestions = ["मेरी योजनाएँ", "दस्तावेज़ सूची", "आवेदन की स्थिति"]
    else:
        text = f"Namaste {name} ji! 🙏\nYour profile is ready."
        if results:
            text += f"\nStrongest match: *{results[0]['name_en']}* — {results[0]['percent']}% conditions met."
        text += "\nWhat would you like to know?"
        suggestions = ["My schemes", "Document checklist", "Application status"]
    return _reply(state, text, [], suggestions)


def status_node(state: AgentState) -> dict[str, Any]:
    worker: Worker = state["worker"]
    language = state["language"]
    application = apps.open_application(worker)
    if application is None:
        return schemes(state)

    scheme = store.require(application.scheme_id)
    scheme_name = scheme["name_hi"] if language == "hi" else scheme["name_en"]
    current = application.steps[application.current_step] if application.current_step < len(application.steps) else None
    blocks = [copy.tracker_block(worker, application, language)]
    missing = docs.missing_documents(worker, scheme)
    if missing:
        blocks.append(copy.checklist_block(worker, scheme, language))
    status = apps.APP_STATUS_LABELS[language].get(application.status, application.status)
    if language == "hi":
        text = f"*{scheme_name}* — {status}।"
        if current:
            text += f"\nअगला कदम: *{current['title_hi']}*।"
        if missing:
            text += "\nबाकी दस्तावेज़: " + ", ".join(store.document_name(doc, "hi") for doc in missing) + "।"
        text += f"\n\nआधिकारिक लिंक: {scheme.get('official_url', 'https://www.uplmis.in/')}"
        text += "\nमैं आपकी ओर से सरकारी पोर्टल पर आवेदन जमा नहीं करता; मैं कदम-दर-कदम मार्गदर्शन करता हूँ।"
        suggestions = ["अगला कदम क्या है?", "दस्तावेज़ सूची दिखाइए", "कदम पूरा हो गया"]
    else:
        text = f"*{scheme_name}* — {status}."
        if current:
            text += f"\nNext step: *{current['title_en']}*."
        if missing:
            text += "\nPending documents: " + ", ".join(store.document_name(doc, "en") for doc in missing) + "."
        text += f"\n\nOfficial link: {scheme.get('official_url', 'https://www.uplmis.in/')}"
        text += "\nI cannot submit the government form for you; I guide you step by step."
        suggestions = ["What is the next step?", "Show document checklist", "Mark step complete"]
    return _reply(state, text, blocks, suggestions)


def profile_node(state: AgentState) -> dict[str, Any]:
    worker: Worker = state["worker"]
    language = state["language"]
    text = _profile_text(worker, language)
    suggestions = (
        ["मेरी योजनाएँ", "दस्तावेज़ सूची", "आवेदन की स्थिति"]
        if language == "hi"
        else ["My schemes", "Document checklist", "Application status"]
    )
    return _reply(state, text, [], suggestions)


def thanks_node(state: AgentState) -> dict[str, Any]:
    language = state["language"]
    text = (
        "आपकी मदद करके खुशी हुई। 🙏 जब भी ज़रूरत हो, मैं यहाँ हूँ।"
        if language == "hi"
        else "Happy to help. 🙏 I am here whenever you need me."
    )
    return _reply(state, text, [], suggestions_for_help(language))


def ack_node(state: AgentState) -> dict[str, Any]:
    worker: Worker = state["worker"]
    language = state["language"]
    application = apps.open_application(worker)
    if application:
        scheme = store.require(application.scheme_id)
        current = application.steps[application.current_step] if application.current_step < len(application.steps) else None
        if current:
            text = (
                f"ठीक है। अगला कदम: *{current['title_hi']}*।\nपूरा होने पर “कदम पूरा हो गया” लिखें।"
                if language == "hi"
                else f"Okay. Next step: *{current['title_en']}*.\nTell me “step complete” when done."
            )
            return _reply(state, text, [copy.tracker_block(worker, application, language)], ["कदम पूरा हो गया"] if language == "hi" else ["Mark step complete"])
    return schemes(state)


def fallback(state: AgentState) -> dict[str, Any]:
    worker: Worker = state["worker"]
    language = state["language"]
    if state.get("pending_after"):
        return onboarding(state)
    if language == "hi":
        text = (
            "माफ़ कीजिए, मैं यह सवाल ठीक से समझ नहीं पाया।\n"
            "आप पूछ सकते हैं: “मेरे लिए कौन-सी योजनाएँ हैं?”, “दस्तावेज़ कहाँ से मिलेंगे?”, “आवेदन कैसे करें?”"
        )
    else:
        text = (
            "Sorry, I did not understand that clearly.\n"
            "You can ask: “Which schemes are for me?”, “Where do I get the documents?”, “How do I apply?”"
        )
    results = elig.recommend(worker, language, limit=1)
    blocks = [copy.scheme_cards_block(results, language)] if results else []
    return _reply(state, text, blocks, suggestions_for_help(language))


def persist(state: AgentState) -> dict[str, Any]:
    db: Session = state["db"]
    worker: Worker = state["worker"]
    language = state["language"]
    text = state.get("reply_text") or ""
    blocks = state.get("reply_blocks") or []

    user_message = Message(
        worker_id=worker.id,
        role="user",
        content=state["message"],
        channel=state.get("channel", "web"),
        created_at=utcnow(),
    )
    assistant_message = Message(
        worker_id=worker.id,
        role="assistant",
        content=text,
        blocks=blocks,
        channel=state.get("channel", "web"),
        created_at=utcnow(),
    )
    db.add(user_message)
    db.add(assistant_message)

    worker_state = dict(worker.state or {})
    worker_state["pending"] = state.get("pending_after")
    worker_state["onboarding_done"] = state.get("pending_after") is None
    worker_state["last_intent"] = state["understanding"].intent
    if state.get("selected_scheme"):
        worker_state["selected_scheme"] = state["selected_scheme"]
    worker.state = worker_state
    worker.language = language
    worker.last_active_at = utcnow()
    worker.updated_at = utcnow()
    if worker.name and not worker.memory_summary:
        worker.memory_summary = memory.build_memory_summary(worker)
    memory.refresh_memory(db, worker)
    db.flush()
    db.commit()
    db.refresh(assistant_message)
    return {"assistant_message_id": assistant_message.id}


# ---------------------------------------------------------------------------
# Graph assembly and public runner
# ---------------------------------------------------------------------------


def _build_graph():
    if not LANGGRAPH_AVAILABLE:
        return None
    graph = StateGraph(AgentState)
    graph.add_node("load_context", load_context)
    graph.add_node("understand", understand)
    graph.add_node("update_profile", update_profile)
    actions = {
        "onboarding": onboarding,
        "schemes": schemes,
        "scheme_detail": scheme_detail,
        "documents": documents,
        "doc_guidance": doc_guidance,
        "document_received": document_received,
        "document_not_received": document_not_received,
        "apply": apply,
        "step_done": step_done,
        "registration": registration,
        "help": help_node,
        "language": language_node,
        "greeting": greeting,
        "status": status_node,
        "profile": profile_node,
        "thanks": thanks_node,
        "ack": ack_node,
        "fallback": fallback,
    }
    for name, node in actions.items():
        graph.add_node(name, node)
    graph.add_node("persist", persist)

    graph.add_edge(START, "load_context")
    graph.add_edge("load_context", "understand")
    graph.add_edge("understand", "update_profile")
    graph.add_conditional_edges(
        "update_profile",
        lambda state: state.get("next_action", "fallback"),
        {name: name for name in actions},
    )
    for name in actions:
        graph.add_edge(name, "persist")
    graph.add_edge("persist", END)
    return graph.compile()


AGENT_GRAPH = _build_graph()


@dataclass
class AgentResult:
    worker: Worker
    message: Message
    text: str
    blocks: list[dict[str, Any]]
    suggestions: list[str]
    langgraph: bool


def run_agent(
    db: Session,
    message: str,
    *,
    worker_id: str | None = None,
    phone: str | None = None,
    channel: str = "web",
    language: str | None = None,
) -> AgentResult:
    state: AgentState = {
        "db": db,
        "message": message.strip(),
        "channel": channel,
        "language": language,
    }
    if worker_id:
        state["worker_id"] = worker_id
    if phone:
        state["phone"] = phone

    if AGENT_GRAPH is not None:
        try:
            result = AGENT_GRAPH.invoke(state, {"recursion_limit": 30})
        except Exception:
            db.rollback()
            raise
        worker = result["worker"]
        message_obj = db.get(Message, result["assistant_message_id"])
        return AgentResult(
            worker=worker,
            message=message_obj,
            text=result.get("reply_text", ""),
            blocks=result.get("reply_blocks", []),
            suggestions=result.get("suggestions", []),
            langgraph=True,
        )

    # Sequential fallback keeps the demo usable if LangGraph is not installed.
    sequence = [load_context, understand, update_profile]
    action_map = {
        "onboarding": onboarding, "schemes": schemes, "scheme_detail": scheme_detail,
        "documents": documents, "doc_guidance": doc_guidance, "document_received": document_received,
        "document_not_received": document_not_received, "apply": apply, "step_done": step_done,
        "registration": registration, "help": help_node, "language": language_node,
        "greeting": greeting, "status": status_node, "profile": profile_node, "thanks": thanks_node,
        "ack": ack_node, "fallback": fallback,
    }
    for node in sequence:
        order = node.__name__
        state.update(node(state))
        if order == "update_profile":
            pass
    state.update(action_map.get(state.get("next_action", "fallback"), fallback)(state))
    state.update(persist(state))
    worker = state["worker"]
    message_obj = db.get(Message, state["assistant_message_id"])
    return AgentResult(
        worker=worker,
        message=message_obj,
        text=state.get("reply_text", ""),
        blocks=state.get("reply_blocks", []),
        suggestions=state.get("suggestions", []),
        langgraph=False,
    )


# ---------------------------------------------------------------------------
# Bootstrap for the web app
# ---------------------------------------------------------------------------


def ensure_demo_worker(db: Session) -> Worker:
    from backend.services.seed import seed

    seed(db)
    worker = db.get(Worker, "ram-singh-demo")
    if worker is None:
        worker = db.scalar(select(Worker).order_by(Worker.created_at))
    if worker is None:
        worker = Worker(
            phone=f"web-{utcnow().strftime('%H%M%S%f')}",
            language="hi",
            is_construction_worker=True,
            state={"onboarding_done": False, "pending": "name"},
        )
        db.add(worker)
        db.commit()
    return worker


def create_worker(db: Session, *, name: str | None = None, language: str = "hi", source: str = "web") -> Worker:
    worker = Worker(
        phone=f"web-{utcnow().strftime('%H%M%S%f')}-{utcnow().microsecond}",
        name=name,
        language=language,
        is_construction_worker=True,
        source=source,
        state={"onboarding_done": False, "pending": "name" if not name else "district"},
    )
    if name:
        worker.state = {**worker.state, "pending": "district"}
    db.add(worker)
    db.flush()
    memory.refresh_memory(db, worker)
    db.commit()
    db.refresh(worker)
    return worker


def bootstrap(
    db: Session,
    *,
    worker_id: str | None = None,
    language: str | None = None,
) -> dict[str, Any]:
    worker = db.get(Worker, worker_id) if worker_id else ensure_demo_worker(db)
    if worker is None:
        worker = ensure_demo_worker(db)
    if language in {"hi", "en"}:
        worker.language = language
        db.flush()
    lang = worker.language or "hi"

    recent_messages = sorted(worker.messages, key=lambda msg: msg.created_at)[-40:]
    last_message = recent_messages[-1] if recent_messages else None
    show_greeting = True
    if last_message is not None and not memory.is_returning(worker):
        # No duplicate greeting after an active conversation; history is enough.
        show_greeting = False

    greeting_text = ""
    greeting_blocks: list[dict[str, Any]] = []
    greeting_suggestions: list[str] = []
    if show_greeting:
        if not worker.name or _compute_pending(worker) is not None:
            if worker.name:
                display = display_worker_name(worker, lang)
                greeting_text = copy.t(
                    f"नमस्ते {display} जी! 🙏\nआपकी प्रोफ़ाइल पूरी करने के लिए एक-दो जानकारी और चाहिए।",
                    f"Namaste {display} ji! 🙏\nI need a little more information to complete your profile.",
                    lang,
                )
                pending = _compute_pending(worker)
                if pending:
                    q, q_suggestions = copy.question_for(pending, lang)
                    greeting_text += f"\n\n{q}"
                    greeting_suggestions = q_suggestions
            else:
                greeting_text = copy.intro(lang)
                greeting_suggestions = list(copy.ONBOARDING_QUESTIONS["name"][2])
        elif memory.returning_context(worker, lang):
            greeting_text, greeting_blocks, greeting_suggestions = copy.returning_greeting(worker, lang)
        else:
            result = elig.recommend(worker, lang, limit=1)
            name = display_worker_name(worker, lang)
            if lang == "hi":
                greeting_text = (
                    f"नमस्ते {name} जी! 🙏\n"
                    "मैं आपकी प्रोफ़ाइल और पिछली बातचीत याद रखता हूँ।"
                )
                if result:
                    greeting_text += f"\nसबसे मज़बूत योजना: *{result[0]['name_hi']}* — {result[0]['percent']}% शर्तें पूरी।"
                greeting_text += "\nआज क्या जानना चाहेंगे?"
                greeting_suggestions = ["मेरी योजनाएँ", "दस्तावेज़ सूची", "आवेदन की स्थिति"]
            else:
                greeting_text = (
                    f"Namaste {name} ji! 🙏\n"
                    "I remember your profile and our previous conversation."
                )
                if result:
                    greeting_text += f"\nStrongest match: *{result[0]['name_en']}* — {result[0]['percent']}% conditions met."
                greeting_text += "\nWhat would you like to know today?"
                greeting_suggestions = ["My schemes", "Document checklist", "Application status"]

    demo_workers = []
    for candidate in db.scalars(select(Worker).order_by(Worker.created_at)).all():
        if candidate.id in {"ram-singh-demo", "sunita-devi-demo", "arjun-kumar-demo", "meena-devi-demo"}:
            tags = {
                "ram-singh-demo": "14 दिन बाद लौटे",
                "sunita-devi-demo": "कार्ड नवीनीकरण",
                "arjun-kumar-demo": "लेबर कार्ड नहीं",
                "meena-devi-demo": "मातृत्व सहायता",
            }
            demo_workers.append(
                {
                    "id": candidate.id,
                    "name": candidate.name,
                    "district": candidate.district,
                    "tag": tags.get(candidate.id, ""),
                    "last_active_label": memory.format_last_active(candidate.last_active_at, lang),
                }
            )

    return {
        "worker": worker_full(worker, lang),
        "messages": [message_out(msg) for msg in recent_messages],
        "greeting": {
            "text": greeting_text,
            "blocks": greeting_blocks,
            "suggestions": greeting_suggestions,
            "show": show_greeting,
        },
        "demo_workers": demo_workers,
        "capabilities": integrations.ui_capabilities(lang),
        "langgraph": LANGGRAPH_AVAILABLE,
        "returning": memory.is_returning(worker),
    }
