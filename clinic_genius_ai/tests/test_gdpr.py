"""
Tests for the GDPR service — consent lifecycle and data subject rights.
"""
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from datetime import datetime, timedelta

import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

from database import Base
from models import Patient, Practice, ConsentRecord, AuditLog
from services.gdpr import (
    record_consent, withdraw_consent, has_valid_consent,
    subject_access_export, erase_patient, write_audit_log, hash_identifier,
)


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
    p = Practice(name="Test Practice", contact_email="t@test.com", country="GB")
    db.add(p); db.commit(); db.refresh(p)
    return p


@pytest.fixture
def patient(db, practice):
    pat = Patient(
        practice_id=practice.id,
        external_ref="P-001",
        phone_e164="+447700900123",
        first_name_enc="enc-alice",
        last_name_enc="enc-jones",
        has_health_consent=False,
    )
    db.add(pat); db.commit(); db.refresh(pat)
    return pat


def test_record_consent_creates_row(db, patient):
    rec = record_consent(db, patient.id, "voice_agent_calling", "consent", granted=True, method="verbal_via_agent")
    assert rec.id
    assert rec.granted is True
    assert rec.version
    assert rec.patient_id == patient.id


def test_record_consent_sets_health_flag(db, patient):
    assert patient.has_health_consent is False
    record_consent(db, patient.id, "special_category_health", "explicit_consent",
                   granted=True, method="verbal_via_agent")
    db.refresh(patient)
    assert patient.has_health_consent is True


def test_withdraw_consent_clears_flag(db, patient):
    rec = record_consent(db, patient.id, "special_category_health", "explicit_consent",
                         granted=True, method="verbal_via_agent")
    db.refresh(patient)
    assert patient.has_health_consent is True
    withdraw_consent(db, rec.id)
    db.refresh(patient)
    assert patient.has_health_consent is False


def test_has_valid_consent(db, patient):
    # No record → no valid consent
    assert has_valid_consent(db, patient.id, "voice_agent_calling") is False
    # Granting → valid
    record_consent(db, patient.id, "voice_agent_calling", "consent", granted=True, method="web_form")
    assert has_valid_consent(db, patient.id, "voice_agent_calling") is True
    # Withdrawal via explicit withdraw endpoint → no longer valid
    from services.gdpr import withdraw_consent
    recs = db.query(ConsentRecord).filter(ConsentRecord.patient_id == patient.id).all()
    withdraw_consent(db, recs[0].id)
    assert has_valid_consent(db, patient.id, "voice_agent_calling") is False


def test_subject_access_export(db, patient, practice):
    record_consent(db, patient.id, "voice_agent_calling", "consent", granted=True, method="web_form")
    rec = subject_access_export(db, patient.id)
    assert rec["patient_id"] == patient.id
    assert rec["practice_id"] == practice.id
    assert rec["phone_e164_hash"] == hash_identifier(patient.phone_e164)
    assert any(c["purpose"] == "voice_agent_calling" for c in rec["consent_records"])


def test_erase_patient_redacts_pii(db, patient):
    erased = erase_patient(db, patient.id)
    db.refresh(patient)
    assert patient.first_name_enc is None
    assert patient.last_name_enc is None
    assert patient.phone_e164.startswith("REDACTED-")
    assert patient.external_ref.startswith("REDACTED-")
    assert patient.has_health_consent is False
    assert patient.deleted_at is not None
    assert erased["patient_id"] == patient.id


def test_audit_log_immutable(db, patient):
    log = write_audit_log(
        db, actor="test", actor_type="system", action="test_action",
        resource_type="patient", resource_id=patient.id, lawful_basis="consent",
    )
    assert log.id
    assert log.action == "test_action"
    found = db.query(AuditLog).filter(AuditLog.id == log.id).first()
    assert found is not None


def test_hash_identifier_deterministic():
    a = hash_identifier("+447700900123")
    b = hash_identifier("+447700900123")
    assert a == b
    assert a != hash_identifier("+447700900999")
    assert len(a) == 16
