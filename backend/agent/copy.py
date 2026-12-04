"""Hindi/English reply copy and rich response blocks.

Keeping the language here makes the demo easy to review with native speakers.
"""

from __future__ import annotations

from typing import Any

from backend.models import Worker
from backend.services import applications as apps
from backend.services import documents as docs
from backend.services import eligibility as elig
from backend.services.memory import build_memory_summary, returning_context
from backend.services.names import display_worker_name
from backend.services.schemes import store

ONBOARDING_QUESTIONS = {
    "name": (
        "सबसे पहले आपका नाम बताइए।",
        "First, please tell me your name.",
        ["राम सिंह", "सुनीता देवी", "My name is Ram Singh"],
    ),
    "district": (
        "आप किस जिले में रहते हैं?",
        "Which district do you live in?",
        ["कानपुर", "लखनऊ", "वाराणसी"],
    ),
    "age": (
        "आपकी उम्र कितनी है?",
        "How old are you?",
        ["34 साल", "29", "42"],
    ),
    "days_worked": (
        "पिछले 12 महीनों में आपने लगभग कितने दिन निर्माण कार्य किया है?",
        "Roughly how many days did you do construction work in the last 12 months?",
        ["120 दिन", "लगभग 90 दिन", "6 महीने"],
    ),
    "labour_card": (
        "क्या आपके पास UPBOCW का श्रमिक (लेबर) कार्ड है? अगर हाँ, तो कितने समय से?\n(जैसे: “हाँ, 2 साल से”)",
        "Do you have a UPBOCW labour card? If yes, for how long? (e.g. “Yes, for 2 years”)",
        ["हाँ, 2 साल से", "हाँ, अपडेटेड है", "नहीं, कार्ड नहीं है"],
    ),
    "children": (
        "आपके कितने बच्चे हैं? उनकी उम्र और पढ़ाई के बारे में भी बता दीजिए।",
        "How many children do you have? Please share their ages and schooling.",
        ["2 बच्चे — बेटी 16, बेटा 10; दोनों स्कूल में", "कोई बच्चा नहीं", "1 बच्चा, 7 साल, स्कूल में"],
    ),
}


def t(hi: str, en: str, language: str = "hi") -> str:
    return hi if language == "hi" else en


def intro(language: str = "hi") -> str:
    if language == "hi":
        return (
            "नमस्ते! 🙏\n"
            "मैं श्रमिक साथी हूँ — आपका AI कल्याण सहायक।\n"
            "मैं सरकारी योजनाएँ खोजने, पात्रता समझने, दस्तावेज़ों की जाँच करने और आवेदन के कदमों में मदद करता हूँ।\n\n"
            "सबसे पहले आपका नाम बताइए।"
        )
    return (
        "Namaste! 🙏\n"
        "I am Shramik Saathi, your AI welfare assistant.\n"
        "I help you find government schemes, understand eligibility, check documents and follow application steps.\n\n"
        "First, please tell me your name."
    )


def question_for(pending: str, language: str = "hi") -> tuple[str, list[str]]:
    hi, en, suggestions = ONBOARDING_QUESTIONS.get(
        pending, ("कृपया थोड़ी और जानकारी दीजिए।", "Please share a little more information.", [])
    )
    return (hi if language == "hi" else en), suggestions


def acknowledgement(field: str, worker: Worker, language: str = "hi") -> str:
    if field == "name" and worker.name:
        return t(f"नमस्ते {display_worker_name(worker, language)} जी! 🙏", f"Hello {display_worker_name(worker, language)} ji! 🙏", language)
    if field == "district" and worker.district:
        return t(f"ठीक है, {worker.district}।", f"Got it — {worker.district}.", language)
    if field == "age":
        return t("धन्यवाद।", "Thank you.", language)
    if field == "days_worked":
        return t("समझ गया।", "Understood.", language)
    if field == "labour_card":
        if worker.registered_worker:
            if worker.registration_active:
                return t("आपका श्रमिक कार्ड सक्रिय है — अच्छी बात है।", "Your labour card is active — good.", language)
            return t("कार्ड है, लेकिन नवीनीकरण बाकी है। इसे भी साथ रखें।", "You have a card, but renewal is due. Keep that in mind.", language)
        return t(
            "कोई बात नहीं। लेबर कार्ड बनवाने में मैं आपकी मदद करूँगा।",
            "No problem. I will help you get a labour card.",
            language,
        )
    if field == "children":
        return t("धन्यवाद।", "Thank you.", language)
    return t("धन्यवाद।", "Thank you.", language)


def scheme_cards_block(results: list[dict[str, Any]], language: str = "hi", title: str | None = None) -> dict[str, Any]:
    from backend.services.serializers import scheme_card

    return {
        "type": "scheme_cards",
        "title": title or t("आपके लिए संभावित योजनाएँ", "Possible schemes for you", language),
        "schemes": [scheme_card(result, language) for result in results],
    }


def eligibility_block(result: dict[str, Any], language: str = "hi") -> dict[str, Any]:
    return {
        "type": "eligibility_detail",
        "scheme_id": result["id"],
        "name_hi": result["name_hi"],
        "name_en": result["name_en"],
        "percent": result["percent"],
        "met": result["met"],
        "unmet": result["unmet"],
        "unknown": result["unknown"],
        "total": result["total"],
        "status": result["status"],
        "status_hi": result["status_hi"],
        "status_en": result["status_en"],
        "criteria": [
            {
                "id": criterion["id"],
                "label_hi": criterion["label_hi"],
                "label_en": criterion["label_en"],
                "status": criterion["status"],
                "display_value": criterion["display_value"],
                "detail_hi": criterion["detail_hi"],
                "detail_en": criterion["detail_en"],
            }
            for criterion in result["criteria"]
        ],
        "next_question": result.get("next_question"),
        "source_url": result.get("source_url"),
        "last_verified": result.get("last_verified"),
        "version": result.get("version"),
    }


def checklist_block(worker: Worker, scheme: dict[str, Any], language: str = "hi") -> dict[str, Any]:
    items = docs.checklist_for_scheme(worker, scheme, language)
    missing = [item for item in items if item["required"] and item["status"] not in docs.RECEIVED_STATUSES]
    return {
        "type": "document_checklist",
        "scheme_id": scheme["id"],
        "scheme_name_hi": scheme["name_hi"],
        "scheme_name_en": scheme["name_en"],
        "items": items,
        "missing_count": len(missing),
        "received": sum(1 for item in items if item["required"] and item["status"] in docs.RECEIVED_STATUSES),
        "total_required": len([item for item in items if item["required"]]),
    }


def tracker_block(worker: Worker, application, language: str = "hi") -> dict[str, Any]:
    return apps.application_block(worker, application, language)


def registration_block(language: str = "hi") -> dict[str, Any]:
    if language == "hi":
        steps = [
            "90 दिन के निर्माण कार्य का प्रमाण या निर्धारित प्रारूप पर स्व-घोषणा तैयार करें।",
            "आयु प्रमाण, यूपी निवास प्रमाण, आधार, बैंक पासबुक और फोटो जुटाएँ।",
            "UPBOCW/UPLMIS पोर्टल पर नया पंजीकरण खोलें, या नज़दीकी श्रम कार्यालय/CSC जाएँ।",
            "फॉर्म भरें, दस्तावेज़ अपलोड करें और पंजीकरण संख्या/रसीद सुरक्षित रखें।",
            "अंशदान (contribution) जमा करके कार्ड सक्रिय रखें; समय पर नवीनीकरण कराएँ।",
        ]
        documents = ["90_day_proof", "age_proof", "residence_proof", "aadhaar", "bank_passbook", "passport_photo"]
        note = "पंजीकरण के बाद 90 दिन और 365 दिन जैसी शर्तें योजना के अनुसार लागू होती हैं। अंतिम जानकारी श्रम कार्यालय से पुष्टि करें।"
    else:
        steps = [
            "Prepare proof of 90 days of construction work, or the prescribed self-declaration.",
            "Collect age proof, UP residence proof, Aadhaar, bank passbook and a photograph.",
            "Start a new registration on UPBOCW/UPLMIS or visit the nearest labour office/CSC.",
            "Fill the form, upload documents and keep the registration number/receipt safe.",
            "Pay the contribution to keep the card active and renew it on time.",
        ]
        documents = ["90_day_proof", "age_proof", "residence_proof", "aadhaar", "bank_passbook", "passport_photo"]
        note = "After registration, scheme-specific conditions such as 90 days and 365 days may apply. Confirm final details with the labour office."
    return {
        "type": "registration_guide",
        "title": t("लेबर कार्ड कैसे बनवाएँ", "How to get a labour card", language),
        "steps": steps,
        "documents": [
            {
                "doc_type": doc_type,
                "name_hi": store.document(doc_type).get("name_hi", doc_type),
                "name_en": store.document(doc_type).get("name_en", doc_type),
                "where_hi": store.document(doc_type).get("where_hi", ""),
                "where_en": store.document(doc_type).get("where_en", ""),
                "fallback_hi": store.document(doc_type).get("fallback_hi", ""),
                "fallback_en": store.document(doc_type).get("fallback_en", ""),
            }
            for doc_type in documents
        ],
        "link": "https://upbocw.in/",
        "note": note,
    }


def memory_recap_block(worker: Worker, language: str = "hi") -> dict[str, Any] | None:
    context = returning_context(worker, language)
    if not context:
        return None
    scheme = context["scheme"]
    return {
        "type": "memory_recap",
        "title": t("पिछली बातचीत से याद है", "Remembered from last time", language),
        "summary": build_memory_summary(worker, language),
        "scheme_id": scheme["id"],
        "scheme_name_hi": scheme["name_hi"],
        "scheme_name_en": scheme["name_en"],
        "received": context["received_names"],
        "missing": context["missing_names"],
        "days_away": context["days_away"],
    }


def returning_greeting(worker: Worker, language: str = "hi") -> tuple[str, list[dict[str, Any]], list[str]]:
    context = returning_context(worker, language)
    name = display_worker_name(worker, language)
    if not context:
        return (
            t(f"नमस्ते {name} जी! 🙏", f"Namaste {name} ji! 🙏", language),
            [],
            [t("मेरे लिए योजनाएँ दिखाइए", "Show my schemes", language)],
        )
    scheme = context["scheme"]
    scheme_name = store.name(scheme, language)
    received = context["received_names"]
    missing = context["missing_names"]
    missing_doc = missing[0] if missing else t("कोई दस्तावेज़", "a document", language)
    if language == "hi":
        lines = [
            f"नमस्ते {name} जी! 🙏",
            "आपका फिर से स्वागत है।",
            f"पिछली बार हम आपकी *{scheme_name}* की आवेदन तैयारी कर रहे थे।",
            "मुझे याद है:",
        ]
        lines.extend(f"✔ {doc}" for doc in received)
        if missing:
            lines.append(f"✘ {missing_doc} बाकी था।")
            lines.append("")
            lines.append(f"क्या {missing_doc} मिल गया?")
        else:
            lines.append("✔ सभी ज़रूरी दस्तावेज़ मिल गए थे।")
            lines.append("")
            lines.append("क्या आप आवेदन आगे बढ़ाना चाहेंगे?")
        text = "\n".join(lines)
        suggestions = (
            ["हाँ, मिल गया", "नहीं, अभी नहीं", "दस्तावेज़ सूची दिखाइए"]
            if missing
            else ["आवेदन आगे बढ़ाइए", "दस्तावेज़ दिखाइए", "मेरी योजनाएँ"]
        )
    else:
        lines = [
            f"Namaste {name} ji! 🙏",
            "Welcome back.",
            f"Last time we were preparing your *{scheme_name}* application.",
            "I remember:",
        ]
        lines.extend(f"✔ {doc}" for doc in received)
        if missing:
            lines.append(f"✘ {missing_doc} was pending.")
            lines.append("")
            lines.append(f"Have you received the {missing_doc}?")
        else:
            lines.append("✔ All required documents were received.")
            lines.append("")
            lines.append("Would you like to continue the application?")
        text = "\n".join(lines)
        suggestions = (
            ["Yes, I got it", "No, not yet", "Show document checklist"]
            if missing
            else ["Continue application", "Show documents", "My schemes"]
        )
    blocks = [block for block in [memory_recap_block(worker, language)] if block]
    return text, blocks, suggestions


def recommendation_text(worker: Worker, results: list[dict[str, Any]], language: str = "hi") -> str:
    name = display_worker_name(worker, language)
    top = results[0] if results else None
    if language == "hi":
        text = (
            f"धन्यवाद {name} जी! 🙏\n"
            "आपकी जानकारी के आधार पर मैंने योजनाएँ जाँचीं। आपके लिए सबसे प्रासंगिक योजनाएँ ये हैं।"
        )
        if top:
            text += f"\n\nसबसे मज़बूत योजना: *{top['name_hi']}* — {top['percent']}% शर्तें पूरी ({top['met']}/{top['total']})।"
        if not worker.registered_worker:
            text += "\n\nपहले लेबर कार्ड बनवाना ज़रूरी है, क्योंकि अधिकांश योजनाओं में सक्रिय पंजीकरण चाहिए।"
        text += "\n\nयह शुरुआती पात्रता जाँच है, अंतिम स्वीकृति नहीं। जो जानकारी बाकी है, उसे पूरा करने पर परिणाम बदल सकता है।"
        return text
    text = (
        f"Thank you {name} ji! 🙏\n"
        "I checked the schemes against your profile. These are the most relevant ones."
    )
    if top:
        text += f"\n\nStrongest match: *{top['name_en']}* — {top['percent']}% conditions met ({top['met']}/{top['total']})."
    if not worker.registered_worker:
        text += "\n\nA labour card is the first step, because most schemes require active registration."
    text += "\n\nThis is an initial eligibility check, not final approval. Unknown conditions can change the result."
    return text


def detail_text(result: dict[str, Any], language: str = "hi") -> str:
    name_hi = result["name_hi"]
    name_en = result["name_en"]
    if language == "hi":
        text = (
            f"*{name_hi}* में आपकी स्थिति:\n"
            f"✔ {result['met']} शर्तें पूरी\n"
            f"✘ {result['unmet']} शर्तें पूरी नहीं\n"
            f"? {result['unknown']} शर्तों की जानकारी बाकी\n"
            f"कुल {result['percent']}% शर्तें पूरी हैं।"
        )
        if result["unknown"]:
            text += "\n\nजो शर्तें “जानकारी बाकी” हैं, उन्हें पूरा नहीं माना गया है।"
        unmet = [c for c in result["criteria"] if c["status"] == "unmet"]
        if unmet:
            text += f"\nइस समय पूरी नहीं: {unmet[0]['label_hi']}।"
        if result["status"] == "eligible":
            text += "\n\nशाबाश! सभी ज़रूरी शर्तें पूरी हैं। यह अंतिम स्वीकृति नहीं है — विभाग की जाँच के बाद पुष्टि होगी।"
        elif result["status"] == "needs_info":
            text += "\n\nकुछ जानकारी पूरी होने पर पात्रता और साफ़ होगी।"
        else:
            text += "\n\nअभी इस योजना की कुछ शर्तें पूरी नहीं हैं। आप दूसरी योजनाएँ भी देख सकते हैं।"
        next_q = result.get("next_question")
        if next_q and next_q.get("question_hi"):
            text += f"\n\nएक जानकारी और चाहिए: {next_q['question_hi']}"
        return text
    text = (
        f"*{name_en}* status:\n"
        f"✔ {result['met']} conditions met\n"
        f"✘ {result['unmet']} not met\n"
        f"? {result['unknown']} unknown\n"
        f"Overall {result['percent']}% conditions met."
    )
    if result["unknown"]:
        text += "\n\nUnknown conditions are not treated as satisfied."
    unmet = [c for c in result["criteria"] if c["status"] == "unmet"]
    if unmet:
        text += f"\nCurrently not met: {unmet[0]['label_en']}."
    if result["status"] == "eligible":
        text += "\n\nAll required conditions are met. This is not final approval; the department will verify."
    elif result["status"] == "needs_info":
        text += "\n\nEligibility will become clearer once the missing information is provided."
    else:
        text += "\n\nSome conditions are not met right now. You can also explore other schemes."
    next_q = result.get("next_question")
    if next_q and next_q.get("question_en"):
        text += f"\n\nOne more detail: {next_q['question_en']}"
    return text


def documents_text(worker: Worker, scheme: dict[str, Any], language: str = "hi") -> str:
    items = docs.checklist_for_scheme(worker, scheme, language)
    required = [item for item in items if item["required"]]
    received = [item for item in required if item["status"] in docs.RECEIVED_STATUSES]
    missing = [item for item in required if item["status"] not in docs.RECEIVED_STATUSES]
    name = scheme["name_hi"] if language == "hi" else scheme["name_en"]
    if language == "hi":
        text = f"*{name}* के लिए दस्तावेज़ों की स्थिति: {len(received)}/{len(required)} मिल चुके हैं।"
        if missing:
            text += "\n\nअभी बाकी:\n" + "\n".join(f"• {item['name_hi']}" for item in missing)
            first = missing[0]
            text += f"\n\n{first['name_hi']} कहाँ से मिलेगा?\n{first['where_hi']}"
            if first.get("fallback_hi"):
                text += f"\nविकल्प: {first['fallback_hi']}"
            text += "\n\nफोटो भेजने के लिए नीचे दस्तावेज़ सूची में “फोटो भेजें” दबाएँ।"
        else:
            text += "\n\nसभी ज़रूरी दस्तावेज़ मिल गए हैं। अब आवेदन के अगले कदम पर चलें।"
        return text
    text = f"*{name}* document status: {len(received)}/{len(required)} received."
    if missing:
        text += "\n\nPending:\n" + "\n".join(f"• {item['name_en']}" for item in missing)
        first = missing[0]
        text += f"\n\nWhere to get {first['name_en']}:\n{first['where_en']}"
        if first.get("fallback_en"):
            text += f"\nFallback: {first['fallback_en']}"
        text += "\n\nUse “Upload photo” in the checklist below."
    else:
        text += "\n\nAll required documents are received. Move to the next application step."
    return text


def apply_text(worker: Worker, application, scheme: dict[str, Any], language: str = "hi") -> str:
    missing = docs.missing_documents(worker, scheme)
    name = scheme["name_hi"] if language == "hi" else scheme["name_en"]
    status_hi = apps.APP_STATUS_LABELS["hi"].get(application.status, application.status)
    status_en = apps.APP_STATUS_LABELS["en"].get(application.status, application.status)
    if language == "hi":
        if missing:
            names = ", ".join(store.document_name(doc, "hi") for doc in missing)
            return (
                f"*{name}* के लिए आवेदन शुरू कर दिया है।\n"
                f"पहले ये ज़रूरी दस्तावेज़ बाकी हैं: {names}।\n"
                "इन्हें पूरा करते ही अगला कदम खुलेगा।"
            )
        current = application.steps[application.current_step] if application.current_step < len(application.steps) else None
        step = current["title_hi"] if current else "आवेदन पूरा"
        return (
            f"*{name}* के लिए आपका आवेदन {status_hi} है।\n"
            f"अगला कदम: *{step}*।\n\n"
            f"आधिकारिक लिंक: {scheme.get('official_url', 'https://www.uplmis.in/')}\n"
            "मैं आपकी ओर से सरकारी पोर्टल पर आवेदन जमा नहीं कर सकता; मैं कदम-दर-कदम मार्गदर्शन करूँगा।"
        )
    if missing:
        names = ", ".join(store.document_name(doc, "en") for doc in missing)
        return (
            f"Your *{name}* application has been started.\n"
            f"These required documents are still pending: {names}.\n"
            "Complete them to unlock the next step."
        )
    current = application.steps[application.current_step] if application.current_step < len(application.steps) else None
    step = current["title_en"] if current else "Application complete"
    return (
        f"Your *{name}* application is {status_en}.\n"
        f"Next step: *{step}*.\n\n"
        f"Official link: {scheme.get('official_url', 'https://www.uplmis.in/')}\n"
        "I cannot submit the government form on your behalf; I will guide you step by step."
    )


def document_received_text(
    worker: Worker,
    doc_type: str,
    scheme: dict[str, Any] | None,
    application,
    language: str = "hi",
) -> str:
    doc_name = store.document_name(doc_type, language)
    name = display_worker_name(worker, language)
    if language == "hi":
        text = (
            f"बहुत बढ़िया {name} जी! 😊\n"
            f"मैंने *{doc_name}* को आपकी सूची में जोड़ दिया है (स्वयं बताया गया — स्टाफ़ जाँच के बाद अंतिम पुष्टि होगी)।"
        )
        if scheme:
            missing = docs.missing_documents(worker, scheme)
            if missing:
                names = ", ".join(store.document_name(doc, "hi") for doc in missing)
                text += f"\n\nअभी इन दस्तावेज़ों की ज़रूरत है: {names}।"
            else:
                text += "\n\nअब सभी ज़रूरी दस्तावेज़ मिल गए हैं।"
        if application:
            current = application.steps[application.current_step] if application.current_step < len(application.steps) else None
            if current:
                text += f"\nअगला कदम: *{current['title_hi']}*।"
            if scheme and not docs.missing_documents(worker, scheme):
                text += f"\nआधिकारिक लिंक: {scheme.get('official_url', 'https://www.uplmis.in/')}"
        return text
    text = (
        f"Excellent {name} ji! 😊\n"
        f"I have added *{doc_name}* to your list (self-reported — staff will verify it)."
    )
    if scheme:
        missing = docs.missing_documents(worker, scheme)
        if missing:
            names = ", ".join(store.document_name(doc, "en") for doc in missing)
            text += f"\n\nStill needed: {names}."
        else:
            text += "\n\nAll required documents are now received."
    if application:
        current = application.steps[application.current_step] if application.current_step < len(application.steps) else None
        if current:
            text += f"\nNext step: *{current['title_en']}*."
        if scheme and not docs.missing_documents(worker, scheme):
            text += f"\nOfficial link: {scheme.get('official_url', 'https://www.uplmis.in/')}"
    return text


def document_not_received_text(doc_type: str, language: str = "hi") -> str:
    meta = store.document(doc_type)
    if language == "hi":
        return (
            f"कोई बात नहीं। *{meta.get('name_hi', doc_type)}* के लिए:\n"
            f"{meta.get('where_hi', 'नज़दीकी श्रम कार्यालय या CSC से संपर्क करें।')}\n\n"
            f"विकल्प: {meta.get('fallback_hi', 'श्रम कार्यालय से सलाह लें।')}\n"
            "जब मिल जाए, मुझे बताइए या फोटो भेजिए। मैं आपकी जगह याद रखूँगा।"
        )
    return (
        f"No problem. For *{meta.get('name_en', doc_type)}*:\n"
        f"{meta.get('where_en', 'Contact the nearest labour office or CSC.')}\n\n"
        f"Fallback: {meta.get('fallback_en', 'Ask the labour office for advice.')}\n"
        "When you get it, tell me or send a photo. I will remember where we stopped."
    )


def guidance_text(doc_type: str, language: str = "hi") -> str:
    meta = store.document(doc_type)
    if language == "hi":
        text = f"*{meta.get('name_hi', doc_type)}* कहाँ से मिलेगा?\n{meta.get('where_hi', '')}"
        if meta.get("fallback_hi"):
            text += f"\n\nअगर यह न मिले: {meta['fallback_hi']}"
        if meta.get("official_url"):
            text += f"\n\nआधिकारिक लिंक: {meta['official_url']}"
        return text
    text = f"Where to get *{meta.get('name_en', doc_type)}*:\n{meta.get('where_en', '')}"
    if meta.get("fallback_en"):
        text += f"\n\nFallback: {meta['fallback_en']}"
    if meta.get("official_url"):
        text += f"\n\nOfficial link: {meta['official_url']}"
    return text


def step_done_text(worker: Worker, application, scheme: dict[str, Any], language: str = "hi") -> str:
    if language == "hi":
        if application.status == "approved":
            return (
                "बहुत बढ़िया! 🎉\n"
                "आपकी आवेदन यात्रा के सभी कदम पूरे हो गए हैं।\n"
                "अब आवेदन की स्थिति सरकारी पोर्टल/श्रम कार्यालय से देखते रहें। कोई भी पूछताछ आए तो मुझे बताइए।"
            )
        current = application.steps[application.current_step] if application.current_step < len(application.steps) else None
        text = "बहुत बढ़िया! कदम पूरा हो गया। ✅"
        if current:
            text += f"\nअगला कदम: *{current['title_hi']}*।"
        return text
    if application.status == "approved":
        return (
            "Excellent! 🎉\nAll steps in your application journey are complete.\n"
            "Keep checking the status on the government portal/labour office. Tell me if you get any query."
        )
    current = application.steps[application.current_step] if application.current_step < len(application.steps) else None
    text = "Well done! Step completed. ✅"
    if current:
        text += f"\nNext step: *{current['title_en']}*."
    return text


def help_text(language: str = "hi") -> str:
    if language == "hi":
        return (
            "मैं इन चीज़ों में मदद कर सकता हूँ:\n"
            "• आपकी स्थिति के अनुसार योजनाएँ खोजना\n"
            "• हर शर्त की पात्रता जाँचना (पूरी / नहीं पूरी / जानकारी बाकी)\n"
            "• बाकी दस्तावेज़ और उन्हें कहाँ से लेना है, बताना\n"
            "• आवेदन के कदम और आधिकारिक लिंक देना\n"
            "• आपकी पिछली बातचीत और आवेदन की प्रगति याद रखना\n\n"
            "आप पूछ सकते हैं: “मेरे लिए कौन-सी योजनाएँ हैं?”, “दस्तावेज़ कहाँ से मिलेंगे?”, “आवेदन कैसे करें?”"
        )
    return (
        "I can help with:\n"
        "• Finding schemes for your situation\n"
        "• Checking each eligibility condition (met / not met / unknown)\n"
        "• Listing pending documents and where to get them\n"
        "• Application steps and official links\n"
        "• Remembering your past conversation and application progress\n\n"
        "Try: “Which schemes are for me?”, “Where do I get the documents?”, “How do I apply?”"
    )
