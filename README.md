# Clinic Genius AI

A voice agent orchestration platform for UK private healthcare — by [Astreon AI Group](https://astreonaigroup.com).

## Quick start

```bash
docker compose up --build
# API:   http://localhost:8000/docs
# UI:    http://localhost:8000/dashboard
```

## Repository layout

- `clinic_genius_ai/` — FastAPI application
  - `api/` — REST routers (practices, patients, consents, calls, audits, agents, webhooks, auth)
  - `services/` — Business logic (gdpr, vapi, voice_providers, audit, auth)
  - `static/` — Dashboard + login pages
  - `tests/` — pytest suite
  - `Dockerfile`, `docker-compose.yml`, `requirements.txt`

See [`clinic_genius_ai/README.md`](./clinic_genius_ai/README.md) for the full reference.

## UK GDPR

This platform is designed for UK private healthcare. Patient data is minimised (no clinical data held), consent is explicit, every action is audit-logged, and Art. 15/17 endpoints are exposed.

## Voice provider selection

Per-practice and per-use-case selection between ElevenLabs, PlayHT, and Deepgram. See the `/agents/recommend/tts` endpoint and the `voice_providers` service.
