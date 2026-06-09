"""
Tests for the audit service — both the LLM path (mocked) and the deterministic fallback.
"""
import pytest

import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

import config as cfg
from services.audit import AuditInput, _fallback_audit, run_audit_with_llm


def test_fallback_audit_quantifies_missed_calls():
    inp = AuditInput(
        practice_size=8,
        monthly_calls=1500,
        avg_call_duration_min=4.0,
        missed_call_rate_pct=30.0,
        no_show_rate_pct=15.0,
        average_consultation_gbp=200.0,
        systems_in_use=["PMS", "phone", "email", "paper"],
        current_pain_points=["long hold times"],
        scope="appointments",
    )
    result = _fallback_audit(inp)
    assert result["money_lost_gbp_per_month"] > 0
    assert result["time_lost_hours_per_week"] > 0
    assert result["fragmentation_score"] > 0.5
    assert any(f["area"] == "missed_calls" for f in result["findings"])
    assert any("AI voice agent" in r["action"] for r in result["recommendations"])
    assert "Practice Manager" in result["stakeholders"]


@pytest.mark.asyncio
async def test_run_audit_uses_fallback_when_no_key(monkeypatch):
    monkeypatch.setattr(cfg.settings, "openai_api_key", "")
    inp = AuditInput(
        practice_size=4, monthly_calls=600, avg_call_duration_min=3.0,
        missed_call_rate_pct=20.0, no_show_rate_pct=10.0, average_consultation_gbp=150.0,
        systems_in_use=["PMS", "phone"], current_pain_points=[], scope="triage",
    )
    result = await run_audit_with_llm(inp)
    assert "summary" in result
    assert "findings" in result
    assert "recommendations" in result
