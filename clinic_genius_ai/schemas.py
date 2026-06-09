"""
Pydantic schemas — request/response shapes for the API.
"""
from datetime import datetime
from typing import Optional, List, Dict, Any
from pydantic import BaseModel, Field, EmailStr, ConfigDict


# ---------------------------------------------------------------------------
# Practice
# ---------------------------------------------------------------------------
class PracticeBase(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    website: Optional[str] = None
    contact_email: EmailStr
    contact_phone: Optional[str] = None
    address_line: Optional[str] = None
    city: Optional[str] = None
    postcode: Optional[str] = None
    country: str = "GB"
    dpo_contact: Optional[str] = None
    ico_registration: Optional[str] = None
    timezone: str = "Europe/London"


class PracticeCreate(PracticeBase):
    pass


class PracticeUpdate(BaseModel):
    name: Optional[str] = None
    contact_email: Optional[EmailStr] = None
    dpo_contact: Optional[str] = None
    ico_registration: Optional[str] = None
    is_active: Optional[bool] = None


class PracticeResponse(PracticeBase):
    model_config = ConfigDict(from_attributes=True)

    id: str
    is_active: bool
    created_at: datetime
    updated_at: datetime


# ---------------------------------------------------------------------------
# Patient (minimal — UK GDPR data minimisation)
# ---------------------------------------------------------------------------
class PatientBase(BaseModel):
    external_ref: str
    phone_e164: str
    first_name_enc: Optional[str] = None
    last_name_enc: Optional[str] = None


class PatientCreate(PatientBase):
    practice_id: str
    has_health_consent: bool = False


class PatientResponse(PatientBase):
    model_config = ConfigDict(from_attributes=True)

    id: str
    practice_id: str
    has_health_consent: bool
    created_at: datetime


# ---------------------------------------------------------------------------
# Consent
# ---------------------------------------------------------------------------
class ConsentCreate(BaseModel):
    patient_id: str
    purpose: str
    lawful_basis: str
    granted: bool
    method: str
    evidence_ref: Optional[str] = None
    expires_at: Optional[datetime] = None


class ConsentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    patient_id: str
    purpose: str
    lawful_basis: str
    granted: bool
    version: str
    method: Optional[str]
    evidence_ref: Optional[str]
    granted_at: Optional[datetime]
    withdrawn_at: Optional[datetime]
    expires_at: Optional[datetime]


class ConsentWithdraw(BaseModel):
    consent_id: str
    reason: Optional[str] = None


# ---------------------------------------------------------------------------
# Call session
# ---------------------------------------------------------------------------
class CallSessionCreate(BaseModel):
    practice_id: str
    caller_number: str
    called_number: Optional[str] = None
    direction: str = "inbound"
    vapi_call_id: Optional[str] = None


class CallSessionUpdate(BaseModel):
    status: Optional[str] = None
    intent: Optional[str] = None
    outcome: Optional[str] = None
    duration_seconds: Optional[int] = None
    ended_reason: Optional[str] = None
    recording_url_s3: Optional[str] = None
    transcript_enc: Optional[str] = None
    ended_at: Optional[datetime] = None


class CallSessionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    practice_id: Optional[str]
    patient_id: Optional[str]
    vapi_call_id: Optional[str]
    caller_number: str
    direction: str
    status: str
    intent: Optional[str]
    outcome: Optional[str]
    duration_seconds: Optional[int]
    provider_stt: Optional[str]
    provider_tts: Optional[str]
    provider_llm: Optional[str]
    started_at: Optional[datetime]
    ended_at: Optional[datetime]
    created_at: datetime


# ---------------------------------------------------------------------------
# Workflow audit
# ---------------------------------------------------------------------------
class WorkflowAuditFinding(BaseModel):
    area: str
    issue: str
    severity: str  # low | medium | high | critical
    est_cost_gbp_per_month: float = 0.0
    affected_staff: Optional[int] = None


class WorkflowAuditRecommendation(BaseModel):
    action: str
    expected_saving_gbp_per_month: float = 0.0
    effort: str  # low | medium | high
    timeline_weeks: int = 4


class WorkflowAuditCreate(BaseModel):
    practice_id: str
    title: str
    scope: str
    summary: str
    findings: List[WorkflowAuditFinding] = []
    recommendations: List[WorkflowAuditRecommendation] = []
    stakeholders: List[str] = []


class WorkflowAuditResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    practice_id: str
    title: str
    scope: str
    summary: str
    time_lost_hours_per_week: float
    money_lost_gbp_per_month: float
    fragmentation_score: Optional[float]
    confidence: Optional[float]
    findings: Optional[List[Dict[str, Any]]]
    recommendations: Optional[List[Dict[str, Any]]]
    stakeholders: Optional[List[str]]
    status: str
    created_at: datetime


# ---------------------------------------------------------------------------
# Agent config
# ---------------------------------------------------------------------------
class AgentConfigBase(BaseModel):
    name: str
    stt_provider: str = "deepgram"
    tts_provider: str = "elevenlabs"
    llm_model: str = "gpt-4o-mini"
    voice_id: Optional[str] = None
    voice_temperature: float = 0.7
    voice_speed: float = 1.0
    system_prompt: str
    greeting: Optional[str] = None
    fallback_message: Optional[str] = None
    transfer_number: Optional[str] = None
    max_duration_seconds: int = 600
    target_p95_latency_ms: int = 1500
    target_task_completion: float = 0.85
    is_default: bool = False


class AgentConfigCreate(AgentConfigBase):
    practice_id: str


class AgentConfigResponse(AgentConfigBase):
    model_config = ConfigDict(from_attributes=True)

    id: str
    practice_id: str
    created_at: datetime
    updated_at: datetime


# ---------------------------------------------------------------------------
# VAPI webhook payload (subset)
# ---------------------------------------------------------------------------
class VapiWebhookEvent(BaseModel):
    message: Dict[str, Any]
    type: Optional[str] = None  # call-started | call-ended | transcript | function-call
