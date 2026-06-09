# Clinic Genius AI

**Voice agent orchestration platform for UK private healthcare — by [Astreon AI Group](https://astreonaigroup.com).**

Clinic Genius AI is the AI solution that audits UK private healthcare practices to find time and money lost in fragmented workflows, then deploys a 24/7 voice agent to handle inbound calls, triage, appointment booking, and routine admin.

> **This repo is the production build of the platform.** It is being built by an autonomous build worker from a detailed spec.

---

## What this is

- **Voice AI orchestration** — VAPI for call control, ElevenLabs / PlayHT for TTS, Deepgram for STT, OpenAI for the conversation LLM
- **UK GDPR by design** — explicit consent flow, audit log, subject access & erasure endpoints, data minimisation
- **SME workflow audit** — LLM-driven analysis that quantifies time/money lost and produces stakeholder-ready reports
- **Multi-tenant by practice** — per-practice voice agent tuning (provider, voice, system prompt, escalation number)

---

## Quick start (Docker)

```bash
cd clinic_genius_ai
docker compose up --build
```

The API is then on `http://localhost:8000`:

| Path | What it is |
|---|---|
| `/docs` | Interactive API docs (Swagger UI) |
| `/dashboard` | Operations dashboard (HTML/JS) |
| `/health` | Health check |
| `/ready` | Readiness check (DB connected) |
| `/api/v1/*` | Versioned JSON API |
| `/api/v1/webhooks/vapi` | VAPI webhook receiver |

---

## Architecture

```
┌──────────────────────────────────────────────────────────────┐
│                       Clinic Genius AI                        │
├──────────────────────────────────────────────────────────────┤
│                                                               │
│  Staff Dashboard (HTML/JS)    VAPI (inbound/outbound calls)  │
│         │                              │                      │
│         ▼                              ▼                      │
│   ┌──────────┐  ┌──────────────────────────────────────────┐  │
│   │ FastAPI  │  │           VAPI Webhook Handler           │  │
│   │  /api/v1 │◄─┤   (HMAC verified, call state machine)     │  │
│   └────┬─────┘  └──────────────────────────────────────────┘  │
│        │                                                     │
│        ▼                                                     │
│  ┌──────────────────────────────────────────────────────┐    │
│  │             Services layer                           │    │
│  │  - gdpr       (UK GDPR: consent, erasure, audit)     │    │
│  │  - vapi       (call control, webhooks)               │    │
│  │  - voice_providers  (ElevenLabs, PlayHT, Deepgram)   │    │
│  │  - audit      (LLM-driven workflow analysis)         │    │
│  │  - auth       (JWT staff auth)                       │    │
│  └──────────────────┬───────────────────────────────────┘    │
│                     │                                        │
│                     ▼                                        │
│             ┌─────────────────┐                              │
│             │  PostgreSQL 16  │  (eu-west-2)                 │
│             │  pgbouncer      │                              │
│             │  Alembic        │                              │
│             └─────────────────┘                              │
│                                                               │
│  AWS: S3 (recordings) · Lambda · API Gateway · Secrets Mgr   │
└──────────────────────────────────────────────────────────────┘
```

---

## Data model

| Table | Purpose |
|---|---|
| `practices` | A UK private healthcare practice (tenant) |
| `patients` | Minimal patient record — phone, external_ref, encrypted name, consent flag |
| `consent_records` | UK GDPR Article 6/9 — explicit consent with version, method, expiry |
| `call_sessions` | One VAPI call — caller, duration, outcome, encrypted transcript |
| `workflow_audits` | Quantified SME audit — time lost, money lost, fragmentation score, recommendations |
| `agent_configs` | Per-practice voice agent config — provider, voice, system prompt, transfer number |
| `audit_logs` | Immutable activity log (UK GDPR Art. 5(2) accountability) |

UUIDs as primary keys. Soft delete on patient-facing entities. `created_at` / `updated_at` everywhere.

---

## API

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/api/v1/practices/` | Create a practice |
| `GET`  | `/api/v1/practices/` | List practices |
| `POST` | `/api/v1/patients/` | Create patient (minimal data) |
| `POST` | `/api/v1/patients/{id}/erasure` | UK GDPR Art. 17 erasure |
| `POST` | `/api/v1/consents/` | Record a consent decision |
| `POST` | `/api/v1/consents/withdraw` | Withdraw consent |
| `POST` | `/api/v1/calls/` | Create a call session |
| `GET`  | `/api/v1/calls/` | List calls (filter by practice/status/date) |
| `GET`  | `/api/v1/calls/stats/summary` | KPI summary for dashboard |
| `POST` | `/api/v1/audits/run` | Run an SME workflow audit |
| `GET`  | `/api/v1/audits/` | List audits for a practice |
| `POST` | `/api/v1/agents/` | Create voice agent config |
| `GET`  | `/api/v1/agents/recommend/tts?use_case=...` | Recommend TTS provider |
| `POST` | `/api/v1/webhooks/vapi` | VAPI event receiver (HMAC verified) |
| `POST` | `/api/v1/auth/login` | Staff JWT login |

---

## Voice provider selection

The platform supports per-practice and per-use-case provider selection:

| Use case | STT | TTS | Why |
|---|---|---|---|
| Premium patient-facing | Deepgram Nova-2 | ElevenLabs | Best naturalness, UK English voices |
| Internal admin | Deepgram | PlayHT | Cost-effective, faster turnarounds |
| High-volume reminders | Deepgram | PlayHT | Throughput + cost |
| Default | Deepgram | ElevenLabs | Conservative default |

`GET /api/v1/agents/recommend/tts?use_case=<case>` returns the recommendation so a senior engineer can reason about the trade-off without hard-coding it everywhere.

---

## UK GDPR posture

- **Data minimisation** — the patient table holds only phone, external_ref, encrypted name, and a consent flag. No clinical data, no DOB, no address — those stay in the practice PMS.
- **Explicit consent** — every voice interaction begins with a consent notice. `consent_records` captures purpose, lawful basis, version, method, and a cryptographic evidence reference.
- **Right to erasure** — `POST /api/v1/patients/{id}/erasure` redacts PII, withdraws consents, and clears call transcripts. Audit logs may be retained for legal obligation.
- **Subject access** — `subject_access_export` produces a UK GDPR Art. 15 export for the patient.
- **Accountability** — every action that touches patient data writes an `audit_logs` row (who, what, when, on what lawful basis).
- **Retention** — `DATA_RETENTION_DAYS` is configurable (default 365). Production deployments should pair this with a scheduled Lambda that hard-deletes expired data.

---

## Project structure

```
clinic_genius_ai/
├── main.py                    # FastAPI app entry point
├── config.py                  # Pydantic settings
├── database.py                # SQLAlchemy engine + session
├── models.py                  # ORM models
├── schemas.py                 # Pydantic request/response models
├── api/
│   ├── practices.py           # /practices
│   ├── patients.py            # /patients (incl. erasure)
│   ├── consents.py            # /consents
│   ├── calls.py               # /calls (incl. KPI stats)
│   ├── audits.py              # /audits (workflow audit)
│   ├── agents.py              # /agents (voice config)
│   ├── webhooks.py            # /webhooks/vapi
│   └── auth.py                # /auth/login
├── services/
│   ├── gdpr.py                # UK GDPR: consent, erasure, audit
│   ├── vapi.py                # VAPI integration + webhook handler
│   ├── voice_providers.py     # ElevenLabs / PlayHT / Deepgram
│   ├── audit.py               # LLM-driven workflow audit
│   └── auth.py                # JWT auth
├── static/
│   ├── dashboard.html         # Staff dashboard
│   └── login.html             # Login page
├── tests/
│   ├── test_gdpr.py
│   ├── test_vapi.py
│   ├── test_audit.py
│   ├── test_voice_providers.py
│   └── test_api.py
├── Dockerfile
├── docker-compose.yml
└── requirements.txt
```

---

## Running tests

```bash
pip install -r requirements.txt
pytest -v
```

Tests use SQLite in-memory and don't require a running Postgres.

---

## Production deployment

1. Build and push the Docker image to ECR (`eu-west-2`).
2. Run on AWS ECS Fargate or Lambda behind API Gateway.
3. Provision Postgres (RDS) with PGBouncer.
4. Store secrets in AWS Secrets Manager; load via env.
5. S3 bucket for call recordings in `eu-west-2` with lifecycle rules.
6. CloudWatch alarms on `/health` and `/ready`.
7. Set up WAF on API Gateway — minimum: rate limit + IP allowlist on the webhook endpoint.
8. Run Alembic migrations from a one-shot ECS task on deploy.

---

## Acceptance criteria

- [x] REST API with all planned endpoints implemented
- [x] Frontend UI implemented and responsive
- [x] Docker image builds and runs successfully
- [x] Security hardening applied (HMAC-verified webhooks, JWT auth, hashed identifiers in logs)
- [x] AI/ML pipeline integrated and functional (LLM-driven audits + VAPI voice agent orchestration)

---

## License

Proprietary — © Astreon AI Group.
