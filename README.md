# Shramik Saathi AI

**श्रमिक साथी AI** is a working prototype of a welfare assistant for construction workers in Uttar Pradesh. It speaks Hindi and English, collects a worker's profile conversationally, checks six UPBOCW schemes with a deterministic rule engine, explains what is missing, helps prepare an application, and remembers where the worker stopped.

The project includes two interfaces:

- **Worker app** — chat, eligibility cards, document checklist and upload, application tracker, scheme library, voice input/output, and a returning-worker memory recap.
- **Staff console** — caseload overview, worker transcript, document verification/rejection, case notes, and application-step advancement.

> **Important:** this is a demonstration, not a government service. Eligibility is **preliminary**, scheme details must be confirmed with the labour office/UPLMIS, and the assistant **does not submit government forms**. All demo workers are synthetic.

---

## What is implemented

| Area | Implementation |
| --- | --- |
| Conversation | Hindi/Hinglish/English intent and slot extraction; deterministic agent with an optional LLM extraction layer |
| Onboarding | Name, district, age, days worked, labour card, children; resumable and persistent |
| Eligibility | Typed rule DSL (`all`/`any`/`not`, comparisons, membership, date arithmetic); three-state results (`met` / `unmet` / `unknown`); `unknown` never counts as met; effective dates, conflict detection, reason codes and fact provenance |
| Schemes | Six versioned JSON schemes with sources, criteria, required/supporting documents, application steps and priority |
| Documents | Checklist, status ledger (`missing`, `reported`, `pending_verification`, `available`), acquisition guidance, magic-byte validation, uploads, optional OCR |
| Applications | Step-by-step tracker, preflight, manual application pack, staff advancement, honest “assistant does not submit” copy |
| Search | Hindi/English scheme, document and help search with spelling tolerance, facets and staff caseload scoping |
| Integrations | Versioned capability registry, government access tracker, sandbox adapter contracts, idempotent submissions, audit and a manual fallback; no government API is claimed live |
| Memory | Returning-worker recap built from the database: open application, received/missing documents, next step |
| Channels | Web SPA and WhatsApp Cloud API webhook plus a local simulator |
| Staff | Key-protected caseload, relevant-document filtering, verify/reject, notes, step advance, RBAC and audit |
| Voice | Browser Web Speech API for speech-to-text and text-to-speech (no cloud voice key required) |
| Deployment | SQLite zero-config or PostgreSQL; Dockerfile and Compose included |

The deterministic path works without any API key. The optional LLM layer only enriches slot extraction; it never decides eligibility.

### Integration honesty

`integrations/registry.json` is the source of truth for every external API.
`integrations/government_access.json` records the access path, owner, blockers
and next action for every government provider. The capability gate only
advertises an integration when the registry status is `live`, the provider is
allowlisted and its contract test is fresh. Today every government provider is
`proposed`, so the worker app offers a **manual application pack** and never a
fake government receipt. See [`docs/INTEGRATIONS.md`](docs/INTEGRATIONS.md).

---

## Quick start

Requirements: Python 3.11+ (tested on 3.14), and Node.js 20.19+ for the frontend build.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

cd frontend
npm ci
npm run build
cd ..

.venv/bin/python -m backend.cli migrate
uvicorn backend.main:app --reload
```

Open **http://127.0.0.1:8000**. The repository includes the built `static/` bundle; run `make frontend` (or `npm run build` inside `frontend/`) again whenever frontend code changes.

For frontend development, run FastAPI and Vite side by side. Vite proxies `/api` to the backend:

```bash
# terminal 1
uvicorn backend.main:app --reload

# terminal 2
cd frontend
npm run dev
```

Open **http://127.0.0.1:5173** for hot reload.

On first start the app creates `data/shramik.db`, seeds four synthetic workers, and opens on **Ram Singh**, a returning worker with an unfinished education-scheme application. Schema changes are managed by Alembic; `make run` and the Docker entrypoint apply migrations before uvicorn starts, and application startup fails fast if the database is behind. See [`docs/MIGRATIONS.md`](docs/MIGRATIONS.md).

Useful demo controls:

- **New journey** in the worker switcher creates a fresh worker and starts onboarding.
- **Reset demo** restores the seeded workers through `POST /api/demo/reset`.
- **Staff** tab: log in with `demo-staff` (override with `SHRAMIK_STAFF_KEY`).
- Health and service metadata: `GET /api/health`; interactive API docs: `/docs`.

### Docker

```bash
cp .env.example .env          # optional
docker compose up --build
```

This starts the app on `http://localhost:8000` and PostgreSQL 17. For a SQLite-only container, build the image and run it without Compose:

```bash
docker build -t shramik-saathi .
docker run --rm -p 8000:8000 -v "$PWD/data:/app/data" shramik-saathi
```

### Render + Vercel

The public demo is split into a Vercel frontend and a Render backend:

| Part | URL / setting |
| --- | --- |
| Frontend | https://shramik-ai.vercel.app |
| Backend API | https://shramik-saathi-api.onrender.com (`/docs`, `/api/health`) |
| Vercel project | root directory `frontend`, build `npm run build`, output `dist` |
| Vercel env | `VITE_API_BASE=https://shramik-saathi-api.onrender.com/api` |
| Render service | Docker runtime, repo root, `Dockerfile`, branch `main`, free plan, Singapore |

The Vercel build uses `base: "/"` and emits `frontend/dist`; local and Docker builds keep the existing `/static/` base and `static/` output. The browser calls the Render API directly, so the backend allows the Vercel origin through `CORS_ORIGINS` (default `*` for the demo; set an explicit allowlist for production).

The Render free web service uses an ephemeral filesystem. The seeded demo and uploads reset whenever the service restarts or redeploys. Attach a persistent disk at `/app/data` or point `DATABASE_URL` at managed PostgreSQL before treating the deployment as durable.

---

## Demo script (about 5 minutes)

1. **Returning worker.** Open the app as Ram Singh. The assistant greets him with a memory recap: Sant Ravidas education application, six documents received, school bonafide missing. Click **“हाँ, मिल गया”**. The certificate is recorded as *received — verification pending*, the application moves to **ready to apply**, and the next step is shown.
2. **Document help.** Click **“नहीं, अभी नहीं”** on a fresh reset to see where to obtain the school certificate, a fallback document, and the official link. Upload a sample file from the checklist to see the ledger and tracker update.
3. **New worker.** Create **New journey**, then answer in Hindi or English: name → district → age → days worked → labour card → children. The assistant shows ranked scheme cards, a met/unmet/unknown breakdown, and a document checklist for the best match.
4. **Staff console.** Open **Staff**, log in with `demo-staff`, click Ram Singh. The drawer shows only the open application's relevant documents. Verify the reported school certificate, add a case note, then mark the next application step complete. Reject a document to see the application fall back to *documents pending*.
5. **Language and voice.** Toggle **EN/हिंदी** in the header. The composer and header controls include browser voice input/output; Chrome/Edge work best.
6. **WhatsApp simulator.** In the API docs call `POST /api/whatsapp/simulate`:

   ```json
   {"phone": "919900001111", "message": "मेरा नाम रमेश कुमार है"}
   ```

   Send a second message with the same phone to see the same worker continue and the reply rendered in WhatsApp-friendly text.

---

## Architecture

```text
Browser SPA (React 19 + Vite)
  ├── chat + rich blocks        ├── scheme library
  ├── document upload           ├── application tracker
  └── staff console             └── browser voice
                │
                ▼
FastAPI (backend/main.py)
  ├── /api/chat ──► LangGraph StateGraph
  │                   load_context → understand → update_profile → action → persist
  │                   actions: onboarding, schemes, detail, documents, guidance,
  │                            received/not received, apply, step_done, status,
  │                            profile, registration, help, language, fallback
  ├── /api/workers, /api/schemes, /api/staff, /api/whatsapp, /api/demo
  └── /static + SPA fallback
                │
                ▼
Services (deterministic, no AI in decisions)
  ├── eligibility.py   tri-state rule engine from versioned JSON
  ├── documents.py     ledger, checklist, missing-document logic
  ├── applications.py  steps, status sync, tracker
  ├── memory.py        returning context and profile completion
  ├── schemes.py       validated JSON loader/store
  └── whatsapp.py      block → plain-text renderer
                │
                ▼
SQLAlchemy → SQLite (default) or PostgreSQL
  Worker, Document, Application, Message, CaseNote
```

The running system follows the supplied concept split: conversation and explanation on top, deterministic policy checks in the middle, versioned scheme data and relational memory at the bottom.

### Why the eligibility engine is deterministic

Every criterion is evaluated by normal Python against `schemes/*.json`. The model may help understand a sentence, but it cannot invent a “yes”. Each criterion is one of:

- `met` — the stored fact satisfies the rule;
- `unmet` — the stored fact contradicts the rule;
- `unknown` — the fact is absent or ambiguous.

`unknown` is **never** counted as met. A scheme is `eligible` only when every required criterion is met; one unmet required criterion makes it `not_eligible`; otherwise it is `needs_info`. The percentage is always `met / total` criteria, so it is a transparent readiness score rather than a probability.

Document states are equally explicit:

```text
missing → reported (worker says it exists / uploaded) → pending_verification → available
                    ↘ rejected → missing
```

`reported` counts as *received for the application checklist* but is not the same as staff-verified `available`. The UI says this in Hindi and English.

---

## Verified scheme library

Scheme JSON lives in [`schemes/`](schemes/). Each file carries a version, last-verified date, source URL, disclaimer, criteria, document list, priority and application steps. The rules are configuration, not code, so they can be reviewed and updated without retraining anything.

| Scheme | Key benefit (summary) | Priority |
| --- | --- | --- |
| संत रविदास शिक्षा प्रोत्साहन योजना / Sant Ravidas Shiksha Protsahan | ₹2,000–₹3,000 by school class; ₹12,000 for graduation/ITI/polytechnic; professional-course fee support up to ₹60,000 | 10 |
| कन्या विवाह सहायता योजना / Kanya Vivah Sahayata | ₹55,000 regular; ₹61,000 inter-caste; up to ₹65,000 mass marriage (up to two children) | 20 |
| गंभीर बीमारी सहायता योजना / Gambhir Bimari Sahayata | Reimbursement/advance equivalent to Ayushman Bharat benefit; no fixed maximum stated | 30 |
| मातृत्व, शिशु एवं बालिका मदद योजना / Matritva, Shishu Evam Baalika Madad | Three months' minimum wage + ₹1,000 medical bonus; child support up to ₹20,000/₹25,000; girl-child deposits | 40 |
| निर्माण कामगार मृत्यु एवं दिव्यांगता सहायता योजना / Nirmaan Kamgar Mrtyu Va Divyangta | Up to ₹5,25,000 accidental death; ₹2,25,000 natural death; ₹2–4 lakh permanent disability | 50 |
| आवासीय विद्यालय योजना / Awasiya Vidyalaya | Free residential education, food, clothing and facilities for workers' children | 60 |

Priorities are a demo ranking aid: when two schemes are equally ready, the one with the lower number is shown first. They are not an entitlement order.

Scheme data was checked on **2026-12-04** against UMANG/myScheme pages and public scheme descriptions. Source URLs are stored inside each JSON file and surfaced in the app's **About** view. Always confirm current amounts, deadlines and document formats with the official portal or labour office.

---

## Resume/memory model

Memory is database-backed, not a hidden model context:

- `Worker` holds the stable profile and JSON `state` (pending question, selected scheme, onboarding completion).
- `Document` is the per-worker ledger for each document type.
- `Application` stores scheme, status, current step and step history.
- `Message` stores the full chat transcript and rich blocks.
- `CaseNote` stores staff notes.

On bootstrap, `memory.returning_context()` finds the open application, checks received/missing documents and builds the recap. `RETURNING_WORKER_HOURS` (default 12) decides when a worker counts as returning; seeded Ram is 14 days old so the demo always opens with the recap. A finished active conversation is not greeted twice — the transcript is simply restored.

---

## API overview

All JSON endpoints are under `/api`. Staff endpoints require `X-Staff-Key` (or `?key=`) in the demo, or a staff bearer/HttpOnly session when `STAFF_SESSION_ONLY=true`. Worker auth is opt-in with `AUTH_REQUIRED=true`; see [Security and privacy](#security-and-privacy).

For the full production integration inventory — government APIs, WhatsApp, SMS/IVR, AI, storage, queues, search, maps and partner access — see [`docs/API_CATALOG.md`](docs/API_CATALOG.md).

| Method | Path | Purpose |
| --- | --- | --- |
| `POST` | `/api/auth/otp/request` | Request a six-digit OTP for a phone number |
| `POST` | `/api/auth/otp/verify` | Verify an OTP; sets rotating HttpOnly session cookies |
| `POST` | `/api/auth/refresh` | Rotate the refresh token; reuse revokes the family |
| `GET` | `/api/auth/me` | Current worker and session expiry |
| `GET` | `/api/auth/sessions` | Device/session list |
| `DELETE` | `/api/auth/sessions/{id}` | Revoke one device |
| `POST` | `/api/auth/logout` / `/logout-all` | Sign out one or every session |
| `GET` | `/api/consent-notices` | Versioned Hindi/English privacy notices |
| `GET/POST` | `/api/workers/{id}/consents` | Consent summary/history; grant or withdraw |
| `GET` | `/api/workers/{id}/export` | Machine-readable data export |
| `POST` | `/api/workers/{id}/corrections` | Apply or queue a correction |
| `POST` | `/api/workers/{id}/erasure` | Erase/anonymise unless a legal hold applies |
| `GET` | `/api/workers/{id}/decisions` | Eligibility decision provenance |
| `GET` | `/api/bootstrap?worker_id=` | Worker, transcript, greeting/recap, demo workers |
| `POST` | `/api/chat` | Send `{worker_id, message, language}`; returns reply blocks and updated worker |
| `GET/POST` | `/api/workers` | List workers / create a new worker |
| `GET` | `/api/workers/{id}` | Full worker, eligibility, documents, open application |
| `PATCH` | `/api/workers/{id}/language` | Switch `hi` / `en` |
| `PATCH` | `/api/workers/{id}/documents/{doc_type}` | Set document status (`missing`, `reported`, …) |
| `POST` | `/api/workers/{id}/documents/{doc_type}/upload` | Upload a document (image/PDF) |
| `GET` | `/api/schemes?worker_id=` | Scheme library with per-worker match |
| `GET` | `/api/schemes/{scheme_id}` | Scheme detail |
| `GET` | `/api/documents` | Document catalogue and acquisition guidance |
| `GET` | `/api/staff/overview` | Caseload counters |
| `GET` | `/api/staff/cases` | Caseload rows |
| `GET` | `/api/staff/workers/{id}` | Case drawer: application, relevant docs, notes, transcript |
| `POST` | `/api/staff/workers/{id}/documents/{doc}/verify` | Mark available |
| `POST` | `/api/staff/workers/{id}/documents/{doc}/reject` | Reject and return to missing |
| `POST` | `/api/staff/workers/{id}/notes` | Add a case note |
| `POST` | `/api/staff/workers/{id}/applications/{scheme}/advance` | Complete the current step |
| `GET` | `/api/staff/me` / `/api/staff/permissions` | Current staff principal and permission matrix |
| `GET` | `/api/staff/audit` / `/api/staff/audit/verify` | Query and verify the audit hash chain |
| `GET` | `/api/staff/data-requests` | Data-rights queue with SLA timers |
| `POST` | `/api/staff/data-requests/{id}/resolve` | Resolve a data-rights ticket |
| `GET` | `/api/staff/workers/{id}/consents` / `/decisions` | Consent summary and decision history |
| `GET` | `/api/staff/workers/{id}/export` | Privileged, audited export |
| `POST/DELETE` | `/api/staff/workers/{id}/assign` | Assign or revoke a caseworker |
| `GET` | `/api/whatsapp/webhook` | Meta verification handshake |
| `POST` | `/api/whatsapp/webhook` | Receive Cloud API messages |
| `POST` | `/api/whatsapp/simulate` | Local WhatsApp transcript simulator |
| `POST` | `/api/demo/reset` | Restore seeded demo data |
| `GET` | `/api/health` | Version, LangGraph, LLM, voice and scheme status |

Curl examples:

```bash
curl -s http://127.0.0.1:8000/api/health | python -m json.tool

curl -s -X POST http://127.0.0.1:8000/api/chat \
  -H 'Content-Type: application/json' \
  -d '{"worker_id":"ram-singh-demo","message":"हाँ, मिल गया","language":"hi"}' \
  | python -m json.tool

curl -s -H 'X-Staff-Key: demo-staff' \
  http://127.0.0.1:8000/api/staff/workers/ram-singh-demo | python -m json.tool
```

---

## WhatsApp Cloud API

1. Create a Meta WhatsApp Business app and get a phone number ID and permanent access token.
2. Set the webhook URL to `https://<your-host>/api/whatsapp/webhook` and the verify token to `WHATSAPP_VERIFY_TOKEN`.
3. Subscribe to the `messages` field.
4. Set `WHATSAPP_TOKEN` and `WHATSAPP_PHONE_NUMBER_ID`; the app then sends replies through the Graph API. Without them, the webhook returns the generated reply in **demo mode** and the simulator shows exactly what would be sent.
5. Set `WHATSAPP_APP_SECRET` to verify `X-Hub-Signature-256` on incoming webhooks. When unset (local demo), signature checking is skipped.

The webhook maps a phone number to a worker record: the first message creates a worker with that phone, later messages reuse it. The same LangGraph agent and deterministic eligibility engine serve both web and WhatsApp.

---

## Configuration

Copy [`.env.example`](.env.example) to `.env` or export variables directly. Everything has a safe demo default.

| Variable | Default | Meaning |
| --- | --- | --- |
| `DATABASE_URL` | SQLite in `data/` | SQLAlchemy URL; PostgreSQL supported |
| `SHRAMIK_DATA_DIR` | `./data` | Uploads and default SQLite location |
| `SHRAMIK_STAFF_KEY` | `demo-staff` | Staff console key |
| `STAFF_DEMO_ROLE` | `platform-admin` | Role attached to the shared demo key |
| `STAFF_SESSION_ONLY` | `false` | Reject the shared key; require a staff session |
| `AUTH_REQUIRED` | `false` | Enforce worker OTP sessions; off for the public demo |
| `OTP_*` | see `.env.example` | OTP expiry, resend cooldown, attempts and lockout |
| `COOKIE_SECURE` | `true` | Secure/HttpOnly/SameSite cookies (required on HTTPS) |
| `AUDIT_PEPPER` / `TOKEN_PEPPER` | demo values | Hash-chain and token-digest peppers; rotate before production |
| `RATE_LIMIT_ENABLED` | `true` | In-process per-IP/path rate limits |
| `MAX_JSON_BYTES` | `2097152` | Request body limit before JSON parsing |
| `CORS_ORIGINS` | `*` | Comma-separated browser origins allowed to call the split frontend |
| `RETURNING_WORKER_HOURS` | `12` | Inactivity threshold for a returning-worker recap |
| `MAX_UPLOAD_BYTES` | `10485760` | Upload limit (10 MB) |
| `VOICE_ENABLED` | `true` | Enables the browser voice controls |
| `LLM_ENABLED` | `false` | Optional extraction enrichment; never used for eligibility |
| `LLM_BASE_URL` | `https://api.openai.com/v1` | OpenAI-compatible endpoint |
| `LLM_API_KEY` / `LLM_MODEL` | empty / `gpt-4o-mini` | Optional LLM credentials/model |
| `WHATSAPP_VERIFY_TOKEN` | `shramik-demo-verify` | Meta webhook handshake token |
| `WHATSAPP_TOKEN` | empty | Graph API access token |
| `WHATSAPP_PHONE_NUMBER_ID` | empty | WhatsApp business phone number ID |
| `WHATSAPP_APP_SECRET` | empty | Enables webhook HMAC verification |
| `WHATSAPP_API_VERSION` | `v21.0` | Graph API version |
| `TESSERACT_CMD` | empty | Path to Tesseract if OCR is installed |
| `BHASHINI_*` / `OPENAI_API_KEY` | empty | Reserved for a server-side voice/OCR provider |

The app loads environment variables directly (no `.env` loader). Export them in the shell, use Compose's `env_file`, or add the values in your process manager.

---

## Security and privacy

The public demo keeps `AUTH_REQUIRED=false` so the worker switcher works without a phone. Set `AUTH_REQUIRED=true` before loading any real worker data. The security batch implements:

- **Worker auth** — six-digit OTP hashed with Argon2id, five-minute expiry, resend cooldown, per-phone and per-IP limits, six-attempt lockout, opaque 256-bit access/refresh tokens stored only as SHA-256 digests, rotating refresh tokens with reuse detection, HttpOnly/Secure/SameSite cookies, session/device list and logout-all.
- **Staff RBAC** — `viewer`, `caseworker`, `supervisor`, `org-admin` and `platform-admin` roles with a central permission matrix; caseworkers are scoped to assigned workers; every staff read of a worker writes an audit event. The shared demo key resolves to a role-bearing principal; set `STAFF_SESSION_ONLY=true` to remove it. OIDC login is not included yet.
- **Consent ledger** — append-only purpose-bound events with notice version/hash, channel, guardian details and expiry; WhatsApp delivery is blocked without `whatsapp_messaging` consent; minors require a guardian consent event.
- **Audit and provenance** — append-only audit events with a SHA-256 hash chain and verification endpoint; eligibility decisions store scheme version, engine version, input hash, per-criterion results, reason codes and request id. ORM updates/deletes of audit rows are rejected.
- **PII minimisation** — phone numbers are masked in serializers unless the viewer is supervisor/org-admin/platform-admin; a reasoned, audited reveal endpoint exists; analytics and model-training purposes stay denied unless granted.
- **Data rights** — self-service JSON export, correction with eligibility recomputation, erasure with legal-hold checks, pseudonymisation and per-request SLA tickets; staff queue and resolution API.
- **API hardening** — request ids, JSON/body-size limits, upload allowlist with magic-byte checks, image re-encoding and SHA-256, security headers, CORS and in-process rate limits.

Known limits for a real launch: OTP delivery needs a WhatsApp/SMS provider; staff OIDC/SSO, Redis-backed distributed rate limits, WAF/CAPTCHA, malware scanning, signed object URLs, PDF export, encryption-at-rest key management and the full DPDP pack are still open issues. This project does not submit government forms.

---

## Tests

```bash
.venv/bin/python -m pytest -q
```

The suite uses a throwaway SQLite database and covers:

- tri-state eligibility, unknown-never-met, percentages, ranking and Ram's 100% Sant Ravidas match;
- returning-worker recap, “received” and “not received” document paths, onboarding, language switch;
- uploads, status changes, application sync, staff auth, relevant-document filtering, verification, rejection, notes, advance and demo reset;
- WhatsApp verification, HMAC signature rejection, simulator, webhook processing and block rendering;
- SPA/static serving and public API smoke tests;
- OTP login, cross-worker 403, refresh rotation/reuse, lockout and session revocation;
- consent grant/withdraw, guardian consent, WhatsApp gating and notice versions;
- role permissions, PII masking, audited reveal/read, upload magic bytes and body limits;
- audit hash-chain tamper detection and append-only ORM guards;
- export, correction, erasure, legal hold and staff data-request resolution;
- Alembic adoption of a legacy demo database without data loss and a fail-fast check for an unmanaged schema.

Latest run: **49 passed**.

---

## Project layout

```text
backend/
  agent/            LangGraph graph, Hindi/Hinglish understanding, copy, optional LLM
  routers/          auth, chat, workers, schemes, staff, consent, data rights, WhatsApp, demo
  services/         eligibility, documents, applications, memory, schemes, seed, OCR,
                    auth, staff_auth, consent, audit, provenance, data_rights, uploads
  middleware.py     request ids, body limits, security headers, rate limits, staff audit
  main.py           FastAPI app, lifespan revision check, static/SPA serving
schemes/            six versioned scheme JSONs + documents.json
alembic/            migration environment and baseline schema
frontend/           React + Vite source: components, context, styles, fonts
static/             production build emitted by Vite and served by FastAPI
tests/              pytest suite
data/               SQLite database and uploads (created at runtime)
```

---

## Design and safety choices

- **No hallucinated eligibility.** Explanation text is generated from rule results and scheme JSON; the LLM cannot override a criterion.
- **Explicit uncertainty.** Missing information produces a visible “जानकारी बाकी” / “Unknown” state and a targeted follow-up question.
- **Human verification.** Worker-reported or uploaded documents stay `reported`/`pending_verification` until staff verify them.
- **Honest boundaries.** The UI states that eligibility is preliminary and the assistant does not submit government forms. Scheme source links and last-verified dates are shown.
- **Synthetic data.** Seeded workers and caseload are fictional; no real beneficiary data is included.
- **Privacy-aware demo storage.** SQLite and uploads stay local by default; no analytics or third-party calls unless an optional provider is configured.
- **Accessibility.** Large tap targets, keyboard-focusable controls, mobile bottom navigation, reduced-motion support, and bundled Devanagari fonts.

---

## Known limitations / next steps

- Scheme rules and amounts need periodic review against UPLMIS/UPBOCW circulars; `last_verified` is deliberately visible.
- Applications are tracked locally; there is no government portal integration or automated submission.
- Staff authentication is a single shared demo key, not SSO/RBAC. Production needs individual accounts, audit logs and encryption at rest.
- WhatsApp processing is synchronous in the webhook; production should use a queue and idempotency store for message IDs.
- OCR is optional and best-effort; document authenticity is never inferred from OCR text.
- Voice uses the browser's Web Speech API, so availability and Hindi quality vary by browser/OS. Bhashini hooks are reserved but not wired.
- SQLAlchemy `create_all` is used for the demo; production should use Alembic migrations.
- No rate limiting, CSRF hardening or multi-tenant isolation yet.

---

## Credits

Built as a working prototype for the Shramik Saathi AI brief. Scheme information is attributed to the sources stored in [`schemes/`](schemes/); fonts are Noto Sans Devanagari (SIL Open Font License) bundled under `frontend/src/assets/fonts/`.
