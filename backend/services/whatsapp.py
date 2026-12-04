"""Render assistant blocks into plain WhatsApp-friendly text."""

from __future__ import annotations

from typing import Any

from backend.services.schemes import store


def _line() -> str:
    return "\n"


def render_blocks(blocks: list[dict[str, Any]], language: str = "hi") -> str:
    parts: list[str] = []
    for block in blocks:
        kind = block.get("type")
        if kind == "scheme_cards":
            title = block.get("title") or ("संभावित योजनाएँ" if language == "hi" else "Possible schemes")
            parts.append(f"*{title}*")
            for scheme in block.get("schemes", [])[:3]:
                name = scheme["name_hi"] if language == "hi" else scheme["name_en"]
                status = scheme["status_hi"] if language == "hi" else scheme["status_en"]
                parts.append(f"• {name} — {scheme['percent']}% ({status})")
        elif kind == "eligibility_detail":
            name = block["name_hi"] if language == "hi" else block["name_en"]
            parts.append(f"*{name}*")
            for criterion in block.get("criteria", []):
                mark = {"met": "✔", "unmet": "✘", "unknown": "?"}.get(criterion["status"], "•")
                label = criterion["label_hi"] if language == "hi" else criterion["label_en"]
                parts.append(f"{mark} {label}")
            parts.append(
                f"{block['met']}/{block['total']} "
                + ("शर्तें पूरी" if language == "hi" else "conditions met")
            )
        elif kind == "document_checklist":
            parts.append("*" + ("दस्तावेज़ सूची" if language == "hi" else "Document checklist") + "*")
            for item in block.get("items", [])[:10]:
                name = item["name_hi"] if language == "hi" else item["name_en"]
                status = item["status_hi"] if language == "hi" else item["status_en"]
                parts.append(f"• {name} — {status}")
        elif kind == "application_tracker":
            parts.append("*" + ("आवेदन की स्थिति" if language == "hi" else "Application status") + "*")
            name = block["scheme_name_hi"] if language == "hi" else block["scheme_name_en"]
            parts.append(name)
            for index, step in enumerate(block.get("steps", [])):
                mark = "✔" if step.get("status") == "done" else ("▶" if step.get("status") == "current" else "•")
                title = step["title_hi"] if language == "hi" else step["title_en"]
                parts.append(f"{mark} {index + 1}. {title}")
        elif kind == "registration_guide":
            parts.append("*" + block["title"] + "*")
            for index, step in enumerate(block.get("steps", []), start=1):
                parts.append(f"{index}. {step}")
            if block.get("link"):
                parts.append(block["link"])
        elif kind == "memory_recap":
            parts.append("*" + block["title"] + "*")
            parts.append(block.get("summary", ""))
        if parts and parts[-1] != "":
            parts.append("")
    return _line().join(parts).strip()


def render_reply(text: str, blocks: list[dict[str, Any]], language: str = "hi") -> str:
    extra = render_blocks(blocks, language)
    if not extra:
        return text
    return f"{text}\n\n{extra}"
