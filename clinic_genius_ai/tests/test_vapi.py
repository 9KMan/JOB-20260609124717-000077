"""
Tests for the VAPI webhook handler.
"""
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
import json
import hmac
import hashlib

import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

import config as cfg
from database import Base
from models import CallSession, Practice, AgentConfig
from services.vapi import verify_webhook_signature, handle_webhook


@pytest.fixture
def db():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    yield session
    session.close()


@pytest.fixture
def practice(db):
    p = Practice(name="P", contact_email="p@p.com")
    db.add(p); db.commit(); db.refresh(p)
    return p


def test_webhook_signature_valid(monkeypatch):
    monkeypatch.setattr(cfg.settings, "vapi_webhook_secret", "secret123")
    body = b'{"event":"call-started"}'
    sig = hmac.new(b"secret123", body, hashlib.sha256).hexdigest()
    assert verify_webhook_signature(body, sig) is True
    assert verify_webhook_signature(body, "bad-sig") is False


def test_call_started_creates_session(db, practice):
    event = {
        "message": {
            "type": "call-started",
            "call": {
                "id": "vapi-call-001",
                "assistantId": "asst-1",
                "customer": {"number": "+447700900111"},
            }
        }
    }
    handle_webhook(db, event)
    s = db.query(CallSession).filter(CallSession.vapi_call_id == "vapi-call-001").first()
    assert s is not None
    assert s.status == "in-progress"
    assert s.caller_number == "+447700900111"
    assert s.direction == "inbound"


def test_call_ended_updates_session(db, practice):
    # Start a session first
    handle_webhook(db, {"message": {"type": "call-started",
                                    "call": {"id": "vapi-call-002", "assistantId": "asst-2",
                                             "customer": {"number": "+447700900222"}}}})
    # End it
    handle_webhook(db, {"message": {
        "type": "call-ended",
        "call": {"id": "vapi-call-002", "durationMs": 95000, "endedReason": "customer-ended-call",
                 "recordingUrl": "s3://x/y.mp3", "analysis": {"summary": "booked", "structuredData": {"outcome": "appointment_booked"}}},
        "transcript": "Hi I'd like to book an appointment",
    }})
    s = db.query(CallSession).filter(CallSession.vapi_call_id == "vapi-call-002").first()
    assert s.status == "ended"
    assert s.duration_seconds == 95
    assert s.outcome == "appointment_booked"
    assert s.recording_url_s3 == "s3://x/y.mp3"
    assert "appointment" in s.transcript_enc


def test_function_call_writes_audit_log(db, practice):
    handle_webhook(db, {"message": {"type": "call-started",
                                    "call": {"id": "vapi-call-003", "assistantId": "asst-3",
                                             "customer": {"number": "+447700900333"}}}})
    handle_webhook(db, {"message": {
        "type": "function-call",
        "call": {"id": "vapi-call-003"},
        "functionCall": {"name": "book_appointment", "parameters": {"slot": "tomorrow 10am"}},
    }})
    from models import AuditLog
    logs = db.query(AuditLog).filter(AuditLog.action == "function_call:book_appointment").all()
    assert len(logs) == 1
    assert logs[0].actor == "agent:vapi"
    assert logs[0].lawful_basis is None  # function call log has no basis attached
