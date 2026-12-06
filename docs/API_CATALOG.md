# Shramik Saathi AI — API Catalogue

**Last updated:** 2026-12-06  
**Status:** planning inventory. A row here is not proof that access has been approved.  
**Epic:** [#74 — API integration catalog, data contracts and provider onboarding](https://github.com/Kaushalendra-Marcus/shramik/issues/74)

The machine-readable source of truth is now
[`integrations/registry.json`](../integrations/registry.json), with the
government access tracker in
[`integrations/government_access.json`](../integrations/government_access.json).
`python scripts/check_integrations.py` validates both in CI. See
[`docs/INTEGRATIONS.md`](INTEGRATIONS.md) for the status model, adapter contract
and go-live checklist.

> **Current state:** every government provider is `proposed`. No government
> API, MoU or sandbox is approved. The app runs in guidance-only mode and the
> worker UI never advertises online submission.

This document lists every API the product needs to collect real worker and scheme data, verify documents, communicate with workers, run the assistant, and operate the service. Each API maps to a GitHub issue that owns the detailed contract, access path, acceptance criteria and fallback.

---

## How to read this catalogue

- **Existing** means an earlier ticket already owns the API contract.
- **New** means the API wave added a dedicated ticket.
- **Internal / framework** means the row is an internal service or adapter pattern, not an external provider.
- **Access path** is the intended route to the data. Many government departments do not expose public APIs, so the ticket includes discovery, a memorandum of understanding (MoU), or an authorised partner route.
- **Fallback** is what the product must do when access is unavailable. No integration may scrape a portal without written permission.
- **Ticket** links to the issue with the full acceptance criteria. The issue is authoritative; this file is the readable index.

---

## Summary

| Category | APIs | Scope |
| --- | ---: | --- |
| Government and identity | 23 | Aadhaar, e-Shram, UPLMIS, UPBOCW, e-District, Bhulekh, PAN, bank verification, DBT, scheme status, reference data and grievances |
| Communication and language | 6 | WhatsApp, SMS/IVR, email, push, Bhashini, notification orchestration |
| AI | 5 | LLM, embeddings and vector search, OCR, moderation, evaluation |
| Data platform | 8 | PostgreSQL, Redis, object storage, queue, search, maps, analytics, feature flags |
| Security and operations | 7 | OIDC, secrets/KMS, monitoring, helpdesk, CI/CD, WAF, eSign/DSC |
| Partner and governance | 3 | Partner API, government adapter framework, API contract registry |
| **Total** | **52** | |

---

## 1. Government and identity APIs

| API | What we collect or verify | Ticket | Access path / fallback |
| --- | --- | --- | --- |
| UIDAI Aadhaar eKYC / offline XML | Identity, address and a verification receipt | [#77](https://github.com/Kaushalendra-Marcus/shramik/issues/77) | AUA/KUA or sub-AUA provider. Fallback: offline XML/QR and manual review. |
| DigiLocker | Issuer-signed documents | [#33](https://github.com/Kaushalendra-Marcus/shramik/issues/33) | DigiLocker OAuth. Fallback: manual upload. |
| e-Shram | UAN, registration, occupation and family data | [#78](https://github.com/Kaushalendra-Marcus/shramik/issues/78) | e-Shram API or authorised partner. Fallback: e-Shram card upload. |
| UPLMIS | Worker registration, membership and dues | [#79](https://github.com/Kaushalendra-Marcus/shramik/issues/79) | Department API or MoU. Fallback: labour card upload. |
| UPBOCW | Application, sanction and payment status | [#80](https://github.com/Kaushalendra-Marcus/shramik/issues/80) | Department API or MoU. Fallback: pre-filled pack and CSC or portal filing. |
| e-District | Income, caste, residence, birth, death and marriage certificates | [#81](https://github.com/Kaushalendra-Marcus/shramik/issues/81) | State e-District API or partner. Fallback: assisted certificate application. |
| UP Bhulekh | Land records for address or property checks | [#82](https://github.com/Kaushalendra-Marcus/shramik/issues/82) | Official or partner API where available. Fallback: khatauni upload and review. |
| PAN verification | Identity and financial KYC | [#83](https://github.com/Kaushalendra-Marcus/shramik/issues/83) | Protean, NSDL, Income Tax Department or an authorised KYC provider. Fallback: PAN card upload. |
| Bank account, IFSC and penny drop | Account and account-holder verification | [#84](https://github.com/Kaushalendra-Marcus/shramik/issues/84) | RBI IFSC directory and a licensed penny-drop provider. Fallback: passbook or cancelled cheque. |
| PFMS / DBT | Disbursement status and reconciliation | [#35](https://github.com/Kaushalendra-Marcus/shramik/issues/35) | PFMS/DBT feed where available. Fallback: staff reconciliation. |
| PM-JAY and ABHA | Health cover and health ID | [#85](https://github.com/Kaushalendra-Marcus/shramik/issues/85) | NHA partner APIs. Fallback: Ayushman card upload. |
| PM-SYM, NPS and APY | Pension enrolment and contributions | [#86](https://github.com/Kaushalendra-Marcus/shramik/issues/86) | Provider or aggregator API. Fallback: guidance and document checklist. |
| PMSBY and PMJJBY | Accident and life insurance | [#87](https://github.com/Kaushalendra-Marcus/shramik/issues/87) | Bank or insurer API. Fallback: branch guidance. |
| NSP and UP scholarship | Scholarship application and status | [#88](https://github.com/Kaushalendra-Marcus/shramik/issues/88) | NSP or UP scholarship API or partner. Fallback: assisted application. |
| PMAY-G and PMAY-U | Housing beneficiary and instalment status | [#89](https://github.com/Kaushalendra-Marcus/shramik/issues/89) | PMAY portal, API or MoU. Fallback: assisted application. |
| PMMVY | Maternity benefit | [#90](https://github.com/Kaushalendra-Marcus/shramik/issues/90) | PMMVY API or health facility channel. Fallback: anganwadi or health-facility guidance. |
| UDID | Disability certificate and status | [#91](https://github.com/Kaushalendra-Marcus/shramik/issues/91) | UDID API or partner. Fallback: UDID card upload. |
| Kanya Vivah | Marriage scheme application and payment | [#92](https://github.com/Kaushalendra-Marcus/shramik/issues/92) | UP portal API or MoU. Fallback: assisted application. |
| Death and disability assistance | Nominee claim and status | [#93](https://github.com/Kaushalendra-Marcus/shramik/issues/93) | UPBOCW claim API or MoU. Fallback: assisted claim and human support. |
| LGD, India Post PIN and UDISE | Geography, pincode and school directory | [#94](https://github.com/Kaushalendra-Marcus/shramik/issues/94) | Public APIs or bulk downloads. Fallback: cached dataset. |
| data.gov.in | Open datasets and statistics | [#95](https://github.com/Kaushalendra-Marcus/shramik/issues/95) | API key. Fallback: cached snapshot with provenance. |
| CPGRAMS | Grievance registration and tracking | [#96](https://github.com/Kaushalendra-Marcus/shramik/issues/96) | API or partner where available. Fallback: guided manual filing. |
| Shram Suvidha and Skill India | Labour registration and skilling | [#97](https://github.com/Kaushalendra-Marcus/shramik/issues/97) | API or partner discovery. Fallback: guidance and referrals. |

---

## 2. Communication and language APIs

| API | What we collect or send | Ticket | Access path / fallback |
| --- | --- | --- | --- |
| WhatsApp Cloud API / BSP | Chat, templates, media and delivery status | [#31](https://github.com/Kaushalendra-Marcus/shramik/issues/31) | Meta Cloud API or BSP. Fallback: SMS, IVR or web. |
| SMS and IVR | OTP, status and feature-phone access | [#32](https://github.com/Kaushalendra-Marcus/shramik/issues/32) | DLT-registered SMS gateway and IVR provider. Fallback: WhatsApp or web. |
| Email (SES or Resend) | Transactional and formal notices | [#98](https://github.com/Kaushalendra-Marcus/shramik/issues/98) | Provider API with SPF, DKIM and DMARC. Fallback: in-app notification. |
| Push (FCM and APNs) | Deadline and status reminders | [#99](https://github.com/Kaushalendra-Marcus/shramik/issues/99) | Firebase Cloud Messaging and APNs. Fallback: SMS or WhatsApp. |
| Bhashini | Speech-to-text, text-to-speech and translation | [#100](https://github.com/Kaushalendra-Marcus/shramik/issues/100) | Bhashini APIs. Fallback: browser Web Speech and typed text. |
| Notification service | Channel selection, preferences and deduplication | [#37](https://github.com/Kaushalendra-Marcus/shramik/issues/37) | Internal service over the channels above. Fallback: in-app inbox. |

---

## 3. AI APIs

| API | What it provides | Ticket | Access path / fallback |
| --- | --- | --- | --- |
| LLM provider | Extraction and explanation | [#47](https://github.com/Kaushalendra-Marcus/shramik/issues/47) | OpenAI-compatible or self-hosted model. Fallback: deterministic agent. |
| Embeddings and vector search | Grounded retrieval over scheme rules | [#49](https://github.com/Kaushalendra-Marcus/shramik/issues/49) | Provider embeddings with pgvector. Fallback: keyword or BM25 search. |
| OCR / document AI | Field extraction from images and PDFs | [#36](https://github.com/Kaushalendra-Marcus/shramik/issues/36) | Tesseract or a managed document AI. Fallback: human review. |
| Moderation | Safety classification | [#50](https://github.com/Kaushalendra-Marcus/shramik/issues/50) | Provider moderation or local rules. Fallback: block and review. |
| Evaluation | Conversation and retrieval quality scoring | [#51](https://github.com/Kaushalendra-Marcus/shramik/issues/51) | Langfuse, LangSmith or an in-house harness. Fallback: manual review. |

The eligibility decision itself is deterministic and never delegated to an LLM. See [#5](https://github.com/Kaushalendra-Marcus/shramik/issues/5) and [#38](https://github.com/Kaushalendra-Marcus/shramik/issues/38).

---

## 4. Data platform APIs

| API | What it provides | Ticket | Access path / fallback |
| --- | --- | --- | --- |
| PostgreSQL | Primary transactional database | [#25](https://github.com/Kaushalendra-Marcus/shramik/issues/25) | Managed PostgreSQL. Fallback: SQLite for local development only. |
| Redis | Cache, sessions, OTP and rate limits | [#26](https://github.com/Kaushalendra-Marcus/shramik/issues/26) | Managed Redis. Fallback: database and in-process limits. |
| S3-compatible object storage | Encrypted documents and exports | [#101](https://github.com/Kaushalendra-Marcus/shramik/issues/101) | AWS S3, Cloudflare R2 or MinIO. Fallback: local development storage only. |
| Durable queue and event bus | OCR, notifications, imports and webhooks | [#102](https://github.com/Kaushalendra-Marcus/shramik/issues/102) | SQS, RabbitMQ or Redis Streams. Fallback: synchronous processing with limits. |
| Search (OpenSearch or Meilisearch) | Scheme, document and help search | [#103](https://github.com/Kaushalendra-Marcus/shramik/issues/103) | Search service. Fallback: database search. |
| Maps and geocoding | Office and CSC locator | [#104](https://github.com/Kaushalendra-Marcus/shramik/issues/104) | Google Maps, Mapbox or OSM. Fallback: static office list. |
| Analytics and warehouse | Privacy-safe funnels and impact measurement | [#72](https://github.com/Kaushalendra-Marcus/shramik/issues/72) | PostHog or a warehouse. Fallback: operational logs only. |
| Feature flags | Progressive rollout and kill switches | [#23](https://github.com/Kaushalendra-Marcus/shramik/issues/23) | Unleash, LaunchDarkly or config. Fallback: environment configuration. |

---

## 5. Security and operations APIs

| API | What it provides | Ticket | Access path / fallback |
| --- | --- | --- | --- |
| OIDC provider | Staff single sign-on | [#10](https://github.com/Kaushalendra-Marcus/shramik/issues/10) | Google Workspace, Microsoft Entra or equivalent. Fallback: time-bound break-glass admin. |
| Secrets manager and KMS | Credentials, encryption keys and rotation | [#53](https://github.com/Kaushalendra-Marcus/shramik/issues/53) | Vault, AWS Secrets Manager or GCP Secret Manager. No production fallback. |
| Monitoring (OpenTelemetry and Sentry) | Traces, metrics and errors | [#58](https://github.com/Kaushalendra-Marcus/shramik/issues/58) | OpenTelemetry backend and Sentry. Fallback: logs and health checks. |
| Helpdesk (Freshdesk or equivalent) | Complaints and support tickets | [#71](https://github.com/Kaushalendra-Marcus/shramik/issues/71) | Provider API. Fallback: shared support inbox. |
| CI/CD (GitHub) | Build, test and deploy | [#57](https://github.com/Kaushalendra-Marcus/shramik/issues/57) | GitHub Actions with protected environments. Fallback: manual deploy, not for production. |
| WAF and CAPTCHA | Abuse and bot prevention | [#54](https://github.com/Kaushalendra-Marcus/shramik/issues/54) | Cloudflare or equivalent and hCaptcha. Fallback: application rate limits. |
| eSign and DSC | Digital signature and attestation | [#69](https://github.com/Kaushalendra-Marcus/shramik/issues/69) | Licensed eSign or DSC provider. Fallback: manual attestation. |

---

## 6. Partner and governance

| Component | What it provides | Ticket | Notes |
| --- | --- | --- | --- |
| Partner API and webhooks | NGO, CSC and ULB integrations | [#105](https://github.com/Kaushalendra-Marcus/shramik/issues/105) | OAuth2, scoped access, signed webhooks and versioning. Fallback: staff console. |
| UPBOCW adapter framework | Common contract for government adapters | [#34](https://github.com/Kaushalendra-Marcus/shramik/issues/34) | Framework ticket; provider-specific contracts are #79, #80 and #81. Fallback: assisted manual path. |
| API contract registry | Ownership, status, data class and fallback | [#75](https://github.com/Kaushalendra-Marcus/shramik/issues/75) | Machine-readable registry validated in CI. Fallback: this document. |

Related governance, not APIs:

- [#76](https://github.com/Kaushalendra-Marcus/shramik/issues/76) — government API access, MoU and sandbox tracker.
- [#12](https://github.com/Kaushalendra-Marcus/shramik/issues/12) — consent ledger.
- [#56](https://github.com/Kaushalendra-Marcus/shramik/issues/56) — DPDP compliance pack.
- [#29](https://github.com/Kaushalendra-Marcus/shramik/issues/29) — audit log and decision provenance.
- [#55](https://github.com/Kaushalendra-Marcus/shramik/issues/55) — PII classification and least-privilege access.

---

## Access reality check

Many government systems do not expose a public API to private platforms. Each government ticket therefore covers four steps:

1. **Discover** whether an official API, partner API or departmental channel exists.
2. **Obtain access** through an MoU, empanelment, an authorised aggregator or a CSC route.
3. **Integrate** with consent, rate limits, retries, idempotency, audit and a sandbox.
4. **Fall back** to a pre-filled pack, assisted application or manual review when access is unavailable.

The product must never claim to fetch or submit data that it cannot lawfully access. The capability registry in [#75](https://github.com/Kaushalendra-Marcus/shramik/issues/75) is what the UI reads, so disabled integrations are hidden or clearly labelled.

---

## What is deliberately not collected

- Raw Aadhaar numbers, OTPs or biometrics.
- Full bank account numbers, PINs or credentials.
- Clinical records, diagnoses or prescriptions.
- Biometric data for authentication.
- Portal data obtained by scraping without written permission.
- More family, health or financial data than a scheme actually needs.

---

## Adding a new API

1. Open a ticket using the API issue structure: provider, data, access path, consent, sandbox, rate limits, fallback and acceptance criteria.
2. Add the API to this catalogue and to the machine-readable registry in [#75](https://github.com/Kaushalendra-Marcus/shramik/issues/75).
3. Confirm the legal basis and consent purpose in [#12](https://github.com/Kaushalendra-Marcus/shramik/issues/12).
4. Build contract tests and a sandbox implementation before production credentials.
5. Update the capability registry only when the provider is live.
6. Document the off switch and the manual fallback in the runbook.

---

## Related documents

- [README](../README.md) — setup, architecture and demo script.
- [API overview](../README.md#api-overview) — the current HTTP endpoints exposed by this prototype.
- [#74 API epic](https://github.com/Kaushalendra-Marcus/shramik/issues/74) — the workstream that owns this catalogue.
- [#75 API contract registry](https://github.com/Kaushalendra-Marcus/shramik/issues/75) — the authoritative issue for ownership and go-live status.
