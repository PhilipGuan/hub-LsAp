"""路由纯函数单测（离线、确定性，不调用真实 LLM）。"""

from __future__ import annotations

from core.config import RouteConfig
from core.pipeline import identity_for, route
from core.schema import Branch, EmotionResult


def make_emotion(**overrides) -> EmotionResult:
    base: dict = {
        "primary_family": "confession",
        "sub_emotions": ["guilt"],
        "confession_score": 0.0,
        "pride_score": 0.0,
        "intensity": 0.0,
        "confidence": 0.0,
        "evidence": "quote",
        "rationale": "reason",
        "detected_lang": "en",
    }
    base.update(overrides)
    return EmotionResult(**base)


def test_strong_confession_routes_to_confession():
    emo = make_emotion(confession_score=0.9, pride_score=0.1, intensity=0.8, confidence=0.9)
    assert route(emo) is Branch.CONFESSION


def test_strong_pride_routes_to_pride():
    emo = make_emotion(
        primary_family="pride",
        confession_score=0.1,
        pride_score=0.9,
        intensity=0.8,
        confidence=0.9,
    )
    assert route(emo) is Branch.PRIDE


def test_both_families_present_prefers_confession():
    emo = make_emotion(confession_score=0.8, pride_score=0.85, intensity=0.8, confidence=0.9)
    assert route(emo) is Branch.CONFESSION


def test_low_confidence_falls_to_neutral():
    emo = make_emotion(confession_score=0.9, pride_score=0.1, intensity=0.8, confidence=0.3)
    assert route(emo) is Branch.NEUTRAL


def test_low_intensity_falls_to_neutral():
    emo = make_emotion(confession_score=0.9, pride_score=0.1, intensity=0.1, confidence=0.9)
    assert route(emo) is Branch.NEUTRAL


def test_tie_below_family_threshold_is_neutral():
    emo = make_emotion(confession_score=0.4, pride_score=0.4, intensity=0.6, confidence=0.9)
    assert route(emo) is Branch.NEUTRAL


def test_custom_thresholds_are_honored():
    cfg = RouteConfig(confidence_threshold=0.9, intensity_threshold=0.9, family_threshold=0.5)
    emo = make_emotion(confession_score=0.9, pride_score=0.1, intensity=0.8, confidence=0.8)
    assert route(emo, cfg) is Branch.NEUTRAL


def test_identity_labels():
    assert identity_for(Branch.CONFESSION) == "Aletheia · Confessor"
    assert identity_for(Branch.PRIDE) == "Aletheia · Counselor"
    assert identity_for(Branch.NEUTRAL) == "Aletheia"
