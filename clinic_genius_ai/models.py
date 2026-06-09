"""
SQLAlchemy ORM models for Clinic Genius AI.

Entities:
- Practice: UK private healthcare practice (tenant)
- Patient: Patient record (UK GDPR — minimal data, explicit consent)
- CallSession: One voice-agent call (VAPI session)
- WorkflowAudit: SME workflow analysis result
- ConsentRecord: UK GDPR Article 6/9 lawful basis record
- AuditLog: Immutable activity log (UK GDPR accountability, Art. 5(2))
- AgentConfig: Per-practice voice agent tuning (provider, voice, model)
"""
import uuid
from datetime import datetime
from sqlalchemy import (
    Column, String, DateTime, Boolean, Text, Integer, Float,
    ForeignKey, JSON, Enum as SQLEnum, Index,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
import enum

from database import Base


def _uuid():
    return str(uuid.uuid4())


def _now():
    return datetime.utcnow()


class SoftDeleteMixin:
    deleted_at = Column(DateTime, nullable=True, index=True)

    @property
    def is_deleted(self) -> bool:
        return self.deleted_at is not None


class Practice(Base, SoftDeleteMixin):
    __tablename__ = "practices"

    id = Column(UUID(as_uuid=False), primary_key=True, default=_uuid)
    name = Column(String(255), nullable=False)
    website = Column(String(512))
    contact_email = Column(String(255), nullable=False)
    contact_phone = Column(String(50))
    address_line = Column(String(255))
    city = Column(String(100))
    postcode = Column(String(20))
    country = Column(String(2), default="GB")

    # Compliance
    dpo_contact = Column(String(255))  # Data Protection Officer (UK GDPR)
    ico_registration = Column(String(100))  # ICO controller registration number

    # Operational
    timezone = Column(String(50), default="Europe/London")
    is_active = Column(Boolean, default=True)

    created_at = Column(DateTime, default=_now, nullable=False)
    updated_at = Column(DateTime, default=_now, onupdate=_now, nullable=False)

    patients = relationship("Patient", back_populates="practice", cascade="all, delete-orphan")
    call_sessions = relationship("CallSession", back_populates="practice", cascade="all, delete-orphan")
    agent_configs = relationship("AgentConfig", back_populates="practice", cascade="all, delete-orphan")


class Patient(Base, SoftDeleteMixin):
    __tablename__ = "patients"

    id = Column(UUID(as_uuid=False), primary_key=True, default=_uuid)
    practice_id = Column(UUID(as_uuid=False), ForeignKey("practices.id", ondelete="CASCADE"), nullable=False, index=True)

    # Minimal identifier (full data lives in practice PMS — never duplicated here)
    external_ref = Column(String(100), nullable=False)  # Practice's own patient ID
    phone_e164 = Column(String(20), index=True)  # E.164 — used to match inbound calls
    first_name_enc = Column(String(255))  # Encrypted at rest
    last_name_enc = Column(String(255))

    # UK GDPR special category data — explicit consent required (Art. 9)
    has_health_consent = Column(Boolean, default=False, nullable=False)

    created_at = Column(DateTime, default=_now, nullable=False)
    updated_at = Column(DateTime, default=_now, onupdate=_now, nullable=False)

    practice = relationship("Practice", back_populates="patients")
    consent_records = relationship("ConsentRecord", back_populates="patient", cascade="all, delete-orphan")
    call_sessions = relationship("CallSession", back_populates="patient")

    __table_args__ = (
        Index("ix_patient_practice_ext", "practice_id", "external_ref", unique=True),
    )


class CallSession(Base, SoftDeleteMixin):
    __tablename__ = "call_sessions"

    id = Column(UUID(as_uuid=False), primary_key=True, default=_uuid)
    # Nullable — inbound VAPI webhooks don't carry practice_id; we resolve it
    # from the called number (the practice's VAPI phone number) or attach it
    # once the call ends and analysis links it to a known patient.
    practice_id = Column(UUID(as_uuid=False), ForeignKey("practices.id", ondelete="SET NULL"), nullable=True, index=True)
    patient_id = Column(UUID(as_uuid=False), ForeignKey("patients.id", ondelete="SET NULL"), nullable=True, index=True)

    # VAPI identifiers
    vapi_call_id = Column(String(100), unique=True, index=True)
    vapi_assistant_id = Column(String(100))

    # Call metadata
    caller_number = Column(String(20), nullable=False)
    called_number = Column(String(20))
    direction = Column(String(20), default="inbound")  # inbound / outbound
    status = Column(String(50), default="queued", index=True)
    # queued | ringing | in-progress | forwarding | ended | failed

    # Outcomes
    intent = Column(String(100))  # e.g. "book_appointment", "reschedule", "prescription_refill", "triage"
    outcome = Column(String(100))  # e.g. "appointment_booked", "transferred_to_nurse", "voicemail"
    duration_seconds = Column(Integer)
    ended_reason = Column(String(100))

    # Voice AI config snapshot
    provider_stt = Column(String(50))  # deepgram
    provider_tts = Column(String(50))  # elevenlabs | playht
    provider_llm = Column(String(50))  # gpt-4o-mini

    # Storage
    recording_url_s3 = Column(String(512))  # S3 path (eu-west-2)
    transcript_enc = Column(Text)  # Encrypted transcript

    started_at = Column(DateTime)
    ended_at = Column(DateTime)
    created_at = Column(DateTime, default=_now, nullable=False)
    updated_at = Column(DateTime, default=_now, onupdate=_now, nullable=False)

    practice = relationship("Practice", back_populates="call_sessions")
    patient = relationship("Patient", back_populates="call_sessions")
    audit_logs = relationship("AuditLog", back_populates="call_session")


class WorkflowAudit(Base, SoftDeleteMixin):
    __tablename__ = "workflow_audits"

    id = Column(UUID(as_uuid=False), primary_key=True, default=_uuid)
    practice_id = Column(UUID(as_uuid=False), ForeignKey("practices.id", ondelete="CASCADE"), nullable=False, index=True)

    title = Column(String(255), nullable=False)
    scope = Column(String(100))  # appointments | prescriptions | billing | triage | intake
    summary = Column(Text, nullable=False)

    # Quantified findings — drives KPI
    time_lost_hours_per_week = Column(Float, default=0.0)
    money_lost_gbp_per_month = Column(Float, default=0.0)
    fragmentation_score = Column(Float)  # 0.0–1.0 (higher = more fragmented)
    confidence = Column(Float)  # 0.0–1.0 LLM confidence

    # Structured output from audit LLM
    findings = Column(JSON)  # [{ area, issue, severity, est_cost_gbp }]
    recommendations = Column(JSON)  # [{ action, expected_saving_gbp, effort }]
    stakeholders = Column(JSON)  # who needs to be informed

    status = Column(String(50), default="draft")  # draft | presented | approved | in_progress | done

    created_at = Column(DateTime, default=_now, nullable=False)
    updated_at = Column(DateTime, default=_now, onupdate=_now, nullable=False)


class ConsentRecord(Base, SoftDeleteMixin):
    """UK GDPR Article 6/9 — explicit, granular, time-stamped consent."""
    __tablename__ = "consent_records"

    id = Column(UUID(as_uuid=False), primary_key=True, default=_uuid)
    patient_id = Column(UUID(as_uuid=False), ForeignKey("patients.id", ondelete="CASCADE"), nullable=False, index=True)

    purpose = Column(String(100), nullable=False)
    # e.g. "voice_agent_calling", "transcript_storage", "appointment_booking", "special_category_health"

    lawful_basis = Column(String(50), nullable=False)
    # "consent" | "contract" | "legal_obligation" | "vital_interests" | "public_task" | "legitimate_interests"
    # For health data: "explicit_consent" (UK GDPR Art. 9(2)(a))

    granted = Column(Boolean, nullable=False)
    version = Column(String(50), nullable=False)  # consent notice version
    method = Column(String(50))  # "verbal_via_agent" | "web_form" | "email_reply" | "paper_form"
    evidence_ref = Column(String(255))  # recording ID, form submission ID, etc.

    granted_at = Column(DateTime)
    withdrawn_at = Column(DateTime)
    expires_at = Column(DateTime)

    created_at = Column(DateTime, default=_now, nullable=False)
    updated_at = Column(DateTime, default=_now, onupdate=_now, nullable=False)

    patient = relationship("Patient", back_populates="consent_records")


class AuditLog(Base):
    """Immutable activity log — UK GDPR Art. 5(2) accountability.
    Records who did what, when, to which data, on what lawful basis.
    """
    __tablename__ = "audit_logs"

    id = Column(UUID(as_uuid=False), primary_key=True, default=_uuid)
    call_session_id = Column(UUID(as_uuid=False), ForeignKey("call_sessions.id", ondelete="SET NULL"), nullable=True, index=True)
    actor = Column(String(100), nullable=False)  # e.g. "system", "agent:vapi", user ID
    actor_type = Column(String(50), nullable=False)  # system | agent | user | patient

    action = Column(String(100), nullable=False)  # e.g. "view_patient", "export_transcript", "delete_recording"
    resource_type = Column(String(50))  # patient | call | consent | audit
    resource_id = Column(String(100))

    lawful_basis = Column(String(50))  # which UK GDPR basis
    ip_address = Column(String(45))
    user_agent = Column(String(512))
    metadata_json = Column(JSON)

    created_at = Column(DateTime, default=_now, nullable=False, index=True)

    call_session = relationship("CallSession", back_populates="audit_logs")


class AgentConfig(Base, SoftDeleteMixin):
    """Per-practice voice-agent configuration."""
    __tablename__ = "agent_configs"

    id = Column(UUID(as_uuid=False), primary_key=True, default=_uuid)
    practice_id = Column(UUID(as_uuid=False), ForeignKey("practices.id", ondelete="CASCADE"), nullable=False, index=True)

    name = Column(String(255), nullable=False)
    is_default = Column(Boolean, default=False)

    # Voice provider selection
    stt_provider = Column(String(50), default="deepgram")  # Speech-to-text
    tts_provider = Column(String(50), default="elevenlabs")  # Text-to-speech
    llm_model = Column(String(100), default="gpt-4o-mini")

    # Voice persona
    voice_id = Column(String(100))  # ElevenLabs/PlayHT voice ID
    voice_temperature = Column(Float, default=0.7)
    voice_speed = Column(Float, default=1.0)

    # Behaviour
    system_prompt = Column(Text, nullable=False)
    greeting = Column(Text)
    fallback_message = Column(Text)

    # Call routing
    transfer_number = Column(String(20))  # Forward complex cases to human
    max_duration_seconds = Column(Integer, default=600)

    # Latency / quality targets
    target_p95_latency_ms = Column(Integer, default=1500)
    target_task_completion = Column(Float, default=0.85)

    created_at = Column(DateTime, default=_now, nullable=False)
    updated_at = Column(DateTime, default=_now, onupdate=_now, nullable=False)

    practice = relationship("Practice", back_populates="agent_configs")


class VoiceProvider(str, enum.Enum):
    ELEVENLABS = "elevenlabs"
    PLAYHT = "playht"
    DEEPGRAM = "deepgram"  # STT-only
    OPENAI = "openai"  # TTS alternative
