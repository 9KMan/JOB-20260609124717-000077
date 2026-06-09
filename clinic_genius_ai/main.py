"""
Clinic Genius AI — FastAPI application entry point.

Architecture:
- /api/v1/practices, /patients, /consents, /calls, /audits, /agents
- /api/v1/webhooks/vapi — VAPI event receiver
- /api/v1/auth — staff login (JWT)
- /dashboard — minimal HTML UI for non-technical stakeholders
- /health, /ready, /metrics — ops
"""
import logging
from contextlib import asynccontextmanager
from datetime import datetime
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from sqlalchemy import text

from config import settings
from database import init_db, engine
from api import practices, patients, consents, calls, audits, agents, webhooks, auth

logging.basicConfig(level=settings.log_level, format="%(asctime)s %(levelname)s %(name)s :: %(message)s")
logger = logging.getLogger("clinic_genius")


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Starting %s v%s (env=%s)", settings.app_name, settings.app_version, settings.environment)
    try:
        init_db()
        logger.info("Database tables ensured")
    except Exception as exc:
        logger.warning("Database init deferred: %s", exc)
    yield
    logger.info("Shutting down %s", settings.app_name)


app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    description=(
        "Clinic Genius AI — voice agent orchestration platform for UK private healthcare. "
        "Built on VAPI, ElevenLabs/PlayHT, Deepgram, OpenAI, and AWS. "
        "Designed for UK GDPR compliance (data minimisation, explicit consent, audit)."
    ),
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Routers
app.include_router(practices.router, prefix=settings.api_prefix)
app.include_router(patients.router, prefix=settings.api_prefix)
app.include_router(consents.router, prefix=settings.api_prefix)
app.include_router(calls.router, prefix=settings.api_prefix)
app.include_router(audits.router, prefix=settings.api_prefix)
app.include_router(agents.router, prefix=settings.api_prefix)
app.include_router(webhooks.router, prefix=settings.api_prefix)
app.include_router(auth.router, prefix=settings.api_prefix)

# Static / dashboard
app.mount("/static", StaticFiles(directory="static"), name="static")


@app.get("/", tags=["root"], include_in_schema=False)
def root():
    return {
        "name": settings.app_name,
        "version": settings.app_version,
        "tagline": "Voice AI for UK private healthcare",
        "docs": "/docs",
        "dashboard": "/dashboard",
        "health": "/health",
    }


@app.get("/health", tags=["ops"])
def health():
    return {"status": "healthy", "service": settings.app_name, "version": settings.app_version,
            "timestamp": datetime.utcnow().isoformat()}


@app.get("/ready", tags=["ops"])
def ready():
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return {"status": "ready"}
    except Exception as exc:
        return {"status": "degraded", "error": str(exc)}


@app.get("/dashboard", include_in_schema=False)
def dashboard():
    return FileResponse("static/dashboard.html")


@app.get("/dashboard/login", include_in_schema=False)
def dashboard_login():
    return FileResponse("static/login.html")
