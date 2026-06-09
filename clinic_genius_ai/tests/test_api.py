"""
End-to-end API tests using FastAPI TestClient with an in-memory SQLite DB.
"""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

import config as cfg
import database as db_module
from database import Base, get_db
from main import app


# Force a fresh in-memory DB for the test session
test_engine = create_engine(
    "sqlite:///:memory:",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestSession = sessionmaker(bind=test_engine, autocommit=False, autoflush=False)


def override_get_db():
    db = TestSession()
    try:
        yield db
    finally:
        db.close()


app.dependency_overrides[get_db] = override_get_db


@pytest.fixture(autouse=True)
def setup_db():
    Base.metadata.create_all(bind=test_engine)
    yield
    Base.metadata.drop_all(bind=test_engine)


@pytest.fixture
def client():
    return TestClient(app)


def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "healthy"


def test_root(client):
    r = client.get("/")
    assert r.status_code == 200
    assert r.json()["name"] == "Clinic Genius AI"


def test_create_practice(client):
    payload = {"name": "Acme Health", "contact_email": "ops@acme.health", "country": "GB"}
    r = client.post("/api/v1/practices/", json=payload)
    assert r.status_code == 201
    assert r.json()["name"] == "Acme Health"


def test_list_practices(client):
    client.post("/api/v1/practices/", json={"name": "P1", "contact_email": "a@a.com"})
    client.post("/api/v1/practices/", json={"name": "P2", "contact_email": "b@b.com"})
    r = client.get("/api/v1/practices/")
    assert r.status_code == 200
    assert len(r.json()) >= 2


def test_create_patient_minimal_data(client):
    practice = client.post("/api/v1/practices/", json={"name": "P", "contact_email": "a@a.com"}).json()
    r = client.post("/api/v1/patients/", json={
        "practice_id": practice["id"],
        "external_ref": "EXT-1",
        "phone_e164": "+447700900000",
    })
    assert r.status_code == 201
    body = r.json()
    assert body["external_ref"] == "EXT-1"
    assert body["has_health_consent"] is False


def test_consent_lifecycle(client):
    practice = client.post("/api/v1/practices/", json={"name": "P", "contact_email": "a@a.com"}).json()
    patient = client.post("/api/v1/patients/", json={
        "practice_id": practice["id"],
        "external_ref": "EXT-1",
        "phone_e164": "+447700900000",
    }).json()
    # Record consent
    r = client.post("/api/v1/consents/", json={
        "patient_id": patient["id"],
        "purpose": "voice_agent_calling",
        "lawful_basis": "consent",
        "granted": True,
        "method": "verbal_via_agent",
    })
    assert r.status_code == 201
    consent_id = r.json()["id"]
    # Withdraw
    r = client.post("/api/v1/consents/withdraw", json={"consent_id": consent_id})
    assert r.status_code == 200
    assert r.json()["granted"] is False


def test_audit_run_uses_fallback(client):
    practice = client.post("/api/v1/practices/", json={"name": "P", "contact_email": "a@a.com"}).json()
    r = client.post("/api/v1/audits/run", json={
        "practice_id": practice["id"],
        "title": "Q2 audit",
        "scope": "appointments",
        "practice_size": 6,
        "monthly_calls": 1000,
        "avg_call_duration_min": 3.0,
        "missed_call_rate_pct": 20.0,
        "no_show_rate_pct": 10.0,
        "average_consultation_gbp": 150.0,
        "systems_in_use": ["PMS", "phone", "email"],
        "current_pain_points": ["long hold times"],
    })
    assert r.status_code == 201
    body = r.json()
    assert body["money_lost_gbp_per_month"] > 0
    assert len(body["findings"]) >= 1


def test_vapi_webhook_call_lifecycle(client):
    # Simulate call-started
    r = client.post("/api/v1/webhooks/vapi", json={
        "message": {
            "type": "call-started",
            "call": {"id": "vc-100", "assistantId": "asst-1", "customer": {"number": "+447700900000"}},
        }
    })
    assert r.status_code == 200
    # And call-ended
    r = client.post("/api/v1/webhooks/vapi", json={
        "message": {
            "type": "call-ended",
            "call": {"id": "vc-100", "durationMs": 120000, "endedReason": "customer-ended-call",
                     "recordingUrl": "s3://x", "analysis": {"summary": "ok", "structuredData": {"outcome": "resolved"}}},
        }
    })
    assert r.status_code == 200
    # List calls
    r = client.get("/api/v1/calls/")
    assert r.status_code == 200
    assert any(c["vapi_call_id"] == "vc-100" for c in r.json())


def test_recommend_tts(client):
    r = client.get("/api/v1/agents/recommend/tts?use_case=premium_patient_facing")
    assert r.status_code == 200
    assert r.json()["provider"] == "elevenlabs"
