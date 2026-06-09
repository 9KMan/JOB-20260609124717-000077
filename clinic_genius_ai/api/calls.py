"""
Call session endpoints.

Most call state arrives via VAPI webhooks (POST /webhooks/vapi).
These endpoints expose read APIs for the staff dashboard and a
manual trigger for outbound calls (e.g. a reminder campaign).
"""
from typing import List, Optional
from datetime import datetime, timedelta
from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.orm import Session
from sqlalchemy import func

from database import get_db
from models import CallSession, Practice
from schemas import CallSessionCreate, CallSessionUpdate, CallSessionResponse
from services.gdpr import write_audit_log

router = APIRouter(prefix="/calls", tags=["calls"])


@router.post("/", response_model=CallSessionResponse, status_code=status.HTTP_201_CREATED)
def create_call(payload: CallSessionCreate, db: Session = Depends(get_db)):
    if payload.practice_id:
        practice = db.query(Practice).filter(Practice.id == payload.practice_id).first()
        if not practice:
            raise HTTPException(status_code=404, detail="Practice not found")
    session = CallSession(**payload.model_dump(exclude={"practice_id"}), practice_id=payload.practice_id)
    db.add(session)
    db.commit()
    db.refresh(session)
    return session


@router.get("/", response_model=List[CallSessionResponse])
def list_calls(
    practice_id: Optional[str] = None,
    status_filter: Optional[str] = Query(None, alias="status"),
    since: Optional[datetime] = None,
    skip: int = 0,
    limit: int = 100,
    db: Session = Depends(get_db),
):
    q = db.query(CallSession).filter(CallSession.deleted_at.is_(None))
    if practice_id:
        q = q.filter(CallSession.practice_id == practice_id)
    if status_filter:
        q = q.filter(CallSession.status == status_filter)
    if since:
        q = q.filter(CallSession.created_at >= since)
    return q.order_by(CallSession.created_at.desc()).offset(skip).limit(limit).all()


@router.get("/{call_id}", response_model=CallSessionResponse)
def get_call(call_id: str, db: Session = Depends(get_db)):
    session = db.query(CallSession).filter(CallSession.id == call_id).first()
    if not session:
        raise HTTPException(status_code=404, detail="Call session not found")
    return session


@router.patch("/{call_id}", response_model=CallSessionResponse)
def update_call(call_id: str, payload: CallSessionUpdate, db: Session = Depends(get_db)):
    session = db.query(CallSession).filter(CallSession.id == call_id).first()
    if not session:
        raise HTTPException(status_code=404, detail="Call session not found")
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(session, k, v)
    db.commit()
    db.refresh(session)
    return session


@router.get("/stats/summary")
def call_stats(practice_id: str, days: int = 30, db: Session = Depends(get_db)):
    """KPI endpoint — feeds the dashboard."""
    since = datetime.utcnow() - timedelta(days=days)
    base = db.query(CallSession).filter(
        CallSession.practice_id == practice_id,
        CallSession.created_at >= since,
    )
    total = base.count()
    by_status = dict(
        db.query(CallSession.status, func.count(CallSession.id))
        .filter(CallSession.practice_id == practice_id, CallSession.created_at >= since)
        .group_by(CallSession.status)
        .all()
    )
    by_outcome = dict(
        db.query(CallSession.outcome, func.count(CallSession.id))
        .filter(
            CallSession.practice_id == practice_id,
            CallSession.created_at >= since,
            CallSession.outcome.isnot(None),
        )
        .group_by(CallSession.outcome)
        .all()
    )
    avg_duration = (
        db.query(func.avg(CallSession.duration_seconds))
        .filter(CallSession.practice_id == practice_id, CallSession.created_at >= since)
        .scalar()
    )
    return {
        "practice_id": practice_id,
        "window_days": days,
        "total_calls": total,
        "by_status": by_status,
        "by_outcome": by_outcome,
        "avg_duration_seconds": int(avg_duration) if avg_duration else 0,
    }
