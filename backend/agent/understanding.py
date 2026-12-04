"""Deterministic Hindi/Hinglish understanding.

The conversational agent must work without an LLM key, so this module owns
intent detection and slot extraction. An optional LLM layer can add to these
results when configured, but it can never override eligibility decisions.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from backend.models import Worker
from backend.services.documents import find_document_in_text
from backend.services.schemes import store

DEVANAGARI_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")

NUMBER_WORDS = {
    "ek": 1, "ekk": 1, "do": 2, "teen": 3, "tin": 3, "char": 4, "chaar": 4,
    "panch": 5, "paanch": 5, "chhah": 6, "chhe": 6, "che": 6, "saat": 7,
    "aath": 8, "nau": 9, "das": 10, "gyarah": 11, "barah": 12,
    "एक": 1, "दो": 2, "तीन": 3, "चार": 4, "पांच": 5, "पाँच": 5, "छह": 6,
    "छः": 6, "सात": 7, "आठ": 8, "नौ": 9, "दस": 10, "ग्यारह": 11, "बारह": 12,
}

YES_WORDS = {
    "haan", "han", "ha", "haa", "yes", "yeah", "yep", "bilkul", "sahi", "theek",
    "ji", "ji haan", "ji han", "हाँ", "हां", "हा", "जी", "बिलकुल", "सही", "ठीक",
}
NO_WORDS = {
    "nahi", "nahin", "na", "no", "nope", "mat", "नहीं", "नही", "ना", "मत",
}

SCHEME_KEYWORDS = {
    "sant_ravidas_shiksha": [
        "shiksha", "education", "school", "padhai", "scholarship", "sant ravidas",
        "शिक्षा", "स्कूल", "पढ़ाई", "स्कॉलरशिप", "संत रविदास",
    ],
    "kanya_vivah": ["kanya", "vivah", "marriage", "shaadi", "shadi", "विवाह", "शादी", "कन्या"],
    "gambhir_bimari": [
        "gambhir bimari", "bimari", "medical", "ilaaj", "hospital", "chikitsa",
        "बीमारी", "इलाज", "अस्पताल", "चिकित्सा", "स्वास्थ्य",
    ],
    "matritva_shishu": [
        "matritva", "maternity", "pregnan", "garbh", "delivery", "prasav", "bacche ka janm",
        "मातृत्व", "गर्भ", "प्रसव", "डिलीवरी", "बच्चे का जन्म",
    ],
    "nirmaan_mrtyu_divyangta": [
        "mrtyu", "mrityu", "death", "maut", "disability", "divyang", "accident",
        "durghatna", "मृत्यु", "मौत", "दिव्यांग", "दुर्घटना", "हादसा", "मुआवजा",
    ],
    "awasiya_vidyalaya": ["awasiya", "residential", "hostel", "आवासीय", "हॉस्टल"],
}

NON_UP = {
    "delhi", "mumbai", "bihar", "madhya pradesh", "rajasthan", "haryana",
    "punjab", "gujarat", "maharashtra", "बिहार", "दिल्ली", "मुंबई", "राजस्थान",
}

QUESTION_WORDS = [
    "kya", "kaun", "kaunsi", "kahan", "kahaan", "kaise", "kitna", "kitne",
    "batao", "bataiye", "dikhao", "dikhaiye", "dikha", "show", "chahiye", "?",
    "क्या", "कौन", "कौनसी", "कहाँ", "कहां", "कैसे", "कितना", "कितने", "बताओ", "बताइए",
    "दिखाओ", "दिखाइए", "दिखा", "दिखाएँ", "दिखायें",
]


def normalize(text: str) -> str:
    text = (text or "").translate(DEVANAGARI_DIGITS)
    text = text.replace("\u200d", "").replace("\u200c", "")
    text = text.lower().strip()
    text = re.sub(r"[\u2018\u2019\u201c\u201d]", "'", text)
    text = re.sub(r"\s+", " ", text)
    return text


def _tokens(text: str) -> list[str]:
    return re.findall(r"[a-zA-Z\u0900-\u097F]+|\d+", text)


def parse_count_token(text: str, *, max_value: int = 20) -> int | None:
    match = re.search(r"\b(\d{1,3})\b", text)
    if match:
        value = int(match.group(1))
        if 0 <= value <= max_value:
            return value
    for token in _tokens(text):
        if token in NUMBER_WORDS:
            return NUMBER_WORDS[token]
    return None


def parse_yes_no(text: str) -> str | None:
    norm = normalize(text)
    if not norm:
        return None
    words = set(_tokens(norm))
    # Negation should win over a stray affirmative token.
    if words & NO_WORDS or re.search(r"\b(nahi|nahin|नहीं|नही)\b", norm):
        return "no"
    if words & YES_WORDS or re.search(r"\b(haan|han|हाँ|हां)\b", norm):
        return "yes"
    return None


def is_question(text: str) -> bool:
    norm = normalize(text)
    return "?" in norm or any(word in norm for word in QUESTION_WORDS)


def parse_age(text: str) -> int | None:
    norm = normalize(text)
    patterns = [
        r"(?:umar|age|उम्र|आयु)\s*(?:hai|है|:|-)?\s*(\d{1,2})",
        r"(\d{1,2})\s*(?:saal|varsh|year|years|साल|वर्ष)\s*(?:ki|ka|old|umar|आयु|की|का)?",
        r"(\d{1,2})\s*(?:साल|वर्ष)\s*(?:की|का)?",
    ]
    for pattern in patterns:
        match = re.search(pattern, norm)
        if match:
            value = int(match.group(1))
            if 14 <= value <= 90:
                return value
    if re.fullmatch(r"\d{1,2}", norm.strip()):
        value = int(norm.strip())
        if 14 <= value <= 90:
            return value
    return None


def parse_days_worked(text: str) -> int | None:
    norm = normalize(text)
    if re.search(r"(saal bhar|pura saal|पूरा साल|साल भर|पूरे साल)", norm):
        return 365
    months = re.search(r"(\d{1,2}|ek|do|teen|char|chaar|panch|paanch|chhah|che|सात|आठ|नौ|दस|एक|दो|तीन|चार|पांच|पाँच|छह)\s*(mahine|month|months|महीने|माह)", norm)
    if months:
        count = parse_count_token(months.group(1), max_value=12)
        if count is not None:
            return min(365, count * 30)
    days = re.search(r"(\d{1,3})\s*(din|days?|दिन)", norm)
    if days:
        return min(365, int(days.group(1)))
    if re.fullmatch(r"\d{1,3}", norm.strip()):
        value = int(norm.strip())
        if 0 <= value <= 365:
            return value
    return None


def parse_duration_days(text: str) -> int | None:
    norm = normalize(text)
    years = re.search(r"(\d{1,2}|ek|do|teen|char|chaar|panch|paanch|एक|दो|तीन|चार|पांच)\s*(saal|year|years|वर्ष|साल)", norm)
    if years:
        count = parse_count_token(years.group(1), max_value=60)
        if count is not None:
            return count * 365
    months = re.search(r"(\d{1,2}|ek|do|teen|char|chaar|panch|paanch|एक|दो|तीन|चार|पांच)\s*(mahine|month|months|महीने|माह)", norm)
    if months:
        count = parse_count_token(months.group(1), max_value=120)
        if count is not None:
            return count * 30
    if re.search(r"(abhi|naya|new|हाल|अभी|नया|इस साल|is saal)", norm):
        return 0
    return None


def parse_labour_card(text: str, pending: str | None) -> dict[str, Any]:
    norm = normalize(text)
    mentions_card = any(word in norm for word in ["labour card", "labor card", "लेबर कार्ड", "श्रमिक कार्ड", "card", "कार्ड"])
    if pending != "labour_card" and not mentions_card:
        return {}
    yes_no = parse_yes_no(norm)
    negative_phrases = ["nahi hai", "नहीं है", "नही है", "nahin hai", "card nahi", "कार्ड नहीं"]
    if yes_no == "no" or any(phrase in norm for phrase in negative_phrases):
        return {"registered_worker": False, "registration_active": False}
    if yes_no == "yes" or mentions_card or pending == "labour_card":
        if yes_no is None and not mentions_card and pending != "labour_card":
            return {}
        updates: dict[str, Any] = {"registered_worker": True, "registration_active": True}
        duration = parse_duration_days(norm)
        if duration is not None:
            updates["membership_days"] = duration
        if any(word in norm for word in ["renew", "expire", "purana", "पुराना", "रिन्यू", "नवीनीकरण", "lapsed"]):
            updates["registration_active"] = False
        if any(word in norm for word in ["nahi chalu", "not active", "बंद", "निष्क्रिय"]):
            updates["registration_active"] = False
        return updates
    return {}


def parse_children(text: str, pending: str | None) -> list[dict[str, Any]] | None:
    norm = normalize(text)
    child_words = ["bachch", "bacch", "बच्च", "children", "child", "ladka", "ladki", "beta", "beti", "बेटा", "बेटी", "लड़का", "लड़की"]
    mentions = any(word in norm for word in child_words)
    if pending != "children" and not mentions:
        return None
    if re.search(r"(koi (bachcha|baccha|बच्चा) nahi|कोई (बच्चा|बच्चे) नहीं|no children|zero children|0 bachche|0 bacche)", norm):
        return []
    if parse_yes_no(norm) == "no" and not re.search(r"\d", norm):
        return []
    if pending == "children" and parse_yes_no(norm) == "no" and not mentions:
        return []

    details: list[dict[str, Any]] = []

    gender_words = {
        "female": ["ladki", "beti", "लड़की", "बेटी", "daughter", "girl"],
        "male": ["ladka", "beta", "लड़का", "बेटा", "son", "boy"],
    }
    for gender, words in gender_words.items():
        alias = "|".join(re.escape(word) for word in words)
        patterns = [
            rf"(?:{alias})\s*(?:ki\s*)?(?:umar|उम्र|age)?\s*[:\-]?\s*(\d{{1,2}})",
            rf"(\d{{1,2}})\s*(?:saal|वर्ष|साल|year|years)\s*(?:ki|ka|की|का|old)?\s*(?:{alias})",
        ]
        for pattern in patterns:
            for match in re.finditer(pattern, norm):
                age = int(match.group(1))
                if 0 <= age <= 45:
                    details.append({"age": age, "gender": gender})

    # De-duplicate near-identical child records.
    unique: list[dict[str, Any]] = []
    for detail in details:
        if not any(existing.get("gender") == detail.get("gender") and existing.get("age") == detail.get("age") for existing in unique):
            unique.append(detail)
    details = unique

    # Count only when it is directly attached to a child word, never from an age.
    count_match = re.search(
        r"(\d{1,2}|ek|do|teen|tin|char|chaar|panch|paanch|chhah|chhe|एक|दो|तीन|चार|पांच|पाँच|छह)"
        r"\s*(?:bachch\w*|bacch\w*|बच्च\w*|children|child|beta|beti|ladka|ladki|बेटा|बेटी|लड़का|लड़की)",
        norm,
    )
    explicit_count = parse_count_token(count_match.group(1), max_value=15) if count_match else None
    if explicit_count is None and details:
        explicit_count = len(details)
    if explicit_count is None and pending == "children" and re.fullmatch(r"\d{1,2}", norm.strip()):
        explicit_count = int(norm.strip())
    if explicit_count is None:
        return None

    # Gender-only mentions ("ek ladki aur ek ladka") still count as children.
    if not details:
        count_mentions = len(
            re.findall(r"(ladki|beti|लड़की|बेटी|ladka|beta|लड़का|बेटा|बच्चा|बच्ची)", norm)
        )
        if count_mentions:
            explicit_count = max(explicit_count, min(count_mentions, 15))
        for _ in range(explicit_count):
            details.append({})

    count = max(explicit_count, len(details))
    if not count:
        return []
    count = min(count, 15)
    while len(details) < count:
        details.append({})
    details = details[:count]

    in_school: bool | None = None
    if any(word in norm for word in ["school", "college", "padh", "student", "स्कूल", "कॉलेज", "पढ़", "पढ़ाई"]):
        if any(word in norm for word in ["school nahi", "nahi padh", "स्कूल नहीं", "नहीं पढ़", "drop"]):
            in_school = False
        else:
            in_school = True

    class_levels = [int(match.group(1)) for match in re.finditer(r"(?:class|कक्षा|क्लास)\s*(\d{1,2})", norm)]
    class_levels += [int(match.group(1)) for match in re.finditer(r"\b(\d{1,2})(?:st|nd|rd|th)\b", norm)]
    for index, detail in enumerate(details):
        if in_school is not None and "in_school" not in detail:
            detail["in_school"] = in_school
        elif "in_school" not in detail:
            detail["in_school"] = None
        if index < len(class_levels):
            detail["class_level"] = class_levels[index]
        else:
            detail.setdefault("class_level", None)
        if detail.get("age") is not None and detail["age"] < 6:
            detail["in_school"] = False
    return details


def extract_name(text: str, pending: str | None) -> str | None:
    norm = normalize(text)
    pattern = re.search(
        r"(?:mera naam|my name is|naam hai|naam|मेरा नाम|नाम)\s*([a-zA-Z\u0900-\u097F]+(?:\s+[a-zA-Z\u0900-\u097F]+){0,3})",
        norm,
    )
    if pattern:
        candidate = pattern.group(1)
    elif pending == "name":
        candidate = norm
    else:
        return None
    candidate = re.sub(
        r"\b(hai|hoon|hun|hu|ji|main|mein|me|naam|name)\b",
        " ",
        candidate,
        flags=re.IGNORECASE,
    )
    # Devanagari vowel signs are combining marks, so \b does not fire after
    # words like "है". Match whole whitespace-delimited words instead.
    candidate = re.sub(r"(?<!\S)(?:मैं|हूँ|हूं|है|जी|नाम)(?!\S)", " ", candidate)
    candidate = re.sub(r"[^a-zA-Z\u0900-\u097F\s]", " ", candidate)
    candidate = re.sub(r"\s+", " ", candidate).strip()
    if not candidate or len(candidate) > 48:
        return None
    if candidate.lower() in {"namaste", "hello", "hi", "नमस्ते", "hindi", "english", "हिंदी"}:
        return None
    if any(word in candidate.lower() for word in ["kya", "kaun", "kahan", "kaise", "yojana", "card", "क्या", "कौन", "योजना", "कार्ड"]):
        return None
    if any(char.isdigit() for char in candidate):
        return None
    words = candidate.split()
    if len(words) > 5:
        return None
    if re.search(r"[a-zA-Z]", candidate):
        candidate = " ".join(word.capitalize() for word in words)
    return candidate


def detect_scheme(text: str) -> str | None:
    norm = normalize(text)
    best: tuple[int, str] | None = None
    for scheme_id, words in SCHEME_KEYWORDS.items():
        for word in words:
            if word in norm:
                score = len(word)
                if best is None or score > best[0]:
                    best = (score, scheme_id)
    return best[1] if best else None


def extract_facts(text: str) -> dict[str, Any]:
    norm = normalize(text)
    facts: dict[str, Any] = {}
    negative = any(word in norm for word in ["nahi", "nahin", "नहीं", "नही", "no "])

    if any(word in norm for word in ["garbh", "pregnan", "delivery", "prasav", "डिलीवरी", "प्रसव", "मातृत्व", "बच्चे का जन्म", "bacche ka janm", "बच्चा हुआ"]):
        facts["recent_childbirth"] = not negative
        if any(word in norm for word in ["hospital", "asptal", "aspatal", "आँगनवाड़ी", "anganwadi", "अस्पताल"]):
            facts["institutional_delivery"] = not negative
        if any(word in norm for word in ["pehla", "first", "पहला"]):
            facts["birth_order"] = 1
        if any(word in norm for word in ["dusra", "second", "दूसरा"]):
            facts["birth_order"] = 2
        if any(word in norm for word in ["teesra", "third", "तीसरा"]):
            facts["birth_order"] = 3

    if any(word in norm for word in ["ilaaj", "इलाज", "bimari", "बीमारी", "operation", "ऑपरेशन", "surgery", "कैंसर", "cancer", "kidney", "heart", "अस्पताल", "hospital"]):
        facts["medical_treatment"] = not negative
        if any(word in norm for word in ["sarkari hospital", "government hospital", "सरकारी अस्पताल", "empanelled", "ayushman hospital"]):
            facts["hospital_empanelled"] = not negative

    if "ayushman" in norm or "आयुष्मान" in norm:
        facts["ayushman_covered"] = not negative

    if any(word in norm for word in ["durghatna", "accident", "दुर्घटना", "हादसा", "mrtyu", "mrityu", "मृत्यु", "मौत", "death", "divyang", "दिव्यांग", "disability"]):
        facts["death_disability_event"] = not negative
        if any(word in norm for word in ["suicide", "atmahatya", "आत्महत्या"]):
            facts["not_suicide"] = False

    if any(word in norm for word in ["beti ki shaadi", "बेटी की शादी", "daughter marriage", "beti married"]):
        facts["daughter_married"] = not negative
        facts["daughter_marriage_event"] = True

    spouse_age = re.search(r"(?:patni|wife|पत्नी)\s*(?:ki umar|की उम्र|age)?\s*(\d{1,2})", norm)
    if spouse_age and 14 <= int(spouse_age.group(1)) <= 70:
        facts["spouse_age"] = int(spouse_age.group(1))

    return facts


def detect_gender(text: str) -> str | None:
    norm = normalize(text)
    if any(word in norm for word in ["mahila", "महिला", "female", "woman", "aurat", "औरत"]):
        return "female"
    if any(word in norm for word in ["purush", "पुरुष", "male", "man", "aadmi", "आदमी"]):
        return "male"
    return None


def classify_intent(
    text: str,
    pending: str | None,
    extracted: dict[str, Any],
    detected_scheme: str | None,
    doc_type: str | None,
    yes_no: str | None,
) -> str:
    norm = normalize(text)

    if norm.strip() in {"english", "angrezi", "अंग्रेज़ी", "अंग्रेजी", "hindi", "हिंदी", "हिन्दी"}:
        return "language"

    if yes_no == "yes" and any(phrase in norm for phrase in ["mil gaya", "mil gya", "मिल गया", "aa gaya", "आ गया", "received", "has been received"]):
        return "document_received"
    if yes_no == "no" and any(phrase in norm for phrase in ["nahi mila", "नहीं मिला", "नही मिला", "not received", "nahi aaya", "नहीं आया"]):
        return "document_not_received"

    if doc_type and any(word in norm for word in ["kahan", "kahaan", "kaise", "where", "how", "कहाँ", "कहां", "कैसे"]):
        return "doc_guidance"

    if any(word in norm for word in ["ho gaya", "ho gya", "kar diya", "kar liya", "complete", "completed", "done", "submit", "jama", "जमा", "हो गया", "कर दिया", "पूरा हो"]):
        return "step_done"

    if any(word in norm for word in ["status", "स्थिति", "कहाँ तक", "kahan tak", "progress", "अगला कदम", "next step", "aage kya", "आगे क्या", "link", "लिंक", "official", "आधिकारिक"]):
        return "status"

    if any(word in norm for word in ["apply", "aavedan", "aavedan", "application", "आवेदन", "form bhar", "फॉर्म", "shuru", "start", "karna hai", "करना है"]):
        return "apply"

    if any(word in norm for word in ["document", "documents", "kagaz", "kagaj", "dastavez", "कागज", "दस्तावेज", "दस्तावेज़", "प्रमाण पत्र", "certificate"]):
        return "documents"

    if any(word in norm for word in ["registration", "register", "renew", "नवीनीकरण", "रजिस्ट्रेशन", "लेबर कार्ड कैसे", "labour card kaise", "card kaise", "कार्ड कैसे", "card banw", "कार्ड बनव"]):
        return "registration"

    if any(word in norm for word in ["profile", "प्रोफ़ाइल", "प्रोफाइल", "meri jankari", "मेरी जानकारी", "mera profile"]):
        return "profile"

    if detected_scheme and any(word in norm for word in ["batao", "bataiye", "jankari", "jaankari", "details", "about", "kya hai", "बताओ", "बताइए", "जानकारी", "के बारे"]):
        return "scheme_detail"

    if any(word in norm for word in ["yojana", "yojna", "scheme", "schemes", "eligible", "patrata", "pात्रता", "पात्रता", "fayda", "faayda", "benefit", "entitled", "kaun si", "kaunsi", "suggest", "योजना", "फायदा", "लाभ"]):
        return "ask_schemes"

    if any(word in norm for word in ["help", "madad", "मदद", "kya kar sakte", "what can you do", "kaise madad"]):
        return "help"

    if any(word in norm for word in ["dhanyavad", "dhanyawad", "thank", "thanks", "शुक्रिया", "धन्यवाद"]):
        return "thanks"

    if re.match(r"^(namaste|namaskar|hi|hello|hey|ram ram|नमस्ते|नमस्कार|राम राम|हाय|हैलो)\b", norm) and len(norm) < 45:
        return "greeting"

    if norm.strip() in {"theek hai", "thik hai", "ok", "okay", "ठीक है", "accha", "अच्छा"}:
        return "ack"

    if extracted:
        return "provide_info"

    if pending and yes_no is not None:
        return "provide_info"

    return "unknown"


@dataclass
class Understanding:
    text: str
    norm: str
    language: str
    intent: str
    pending_before: str | None
    extracted: dict[str, Any] = field(default_factory=dict)
    facts: dict[str, Any] = field(default_factory=dict)
    detected_scheme: str | None = None
    doc_type: str | None = None
    yes_no: str | None = None
    question: bool = False
    name: str | None = None
    llm_used: bool = False


def analyze(worker: Worker, text: str, language: str | None = None) -> Understanding:
    language = language or worker.language or "hi"
    norm = normalize(text)
    state = worker.state or {}
    pending = state.get("pending")
    extracted: dict[str, Any] = {}

    name = extract_name(text, pending)
    if name:
        extracted["name"] = name

    from backend.services.districts import clean_district_name, find_district

    district = find_district(text)
    if district:
        extracted["district"] = district[1]
        extracted["up_resident"] = True
    elif pending == "district" and not is_question(text) and not name:
        cleaned = clean_district_name(text)
        if cleaned and 1 <= len(cleaned.split()) <= 3 and not any(city in cleaned.lower() for city in NON_UP):
            extracted["district"] = cleaned
            extracted["up_resident"] = True
        elif cleaned and any(city in cleaned.lower() for city in NON_UP):
            extracted["district"] = cleaned
            extracted["up_resident"] = False

    age = parse_age(text) if pending == "age" or re.search(r"(umar|age|उम्र|आयु)", norm) else None
    if age is not None:
        extracted["age"] = age

    if pending == "days_worked" or re.search(r"(din|days?|दिन|mahine|month|महीने)", norm):
        days = parse_days_worked(text)
        if days is not None:
            extracted["days_worked_12m"] = days

    extracted.update(parse_labour_card(text, pending))

    children = parse_children(text, pending)
    if children is not None:
        extracted["children"] = children

    gender = detect_gender(text)
    if gender:
        extracted["gender"] = gender

    facts = extract_facts(text)
    detected_scheme = detect_scheme(text)
    doc_type = find_document_in_text(text)
    yes_no = parse_yes_no(text)
    question = is_question(text)

    intent = classify_intent(text, pending, extracted, detected_scheme, doc_type, yes_no)

    # A recognised request ("show documents", "my schemes") should not be
    # swallowed as the answer to the current onboarding question.
    action_intents = {
        "language",
        "help",
        "registration",
        "doc_guidance",
        "documents",
        "status",
        "profile",
        "scheme_detail",
        "ask_schemes",
        "apply",
        "step_done",
        "document_received",
        "document_not_received",
    }
    if pending and intent in action_intents:
        if pending == "name" and not re.search(r"(mera naam|my name|naam hai|मेरा नाम|नाम है)", norm):
            extracted.pop("name", None)
            name = None
        if pending == "district" and not district:
            extracted.pop("district", None)
            extracted.pop("up_resident", None)

    return Understanding(
        text=text,
        norm=norm,
        language=language,
        intent=intent,
        pending_before=pending,
        extracted=extracted,
        facts=facts,
        detected_scheme=detected_scheme,
        doc_type=doc_type,
        yes_no=yes_no,
        question=question,
        name=name,
    )
