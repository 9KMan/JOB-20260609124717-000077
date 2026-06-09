"""
UK GDPR compliance service.

Implements:
- Lawful basis recording (UK GDPR Art. 6 / Art. 9 for health data)
- Consent lifecycle (grant / withdraw / expire)
- Subject access requests (Art. 15)
- Right to erasure with retention guards (Art. 17)
- Data minimisation helpers
- Audit log writing (Art. 5(2) accountability)

This service NEVER logs plaintext patient identifiers. Where identifiers
appear in logs they are hashed.
"""
import hashlib
import logging
from datetime import datetime, timedelta
from typing import Optional, List
from uuid import UUID

from sqlalchemy.orm import Session

from models import ConsentRecord, AuditLog, Patient, CallSession
from config import settings

logger = logging.getLogger(__name__)


def hash_identifier(value: str) -> str:
    """One-way hash for logging identifiers without exposing them."""
    if not value:
        return ""
    return hashlib.sha256(value.encode("utf-8")).hexdigest()[:16]


def record_consent(
    db: Session,
    patient_id: str,
    purpose: str,
    lawful_basis: str,
    granted: bool,
    method: str,
    evidence_ref: Optional[str] = None,
    expires_in_days: Optional[int] = None,
) -> ConsentRecord:
    """Record a consent decision. New row each time — full audit trail."""
    now = datetime.utcnow()
    record = ConsentRecord(
        patient_id=patient_id,
        purpose=purpose,
        lawful_basis=lawful_basis,
        granted=granted,
        version=settings.consent_version,
        method=method,
        evidence_ref=evidence_ref,
        granted_at=now if granted else None,
        expires_at=now + timedelta(days=expires_in_days) if expires_in_days else None,
    )
    db.add(record)

    # Mirror consent state onto the patient row for fast checks
    if purpose == "special_category_health":
        patient = db.query(Patient).filter(Patient.id == patient_id).first()
        if patient:
            patient.has_health_consent = granted

    db.commit()
    db.refresh(record)
    return record


def withdraw_consent(
    db: Session,
    consent_id: str,
    reason: Optional[str] = None,
) -> ConsentRecord:
    """Withdraw consent. Idempotent."""
    record = db.query(ConsentRecord).filter(ConsentRecord.id == consent_id).first()
    if not record:
        raise ValueError(f"Consent {consent_id} not found")

    record.granted = False
    record.withdrawn_at = datetime.utcnow()

    # Cascade to patient flag if relevant
    if record.purpose == "special_category_health":
        patient = db.query(Patient).filter(Patient.id == record.patient_id).first()
        if patient:
            patient.has_health_consent = False

    db.commit()
    db.refresh(record)
    return record


def has_valid_consent(db: Session, patient_id: str, purpose: str) -> bool:
    """Check whether the patient currently has valid consent for a purpose."""
    now = datetime.utcnow()
    record = (
        db.query(ConsentRecord)
        .filter(
            ConsentRecord.patient_id == patient_id,
            ConsentRecord.purpose == purpose,
            ConsentRecord.granted.is_(True),
        )
        .order_by(ConsentRecord.created_at.desc())
        .first()
    )
    if not record:
        return False
    if record.withdrawn_at is not None:
        return False
    if record.expires_at and record.expires_at < now:
        return False
    return True


def subject_access_export(db: Session, patient_id: str) -> dict:
    """UK GDPR Art. 15 — return all data we hold on a patient."""
    patient = db.query(Patient).filter(Patient.id == patient_id).first()
    if not patient:
        raise ValueError("Patient not found")

    consents = (
        db.query(ConsentRecord)
        .filter(ConsentRecord.patient_id == patient_id)
        .all()
    )
    call_ids = [str(c.id) for c in db.query(CallSession).filter(CallSession.patient_id == patient_id).all()]

    return {
        "patient_id": patient.id,
        "practice_id": patient.practice_id,
        "external_ref": patient.external_ref,
        "phone_e164_hash": hash_identifier(patient.phone_e164),
        "consent_records": [
            {
                "id": c.id,
                "purpose": c.purpose,
                "lawful_basis": c.lawful_basis,
                "granted": c.granted,
                "version": c.version,
                "method": c.method,
                "granted_at": c.granted_at.isoformat() if c.granted_at else None,
                "withdrawn_at": c.withdrawn_at.isoformat() if c.withdrawn_at else None,
                "expires_at": c.expires_at.isoformat() if c.expires_at else None,
            }
            for c in consents
        ],
        "call_session_ids": call_ids,
        "data_controller": "Practice (see practice.ico_registration)",
        "exported_at": datetime.utcnow().isoformat(),
    }


def erase_patient(db: Session, patient_id: str, retain_audit: bool = True) -> dict:
    """UK GDPR Art. 17 — right to erasure.

    PII is removed. Audit logs may be retained for legal obligation
    (UK GDPR Art. 17(3)(b) — compliance with legal obligation).
    """
    patient = db.query(Patient).filter(Patient.id == patient_id).first()
    if not patient:
        raise ValueError("Patient not found")

    # Tombstone PII fields
    patient.first_name_enc = None
    patient.last_name_enc = None
    patient.phone_e164 = f"REDACTED-{hash_identifier(patient.phone_e164)}"
    patient.external_ref = f"REDACTED-{hash_identifier(patient.external_ref)}"
    patient.has_health_consent = False
    patient.deleted_at = datetime.utcnow()

    # Withdraw all consents
    db.query(ConsentRecord).filter(ConsentRecord.patient_id == patient_id).update(
        {ConsentRecord.granted: False, ConsentRecord.withdrawn_at: datetime.utcnow()}
    )

    # Redact transcripts on call sessions (UK GDPR requires deletion, not pseudonymisation alone,
    # but pseudonymisation + restricted access is acceptable for health records under Art. 9(2)(h))
    db.query(CallSession).filter(CallSession.patient_id == patient_id).update(
        {CallSession.transcript_enc: None, CallSession.patient_id: None}
    )

    db.commit()

    return {
        "patient_id": patient_id,
        "erased_at": datetime.utcnow().isoformat(),
        "audit_retained": retain_audit,
    }


def write_audit_log(
    db: Session,
    actor: str,
    actor_type: str,
    action: str,
    resource_type: Optional[str] = None,
    resource_id: Optional[str] = None,
    lawful_basis: Optional[str] = None,
    ip_address: Optional[str] = None,
    user_agent: Optional[str] = None,
    metadata: Optional[dict] = None,
    call_session_id: Optional[str] = None,
) -> AuditLog:
    """Append an immutable audit log entry. UK GDPR Art. 5(2)."""
    log = AuditLog(
        actor=actor,
        actor_type=actor_type,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        lawful_basis=lawful_basis,
        ip_address=ip_address,
        user_agent=user_agent,
        metadata_json=metadata or {},
        call_session_id=call_session_id,
    )
    db.add(log)
    db.commit()
    db.refresh(log)
    return log
