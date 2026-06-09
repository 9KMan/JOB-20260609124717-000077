"""
Practice management endpoints.
"""
from typing import List
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from database import get_db
from models import Practice
from schemas import PracticeCreate, PracticeUpdate, PracticeResponse
from services.gdpr import write_audit_log

router = APIRouter(prefix="/practices", tags=["practices"])


@router.post("/", response_model=PracticeResponse, status_code=status.HTTP_201_CREATED)
def create_practice(payload: PracticeCreate, db: Session = Depends(get_db)):
    practice = Practice(**payload.model_dump())
    db.add(practice)
    db.commit()
    db.refresh(practice)
    write_audit_log(db, actor="api", actor_type="system", action="practice_created",
                    resource_type="practice", resource_id=practice.id,
                    lawful_basis="contract")
    return practice


@router.get("/", response_model=List[PracticeResponse])
def list_practices(skip: int = 0, limit: int = 100, db: Session = Depends(get_db)):
    return db.query(Practice).filter(Practice.deleted_at.is_(None)).offset(skip).limit(limit).all()


@router.get("/{practice_id}", response_model=PracticeResponse)
def get_practice(practice_id: str, db: Session = Depends(get_db)):
    practice = db.query(Practice).filter(Practice.id == practice_id, Practice.deleted_at.is_(None)).first()
    if not practice:
        raise HTTPException(status_code=404, detail="Practice not found")
    return practice


@router.patch("/{practice_id}", response_model=PracticeResponse)
def update_practice(practice_id: str, payload: PracticeUpdate, db: Session = Depends(get_db)):
    practice = db.query(Practice).filter(Practice.id == practice_id).first()
    if not practice:
        raise HTTPException(status_code=404, detail="Practice not found")
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(practice, k, v)
    db.commit()
    db.refresh(practice)
    write_audit_log(db, actor="api", actor_type="system", action="practice_updated",
                    resource_type="practice", resource_id=practice.id,
                    lawful_basis="contract")
    return practice


@router.delete("/{practice_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_practice(practice_id: str, db: Session = Depends(get_db)):
    from datetime import datetime
    practice = db.query(Practice).filter(Practice.id == practice_id).first()
    if not practice:
        raise HTTPException(status_code=404, detail="Practice not found")
    practice.deleted_at = datetime.utcnow()
    practice.is_active = False
    db.commit()
    write_audit_log(db, actor="api", actor_type="system", action="practice_deleted",
                    resource_type="practice", resource_id=practice.id,
                    lawful_basis="legal_obligation")
    return None
