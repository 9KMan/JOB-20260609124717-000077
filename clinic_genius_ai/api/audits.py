"""
SME workflow audit endpoints.

The audit is the engagement entry point for Astreon AI Group:
a structured report showing where time and money leak out of the
practice's existing workflows. This is what gets presented to
non-technical stakeholders (practice managers, owners, clinicians).
"""
from typing import List
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from pydantic import BaseModel

from database import get_db
from models import WorkflowAudit, Practice
from schemas import WorkflowAuditCreate, WorkflowAuditResponse
from services.audit import run_audit_with_llm, AuditInput
from services.gdpr import write_audit_log

router = APIRouter(prefix="/audits", tags=["audits"])


class AuditRunRequest(BaseModel):
    practice_id: str
    title: str
    scope: str
    practice_size: int
    monthly_calls: int
    avg_call_duration_min: float
    missed_call_rate_pct: float
    no_show_rate_pct: float
    average_consultation_gbp: float
    systems_in_use: List[str]
    current_pain_points: List[str] = []


@router.post("/run", response_model=WorkflowAuditResponse, status_code=status.HTTP_201_CREATED)
async def run_audit(payload: AuditRunRequest, db: Session = Depends(get_db)):
    """Run a workflow audit using LLM analysis + persist the result."""
    practice = db.query(Practice).filter(Practice.id == payload.practice_id).first()
    if not practice:
        raise HTTPException(status_code=404, detail="Practice not found")

    audit_in = AuditInput(
        practice_size=payload.practice_size,
        monthly_calls=payload.monthly_calls,
        avg_call_duration_min=payload.avg_call_duration_min,
        missed_call_rate_pct=payload.missed_call_rate_pct,
        no_show_rate_pct=payload.no_show_rate_pct,
        average_consultation_gbp=payload.average_consultation_gbp,
        systems_in_use=payload.systems_in_use,
        current_pain_points=payload.current_pain_points,
        scope=payload.scope,
    )
    result = await run_audit_with_llm(audit_in)

    audit = WorkflowAudit(
        practice_id=payload.practice_id,
        title=payload.title,
        scope=payload.scope,
        summary=result.get("summary", ""),
        findings=result.get("findings", []),
        recommendations=result.get("recommendations", []),
        stakeholders=result.get("stakeholders", []),
        fragmentation_score=result.get("fragmentation_score"),
        confidence=result.get("confidence"),
        time_lost_hours_per_week=result.get("time_lost_hours_per_week", 0.0),
        money_lost_gbp_per_month=result.get("money_lost_gbp_per_month", 0.0),
        status="presented",
    )
    db.add(audit)
    db.commit()
    db.refresh(audit)

    write_audit_log(
        db,
        actor="api",
        actor_type="system",
        action="audit_run",
        resource_type="audit",
        resource_id=audit.id,
        lawful_basis="contract",
        metadata={"scope": payload.scope},
    )
    return audit


@router.get("/", response_model=List[WorkflowAuditResponse])
def list_audits(practice_id: str, skip: int = 0, limit: int = 50, db: Session = Depends(get_db)):
    return (
        db.query(WorkflowAudit)
        .filter(WorkflowAudit.practice_id == practice_id)
        .order_by(WorkflowAudit.created_at.desc())
        .offset(skip)
        .limit(limit)
        .all()
    )


@router.get("/{audit_id}", response_model=WorkflowAuditResponse)
def get_audit(audit_id: str, db: Session = Depends(get_db)):
    audit = db.query(WorkflowAudit).filter(WorkflowAudit.id == audit_id).first()
    if not audit:
        raise HTTPException(status_code=404, detail="Audit not found")
    return audit
