"""
Agent configuration endpoints — per-practice voice agent tuning.
"""
from typing import List
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from database import get_db
from models import AgentConfig, Practice
from schemas import AgentConfigCreate, AgentConfigResponse
from services.gdpr import write_audit_log
from services.voice_providers import recommend_tts

router = APIRouter(prefix="/agents", tags=["agents"])


@router.post("/", response_model=AgentConfigResponse, status_code=status.HTTP_201_CREATED)
def create_agent(payload: AgentConfigCreate, db: Session = Depends(get_db)):
    practice = db.query(Practice).filter(Practice.id == payload.practice_id).first()
    if not practice:
        raise HTTPException(status_code=404, detail="Practice not found")
    config = AgentConfig(**payload.model_dump())
    db.add(config)
    db.commit()
    db.refresh(config)
    return config


@router.get("/", response_model=List[AgentConfigResponse])
def list_agents(practice_id: str, db: Session = Depends(get_db)):
    return (
        db.query(AgentConfig)
        .filter(AgentConfig.practice_id == practice_id, AgentConfig.deleted_at.is_(None))
        .all()
    )


@router.get("/recommend/tts")
def recommend(use_case: str):
    """Suggest a TTS provider for a given use case."""
    return {"use_case": use_case, "provider": recommend_tts(use_case)}


@router.get("/{agent_id}", response_model=AgentConfigResponse)
def get_agent(agent_id: str, db: Session = Depends(get_db)):
    config = db.query(AgentConfig).filter(AgentConfig.id == agent_id).first()
    if not config:
        raise HTTPException(status_code=404, detail="Agent config not found")
    return config
