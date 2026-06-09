"""
Tests for the voice provider selector.
"""
import pytest

import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

from services.voice_providers import recommend_tts


def test_recommend_premium_use_case():
    assert recommend_tts("premium_patient_facing") == "elevenlabs"


def test_recommend_internal_admin():
    assert recommend_tts("internal_admin") == "playht"


def test_recommend_high_volume():
    assert recommend_tts("high_volume_reminders") == "playht"


def test_recommend_default():
    assert recommend_tts("nonexistent_case") == "elevenlabs"
