"""
Consent management endpoints.

The lifecycle:
1. Patient calls the practice
2. VAPI voice agent reads the consent notice (purpose, lawful basis, retention)
3. Patient verbally agrees or refuses
4. Agent calls POST /consents to record the decision
5. /consents/{id}/withdraw is exposed for any time the patient changes their mind
"""
from typing import List
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from database import get_db
from schemas import ConsentCreate, ConsentResponse, ConsentWithdraw
from services.gdpr import record_consent, withdraw_consent, write_audit_log

router = APIRouter(prefix="/consents", tags=["consents"])


@router.post("/", response_model=ConsentResponse, status_code=status.HTTP_201_CREATED)
def create_consent(payload: ConsentCreate, db: Session = Depends(get_db)):
    record = record_consent(
        db,
        patient_id=payload.patient_id,
        purpose=payload.purpose,
        lawful_basis=payload.lawful_basis,
        granted=payload.granted,
        method=payload.method,
        evidence_ref=payload.evidence_ref,
    )
    write_audit_log(
        db,
        actor="agent:vapi",
        actor_type="agent",
        action="consent_recorded",
        resource_type="consent",
        resource_id=record.id,
        lawful_basis=payload.lawful_basis,
        metadata={"purpose": payload.purpose, "granted": payload.granted},
    )
    return record


@router.post("/withdraw", response_model=ConsentResponse)
def withdraw(payload: ConsentWithdraw, db: Session = Depends(get_db)):
    try:
        record = withdraw_consent(db, payload.consent_id, reason=payload.reason)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    write_audit_log(
        db,
        actor="api",
        actor_type="user",
        action="consent_withdrawn",
        resource_type="consent",
        resource_id=record.id,
        lawful_basis=record.lawful_basis,
        metadata={"reason": payload.reason},
    )
    return record


@router.get("/patient/{patient_id}", response_model=List[ConsentResponse])
def list_for_patient(patient_id: str, db: Session = Depends(get_db)):
    from models import ConsentRecord
    return (
        db.query(ConsentRecord)
        .filter(ConsentRecord.patient_id == patient_id)
        .order_by(ConsentRecord.created_at.desc())
        .all()
    )
