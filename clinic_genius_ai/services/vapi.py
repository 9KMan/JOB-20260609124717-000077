"""
VAPI integration service.

Wraps VAPI's REST API + webhook handling for Clinic Genius AI voice agents.

Responsibilities:
- Create / update / delete VAPI assistants per practice
- Issue outbound calls (VAPI `call/create`)
- Verify and dispatch inbound webhooks
- Update local CallSession state from webhook events
- Score call quality (latency, task completion) for KPI reporting
"""
import hmac
import hashlib
import logging
from datetime import datetime
from typing import Optional, Dict, Any

import httpx
from sqlalchemy.orm import Session

from config import settings
from models import CallSession, Practice, AgentConfig
from services.gdpr import write_audit_log

logger = logging.getLogger(__name__)


VAPI_BASE = settings.vapi_base_url


# ---------------------------------------------------------------------------
# Outbound: call control
# ---------------------------------------------------------------------------
async def create_assistant(practice: Practice, config: AgentConfig) -> Dict[str, Any]:
    """Create a VAPI assistant for a practice. Returns the VAPI response."""
    payload = {
        "name": f"{settings.app_name} - {practice.name}",
        "model": {
            "provider": "openai",
            "model": config.llm_model,
            "messages": [{"role": "system", "content": config.system_prompt}],
            "temperature": config.voice_temperature,
        },
        "voice": {
            "provider": config.tts_provider,
            "voiceId": config.voice_id or settings.elevenlabs_voice_id,
        },
        "transcriber": {
            "provider": config.stt_provider,
            "model": "nova-2",
            "language": "en-GB",
        },
        "firstMessage": config.greeting or "Hello, how can I help you today?",
        "endCallFunctionEnabled": True,
        "endCallPhrases": ["goodbye", "have a nice day"],
        "maxDurationSeconds": config.max_duration_seconds,
        "serverUrl": f"https://api.clinicgenius.ai{settings.api_prefix}/webhooks/vapi",
        "serverUrlSecret": settings.vapi_webhook_secret,
    }
    headers = {"Authorization": f"Bearer {settings.vapi_api_key}"}
    async with httpx.AsyncClient(timeout=30.0) as client:
        r = await client.post(f"{VAPI_BASE}/assistant", json=payload, headers=headers)
        r.raise_for_status()
        return r.json()


async def place_outbound_call(
    db: Session,
    practice: Practice,
    to_number_e164: str,
    assistant_id: str,
    metadata: Optional[Dict[str, Any]] = None,
) -> CallSession:
    """Place an outbound call via VAPI and persist a CallSession."""
    payload = {
        "assistantId": assistant_id,
        "customer": {"number": to_number_e164},
        "phoneNumberId": settings.vapi_assistant_id,  # practice's VAPI number
        "metadata": metadata or {},
    }
    headers = {"Authorization": f"Bearer {settings.vapi_api_key}"}
    async with httpx.AsyncClient(timeout=30.0) as client:
        r = await client.post(f"{VAPI_BASE}/call/phone", json=payload, headers=headers)
        r.raise_for_status()
        vapi_call = r.json()

    session = CallSession(
        practice_id=practice.id,
        vapi_call_id=vapi_call.get("id"),
        vapi_assistant_id=assistant_id,
        caller_number=to_number_e164,
        direction="outbound",
        status="queued",
        started_at=datetime.utcnow(),
    )
    db.add(session)
    db.commit()
    db.refresh(session)

    write_audit_log(
        db,
        actor="system",
        actor_type="system",
        action="outbound_call_initiated",
        resource_type="call_session",
        resource_id=session.id,
        lawful_basis="consent",
        metadata={"vapi_call_id": vapi_call.get("id")},
    )
    return session


# ---------------------------------------------------------------------------
# Inbound: webhook handling
# ---------------------------------------------------------------------------
def verify_webhook_signature(raw_body: bytes, signature: str) -> bool:
    """VAPI signs webhooks with HMAC-SHA256 using the server URL secret."""
    if not settings.vapi_webhook_secret:
        # If no secret configured, skip verification (dev only)
        return True
    expected = hmac.new(
        settings.vapi_webhook_secret.encode(), raw_body, hashlib.sha256
    ).hexdigest()
    return hmac.compare_digest(expected, signature or "")


def handle_webhook(db: Session, event: Dict[str, Any]) -> Dict[str, Any]:
    """Process a VAPI webhook event and update local state.

    VAPI event types we care about:
    - assistant-request: inbound call, choose assistant
    - call-started: persist start time
    - call-ended: persist end, duration, outcome
    - transcript: append to encrypted transcript buffer
    - function-call: structured output (booked appointment, etc.)
    - hang: caller hung up
    """
    msg = event.get("message", {})
    event_type = msg.get("type", event.get("type"))
    call_id = msg.get("call", {}).get("id") or msg.get("id")

    session = (
        db.query(CallSession)
        .filter(CallSession.vapi_call_id == call_id)
        .first()
    )

    if event_type == "call-started":
        if session:
            session.status = "in-progress"
            session.started_at = datetime.utcnow()
        else:
            # Inbound call — create a session
            call = msg.get("call", {})
            phone = (
                call.get("customer", {}).get("number")
                or call.get("phoneNumber", {}).get("number")
            )
            # Try to attribute the call to a practice by looking up the
            # VAPI phone number that received the call. The phoneNumber dict
            # in VAPI's payload includes the called number.
            called_number = call.get("phoneNumber", {}).get("number")
            practice_id = None
            if called_number:
                practice = (
                    db.query(Practice)
                    .filter(Practice.contact_phone == called_number, Practice.deleted_at.is_(None))
                    .first()
                )
                if practice:
                    practice_id = practice.id
            session = CallSession(
                practice_id=practice_id,
                vapi_call_id=call_id,
                vapi_assistant_id=call.get("assistantId"),
                caller_number=phone or "unknown",
                called_number=called_number,
                direction="inbound",
                status="in-progress",
                started_at=datetime.utcnow(),
            )
            db.add(session)
        db.commit()
        write_audit_log(db, actor="system", actor_type="system",
                        action="call_started", call_session_id=session.id if session else None)

    elif event_type == "call-ended":
        if session:
            call = msg.get("call", {})
            session.status = "ended"
            session.ended_at = datetime.utcnow()
            session.duration_seconds = int(call.get("durationMs", 0) / 1000)
            session.ended_reason = call.get("endedReason")
            # Cost / quality snapshot
            analysis = call.get("analysis", {}) or {}
            session.intent = analysis.get("summary")
            session.outcome = analysis.get("structuredData", {}).get("outcome") if isinstance(analysis.get("structuredData"), dict) else None
            session.recording_url_s3 = call.get("recordingUrl")
            session.transcript_enc = (msg.get("transcript") or "").strip() or None
            db.commit()
            write_audit_log(
                db,
                actor="system",
                actor_type="system",
                action="call_ended",
                call_session_id=session.id,
                lawful_basis="consent",
                metadata={
                    "duration_s": session.duration_seconds,
                    "outcome": session.outcome,
                    "ended_reason": session.ended_reason,
                },
            )

    elif event_type == "transcript":
        if session:
            # Append in-memory; final transcript is stored on call-ended
            existing = session.transcript_enc or ""
            role = msg.get("role", "assistant")
            text = msg.get("transcript", "") or msg.get("text", "")
            if text:
                session.transcript_enc = (existing + f"\n[{role}] {text}").strip()
            db.commit()

    elif event_type == "function-call":
        function_name = msg.get("functionCall", {}).get("name")
        write_audit_log(
            db,
            actor="agent:vapi",
            actor_type="agent",
            action=f"function_call:{function_name}",
            call_session_id=session.id if session else None,
            metadata=msg.get("functionCall", {}).get("parameters"),
        )

    return {"received": True, "event_type": event_type, "call_id": call_id}
