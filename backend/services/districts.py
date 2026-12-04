"""Uttar Pradesh district recognition, including Hindi and common aliases."""

from __future__ import annotations

import re

# canonical English name, Hindi display name, extra aliases
DISTRICTS: list[tuple[str, str, tuple[str, ...]]] = [
    ("Agra", "आगरा", ()),
    ("Aligarh", "अलीगढ़", ()),
    ("Ambedkar Nagar", "अंबेडकर नगर", ("ambedkarnagar",)),
    ("Amethi", "अमेठी", ("amethi", "chatrapati shahuji maharaj nagar")),
    ("Amroha", "अमरोहा", ("j p nagar", "jyotiba phule nagar")),
    ("Auraiya", "औरैया", ()),
    ("Ayodhya", "अयोध्या", ("faizabad", "फैजाबाद")),
    ("Azamgarh", "आज़मगढ़", ()),
    ("Baghpat", "बागपत", ()),
    ("Bahraich", "बहराइच", ()),
    ("Ballia", "बलिया", ()),
    ("Balrampur", "बलरामपुर", ()),
    ("Banda", "बांदा", ()),
    ("Barabanki", "बाराबंकी", ()),
    ("Bareilly", "बरेली", ()),
    ("Basti", "बस्ती", ()),
    ("Bhadohi", "भदोही", ("sant ravidas nagar", "संत रविदास नगर")),
    ("Bijnor", "बिजनौर", ()),
    ("Budaun", "बदायूँ", ("budayun",)),
    ("Bulandshahr", "बुलंदशहर", ()),
    ("Chandauli", "चंदौली", ()),
    ("Chitrakoot", "चित्रकूट", ()),
    ("Deoria", "देवरिया", ()),
    ("Etah", "एटा", ()),
    ("Etawah", "इटावा", ()),
    ("Farrukhabad", "फर्रुखाबाद", ()),
    ("Fatehpur", "फतेहपुर", ()),
    ("Firozabad", "फिरोजाबाद", ()),
    ("Gautam Buddha Nagar", "गौतम बुद्ध नगर", ("noida", "greater noida", "नोएडा")),
    ("Ghaziabad", "गाज़ियाबाद", ("ghaziabad", "गाजियाबाद")),
    ("Ghazipur", "गाज़ीपुर", ("ghazipur",)),
    ("Gonda", "गोंडा", ()),
    ("Gorakhpur", "गोरखपुर", ()),
    ("Hamirpur", "हमीरपुर", ()),
    ("Hapur", "हापुड़", ("hapur", "panchsheel nagar")),
    ("Hardoi", "हरदोई", ()),
    ("Hathras", "हाथरस", ()),
    ("Jalaun", "जालौन", ("jalaun", "oren")),
    ("Jaunpur", "जौनपुर", ()),
    ("Jhansi", "झांसी", ()),
    ("Kannauj", "कन्नौज", ()),
    ("Kanpur Dehat", "कानपुर देहात", ("kanpur dehat", "kanpur rural", "रामाबाई नगर")),
    ("Kanpur Nagar", "कानपुर", ("kanpur", "कानपुर नगर")),
    ("Kasganj", "कासगंज", ("kasganj", "kanshiram nagar")),
    ("Kaushambi", "कौशांबी", ()),
    ("Kushinagar", "कुशीनगर", ("padrauna",)),
    ("Lakhimpur Kheri", "लखीमपुर खीरी", ("lakhimpur", "kheri")),
    ("Lalitpur", "ललितपुर", ()),
    ("Lucknow", "लखनऊ", ()),
    ("Maharajganj", "महराजगंज", ()),
    ("Mahoba", "महोबा", ()),
    ("Mainpuri", "मैनपुरी", ()),
    ("Mathura", "मथुरा", ()),
    ("Mau", "मऊ", ("mau nath bhanjan",)),
    ("Meerut", "मेरठ", ()),
    ("Mirzapur", "मिर्ज़ापुर", ("mirzapur",)),
    ("Moradabad", "मुरादाबाद", ()),
    ("Muzaffarnagar", "मुजफ्फरनगर", ()),
    ("Pilibhit", "पीलीभीत", ()),
    ("Pratapgarh", "प्रतापगढ़", ()),
    ("Prayagraj", "प्रयागराज", ("allahabad", "इलाहाबाद")),
    ("Rae Bareli", "रायबरेली", ("raebareli", "rae bareilly")),
    ("Rampur", "रामपुर", ()),
    ("Saharanpur", "सहारनपुर", ()),
    ("Sambhal", "संभल", ("bhimnagar",)),
    ("Sant Kabir Nagar", "संत कबीर नगर", ("khalilabad",)),
    ("Shahjahanpur", "शाहजहाँपुर", ("shahjahanpur",)),
    ("Shamli", "शामली", ("prabuddh nagar",)),
    ("Shravasti", "श्रावस्ती", ()),
    ("Siddharthnagar", "सिद्धार्थनगर", ("naugarh",)),
    ("Sitapur", "सीतापुर", ()),
    ("Sonbhadra", "सोनभद्र", ("sonbhadra", "sonebhadra")),
    ("Sultanpur", "सुल्तानपुर", ()),
    ("Unnao", "उन्नाव", ()),
    ("Varanasi", "वाराणसी", ("banaras", "benares", "kashi", "बनारस")),
]

_ALIASES: dict[str, tuple[str, str]] = {}
for canonical, hindi, aliases in DISTRICTS:
    _ALIASES[canonical.lower()] = (canonical, hindi)
    _ALIASES[hindi] = (canonical, hindi)
    for alias in aliases:
        _ALIASES[alias.lower()] = (canonical, hindi)


def _normalise(text: str) -> str:
    text = text.strip().lower()
    text = re.sub(r"[.,!?;:'\"()\[\]{}]", " ", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def find_district(text: str) -> tuple[str, str] | None:
    """Return (canonical, hindi) if a UP district appears in the text."""

    haystack = _normalise(text)
    if not haystack:
        return None
    # Longest aliases first so "kanpur dehat" beats "kanpur".
    for alias in sorted(_ALIASES, key=len, reverse=True):
        if alias in haystack:
            return _ALIASES[alias]
    return None


def clean_district_name(text: str) -> str:
    cleaned = re.sub(
        r"\b(mein|me|mai|main|rehta|rehti|hu|hoon|hun|live|lives|in|from|district|जिला|में|रहता|रहती|हूँ|हूं)\b",
        " ",
        text,
        flags=re.IGNORECASE,
    )
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" .,!?-")
    return cleaned[:80]


def district_display(value: str | None) -> str:
    if not value:
        return ""
    found = _ALIASES.get(value.lower())
    return found[1] if found else value
