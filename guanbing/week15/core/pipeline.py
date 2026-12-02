"""框架无关内核：路由判定与人设身份映射。

路由完全由代码裁决（PRD §5.2），不交给 LLM，以保证可单测、可复现。

关于 PRD §5.2 伪码的一处收敛：伪码用 ``>`` / ``>=`` 比较分数，会导致"两类都明显→
忏悔优先"永远不触发。这里按**意图**实现：当两类分数都达到 ``family_threshold`` 时，
走忏悔分支；否则取分高者。
"""

from __future__ import annotations

from .config import RouteConfig
from .schema import Branch, EmotionResult

# 身份标签（前端展示用）
IDENTITY: dict[Branch, str] = {
    Branch.CONFESSION: "Aletheia · Confessor",
    Branch.PRIDE: "Aletheia · Counselor",
    Branch.NEUTRAL: "Aletheia",
}


def identity_for(branch: Branch) -> str:
    return IDENTITY[branch]


def route(emotion: EmotionResult, cfg: RouteConfig | None = None) -> Branch:
    """根据情感结果裁决分支。

    1. 先过闸门：confidence 与 intensity 均达阈值；否则 -> neutral。
    2. 两类分数都达 family_threshold -> confession（忏悔优先）。
    3. 否则取分高者；并列且都不达阈值 -> neutral。
    """
    cfg = cfg or RouteConfig()

    gated = (
        emotion.confidence >= cfg.confidence_threshold
        and emotion.intensity >= cfg.intensity_threshold
    )
    if not gated:
        return Branch.NEUTRAL

    c, p = emotion.confession_score, emotion.pride_score
    if c >= cfg.family_threshold and p >= cfg.family_threshold:
        return Branch.CONFESSION
    if c > p:
        return Branch.CONFESSION
    if p > c:
        return Branch.PRIDE
    return Branch.NEUTRAL
