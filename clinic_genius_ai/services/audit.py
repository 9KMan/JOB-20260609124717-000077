"""
SME workflow audit service.

This is the service Astreon AI Group uses during the consulting phase:
we audit an SME's existing workflows (admin staff, call handling,
appointments, prescriptions, billing) to quantify time/money lost
to fragmentation, and produce a structured report stakeholders can act on.

Production uses an LLM (OpenAI gpt-4o-mini) to structure the interview
output. In dev/test we fall back to a deterministic rule-based scorer.
"""
import json
import logging
import re
from dataclasses import dataclass
from typing import List, Dict, Any, Optional

from config import settings

logger = logging.getLogger(__name__)


@dataclass
class AuditInput:
    practice_size: int                # staff FTE
    monthly_calls: int                # inbound patient calls / month
    avg_call_duration_min: float
    missed_call_rate_pct: float       # % of calls that go to voicemail
    no_show_rate_pct: float           # appointment no-shows
    average_consultation_gbp: float
    systems_in_use: List[str]         # e.g. ["PMS", "phone", "email", "paper", "excel"]
    current_pain_points: List[str]    # free text from interviews
    scope: str                        # appointments | prescriptions | billing | triage | intake


def _system_prompt() -> str:
    return (
        "You are a senior UK healthcare operations consultant. "
        "Analyse the SME workflow inputs and return a strict JSON object with keys: "
        "summary (string, 2-3 sentences), findings (list of {area, issue, severity, est_cost_gbp_per_month, affected_staff}), "
        "recommendations (list of {action, expected_saving_gbp_per_month, effort, timeline_weeks}), "
        "stakeholders (list of role names to brief), fragmentation_score (0-1), confidence (0-1). "
        "Use conservative UK estimates. Do not include any prose outside the JSON."
    )


async def run_audit_with_llm(audit: AuditInput) -> Dict[str, Any]:
    """Call OpenAI to structure the audit. Returns parsed JSON."""
    if not settings.openai_api_key:
        logger.warning("OPENAI_API_KEY not set — using deterministic fallback")
        return _fallback_audit(audit)

    try:
        import openai
        client = openai.AsyncOpenAI(api_key=settings.openai_api_key)
        user_msg = json.dumps(audit.__dict__, default=str)
        resp = await client.chat.completions.create(
            model=settings.llm_model,
            messages=[
                {"role": "system", "content": _system_prompt()},
                {"role": "user", "content": user_msg},
            ],
            response_format={"type": "json_object"},
            temperature=0.2,
        )
        text = resp.choices[0].message.content
        return json.loads(text)
    except Exception as exc:
        logger.error("LLM audit failed, falling back: %s", exc)
        return _fallback_audit(audit)


def _fallback_audit(audit: AuditInput) -> Dict[str, Any]:
    """Deterministic fallback when no LLM is available (dev / test)."""
    # Heuristics — conservative UK private healthcare numbers
    missed_call_value = (
        audit.missed_call_rate_pct / 100.0
        * audit.monthly_calls
        * audit.avg_call_duration_min / 60.0
        * 0.20  # 20% of missed calls are bookable
        * audit.average_consultation_gbp
    )
    no_show_value = (
        audit.no_show_rate_pct / 100.0
        * audit.monthly_calls * 0.6  # 60% of calls lead to bookings
        * 0.4   # 40% of no-shows are re-bookable with proper comms
        * audit.average_consultation_gbp
    )
    time_lost_hours = (
        audit.monthly_calls * audit.avg_call_duration_min / 60.0
        * 0.15  # 15% of call time is admin overhead
    ) / 4.33  # weekly

    # Fragmentation = more systems = more fragmentation
    sys_count = len([s for s in audit.systems_in_use if s.lower() not in ("none", "n/a")])
    fragmentation = min(1.0, sys_count / 5.0)

    findings = [
        {
            "area": "missed_calls",
            "issue": f"{audit.missed_call_rate_pct:.0f}% of inbound calls go unanswered",
            "severity": "high" if audit.missed_call_rate_pct > 25 else "medium",
            "est_cost_gbp_per_month": round(missed_call_value, 2),
            "affected_staff": max(1, audit.practice_size // 4),
        },
        {
            "area": "no_shows",
            "issue": f"{audit.no_show_rate_pct:.0f}% appointment no-show rate",
            "severity": "high" if audit.no_show_rate_pct > 12 else "medium",
            "est_cost_gbp_per_month": round(no_show_value, 2),
            "affected_staff": audit.practice_size,
        },
    ]
    recommendations = [
        {
            "action": "Deploy 24/7 AI voice agent (Clinic Genius AI) to triage inbound calls, book appointments, and handle routine admin",
            "expected_saving_gbp_per_month": round(missed_call_value * 0.7 + no_show_value * 0.4, 2),
            "effort": "low",
            "timeline_weeks": 3,
        },
        {
            "action": "Consolidate appointment reminders via SMS + voice + email with single source of truth",
            "expected_saving_gbp_per_month": round(no_show_value * 0.5, 2),
            "effort": "medium",
            "timeline_weeks": 4,
        },
    ]
    return {
        "summary": (
            f"Estimated £{missed_call_value + no_show_value:,.0f}/month in lost revenue from missed calls "
            f"and no-shows, with {time_lost_hours:.1f} hours/week of admin overhead across "
            f"{sys_count} disconnected systems."
        ),
        "findings": findings,
        "recommendations": recommendations,
        "stakeholders": [
            "Practice Manager",
            "Lead Clinician",
            "Reception Lead",
            "Practice Owner / Director",
        ],
        "fragmentation_score": round(fragmentation, 2),
        "confidence": 0.78,
        "time_lost_hours_per_week": round(time_lost_hours, 1),
        "money_lost_gbp_per_month": round(missed_call_value + no_show_value, 2),
    }
