# Integrations, capability registry and government access

This document describes how Shramik Saathi decides whether an external API may
be advertised, how adapters are isolated from the eligibility engine, and how
the government access tracker is maintained.

The two machine-readable sources of truth are:

- [`integrations/registry.json`](../integrations/registry.json) — one row per
  external API: owner, ticket, environment, auth, data classification, rate
  limit, timeout, sandbox, status, fallback, contract test and go-live checks.
- [`integrations/government_access.json`](../integrations/government_access.json)
  — the access path, agreement, document pack, blockers, next action and review
  date for every government provider.

Both are validated in CI by `python scripts/check_integrations.py`.

---

## Status model

| Status | Meaning | Visible to workers? |
| --- | --- | --- |
| `proposed` | Known need, no access requested yet | No |
| `access_requested` | Formal request submitted | No |
| `sandbox` | Sandbox credentials or mock available | No (staff training only) |
| `contract_tested` | Adapter passes its contract test, not approved for production | No |
| `approved` | Legal, privacy and security approvals complete | No, until live |
| `live` | Enabled for the approved scope | Only if also allowlisted in `INTEGRATION_ENABLED` |
| `degraded` | Temporarily unavailable; fallback in force | No |
| `retired` | Removed; historical records remain reproducible | No |

A provider becomes worker-visible only when **all** of these are true:

1. the registry status is `live`;
2. the provider id is in `INTEGRATION_ENABLED`;
3. the optional `INTEGRATION_SCOPES` district/scheme filter matches;
4. an adapter implementation exists;
5. the contract test file exists and `last_run` is within
   `INTEGRATION_CONTRACT_MAX_AGE_DAYS` (default 180).

Changing the registry status is enough to disable a provider without a code
deploy; `load_registry()` checks the file modification time on each request.

### Current state

Every government provider is `proposed`. There is no approved government API,
MoU or sandbox in the repository. The app therefore operates in guidance-only
mode and presents a manual application pack. The sandbox adapters for UPBOCW,
UPLMIS and e-District are staff-training mocks only and never appear in the
worker submission flow.

---

## Capability view for the UI

`GET /api/capabilities?language=hi|en` returns a small, public view:

```json
{
  "submission": {
    "available": false,
    "mode": "manual",
    "label_hi": "मैनुअल आवेदन",
    "reason_en": "Government API access is not approved yet; the manual path is available.",
    "fallback_en": "Prepare the application pack ... submit at a CSC or labour office."
  },
  "channels": { "whatsapp": {...}, "voice": {...} },
  "providers": [ { "id": "upbocw", "status": "proposed", "mode": "guidance" } ]
}
```

The bootstrap payload includes the same object. The scheme modal reads
`submission` and never claims online submission when `available` is false.

`GET /api/staff/integrations` returns the full registry, tracker, contract
health and in-process call metrics to authorised staff. `GET
/api/staff/government-access` returns the tracker and a blocked-provider
summary. Both require the `integration.read` permission; supervisors and above
have it. Sandbox training submissions require `integration.submit` and
`INTEGRATION_SANDBOX=true`.

---

## Adapter contract

`backend/services/adapters.py` defines `GovernmentAdapter`:

```python
verify_worker(worker_ref) -> AdapterResult
scheme_status(application_ref) -> AdapterResult
submit_application(payload, idempotency_key) -> AdapterResult
poll_status(receipt_id) -> AdapterResult
```

Adapters:

- never decide eligibility;
- receive a worker reference hash, never a government credential;
- never store portal credentials in the database;
- return an explicit `sandbox` flag and a receipt that is visibly a sandbox
  receipt;
- raise `AdapterError` with a stable code, retryability and a bilingual next
  action when the portal is unavailable or rejects a field.

The `SandboxAdapter` is deterministic, so retries and contract tests are
reproducible. A live adapter must be added behind the same interface and must
pass `tests/test_integrations.py`.

### Submission flow

`POST /api/workers/{worker_id}/applications/{scheme_id}/submissions` requires:

- `confirmed: true` — explicit human confirmation of the fields;
- `consent: true` — explicit consent confirmation, plus a granted
  `application_submission` consent event in the ledger;
- a unique `idempotency_key`;
- a provider that supports applications (`upbocw`, `uplmis`, `edistrict`);
- a clean preflight.

If no live adapter is enabled, the endpoint returns `manual_required` with the
manual pack and no fake receipt. If a live adapter is enabled, the service:

1. checks preflight and consent;
2. reuses the stored response for the same idempotency key and request hash;
3. calls the adapter with the registry timeout and bounded retries;
4. records `application.submission.started`, `.succeeded` or `.failed` in the
   append-only audit chain;
5. stores a recoverable `application_submissions` row on failure with the next
   action and manual fallback;
6. never marks the application submitted unless the adapter is live and returns
   `submitted` or `approved`.

### Preflight and manual pack

`GET /api/workers/{worker_id}/applications/{scheme_id}/preflight` checks:

- required profile fields;
- required documents from the scheme;
- guardian consent below age 18;
- district scope;
- IFSC format;
- profile name vs document name;
- date of birth vs age.

`GET /api/workers/{worker_id}/applications/{scheme_id}/manual-pack` returns the
prefilled fields, bilingual checklist, missing documents, application steps,
official URL and an input hash. It sets `can_submit: false` and never invents a
government acknowledgement number.

### Observability and redaction

`backend/services/integrations.py` logs only provider, operation, status,
latency and request id. `redact_payload()` removes names, phone numbers,
Aadhaar/PAN/account values, tokens and secrets before any payload is logged.
`/api/staff/integrations` exposes call counts, failures, timeouts and p95
latency; a production deployment should export the same counters to its metrics
backend.

---

## Government access tracker

Each row records:

- department, scheme, legal basis and agreement type;
- access path (official API, partner/aggregator, MoU, CSC or manual fallback);
- business and technical owner;
- request status, request date, POC, sandbox and production status;
- renewal date, blockers and data fields requested;
- document pack (`company_registration`, DPDP notice/consent, security
  questionnaire, data-flow diagram, retention policy, sample fields);
- decision log, next action and next-action date;
- budget/procurement note.

The tracker is reviewed weekly during the pilot and monthly after launch.
Overdue next actions are reported by `scripts/check_integrations.py`; the CI
script fails on a missing owner, fallback, data classification, document pack,
contract test or tracker row.

Legal and security evidence belongs in the access-controlled document store,
not in this repository. The tracker stores references only.

---

## Adding a provider or adapter

1. Add a registry row with every required field and a go-live checklist.
2. Add a tracker row if it is a government provider.
3. Add the adapter behind `GovernmentAdapter` and a contract test.
4. Set `contract_test` and `last_run` in the registry.
5. Run `python scripts/check_integrations.py` and `python -m pytest -q`.
6. Keep the status at `proposed`/`sandbox`/`contract_tested` until legal,
   privacy and security approvals are recorded.
7. Enable production with `INTEGRATION_ENABLED=<provider_id>` and, where
   needed, `INTEGRATION_SCOPES` for a district or scheme pilot.
8. Record the approval, rollback and deprecation decision in the tracker.

### Configuration

| Variable | Default | Purpose |
| --- | --- | --- |
| `INTEGRATION_ENABLED` | empty | Comma-separated live provider allowlist |
| `INTEGRATION_SANDBOX` | `false` | Enables mock adapters for staff training only |
| `INTEGRATION_SCOPES` | empty | JSON map of provider → `{districts, schemes}` |
| `INTEGRATION_MAX_RETRIES` | `2` | Retry attempts for retryable adapter errors |
| `INTEGRATION_RETRY_BACKOFF_SECONDS` | `0.05` | Linear retry backoff |
| `INTEGRATION_CONTRACT_MAX_AGE_DAYS` | `180` | Freshness limit for a live contract test |

### Deprecation policy

A provider is deprecated by moving it to `degraded` (fallback in force) and then
`retired`. Historical decisions and submission receipts remain readable. A
retired provider must keep its tracker row and decision log. Removing a
provider requires a release note, a fallback test and confirmation that no open
application depends on it.
