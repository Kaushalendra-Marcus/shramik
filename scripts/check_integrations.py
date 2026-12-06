"""Validate the integration registry, tracker and known external call sites.

Run in CI and before a release::

    python scripts/check_integrations.py

The script fails when a provider is live without a fresh contract test, when a
credential reference is not an ``env:`` name, when the government tracker is
incomplete, or when a known external call site has no registry entry.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.services import integrations

# Each external call site must map to a provider in the registry. Adding a new
# network client means adding a provider row and a contract test, not only code.
EXTERNAL_CALL_SITES: dict[str, tuple[str, ...]] = {
    "backend/routers/whatsapp.py": ("whatsapp_cloud",),
    "backend/agent/llm.py": ("llm_openai",),
    "backend/services/ocr.py": ("ocr_tesseract",),
    "backend/services/adapters.py": ("upbocw", "uplmis", "edistrict"),
}


def main() -> int:
    problems: list[str] = []
    try:
        registry = integrations.load_registry(refresh=True)
        tracker = integrations.load_tracker(refresh=True)
    except integrations.RegistryError as exc:
        print(f"Integrations FAILED: {exc}")
        return 1

    providers = integrations.provider_index(registry)
    for path, provider_ids in EXTERNAL_CALL_SITES.items():
        if not (integrations.BASE_DIR / path).is_file():
            problems.append(f"external call site is missing: {path}")
            continue
        for provider_id in provider_ids:
            if provider_id not in providers:
                problems.append(f"{path}: no registry entry for {provider_id}")

    live = []
    for provider in registry.get("providers", []):
        health = integrations.contract_health(provider)
        if provider.get("status") == "live":
            live.append(provider["id"])
            if not health["ok"]:
                problems.append(
                    f"{provider['id']}: live without a fresh contract test "
                    f"({health['contract_test']}, last_run={health['last_run']})"
                )
        if health["stale"] and provider.get("status") in {"live", "approved"}:
            problems.append(f"{provider['id']}: contract test is stale")

    public_caps = integrations.ui_capabilities("en")
    if public_caps["submission"]["available"] and not live:
        problems.append("worker UI advertises submission with no live provider")

    summary = integrations.tracker_summary()
    due = [
        row
        for row in summary["blocked"]
        if row.get("next_action_due") and row["next_action_due"] < str(integrations.date.today())
    ]
    if due:
        problems.append(f"{len(due)} tracker next actions are overdue")

    if problems:
        print("Integrations FAILED:")
        for problem in problems:
            print(f"  - {problem}")
        return 1

    print(
        "Integrations OK: "
        f"{len(providers)} providers, {summary['total']} government tracker rows, "
        f"{len(live)} live, {len(summary['blocked'])} blocked with an owner and next action"
    )
    for row in summary["blocked"]:
        print(
            f"  - {row['provider_id']}: {row['next_action']} "
            f"(due {row['next_action_due']}, owner {row['business_owner']})"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
