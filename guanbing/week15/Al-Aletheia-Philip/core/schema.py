"""数据契约：进程1 的情感结果、路由分支与最终返回结构。

字段刻意保持"无默认值、无约束"的朴素类型，以兼容 openai-agents 的
结构化输出（strict JSON schema）。取值范围在文档中约定，并在代码侧钳制。
"""

from __future__ import annotations

from enum import Enum
from typing import Literal

from pydantic import BaseModel

# 目标输出语言（前端显式传入）
Lang = Literal["en", "zh"]


class Branch(str, Enum):
    """路由分支。"""

    CONFESSION = "confession"
    PRIDE = "pride"
    NEUTRAL = "neutral"


class EmotionResult(BaseModel):
    """进程1（SentimentAnalyst）的结构化输出。

    取值范围约定：
    - confession_score / pride_score / intensity / confidence ∈ [0, 1]
    - evidence 必须是原文引用（原句），不得改写或编造
    """

    primary_family: Literal["confession", "pride", "neutral"]
    sub_emotions: list[str]
    confession_score: float
    pride_score: float
    intensity: float
    confidence: float
    evidence: str
    rationale: str
    detected_lang: Literal["en", "zh", "other"]


class CounselingResult(BaseModel):
    """后端返回给前端的结果。"""

    branch: Branch
    identity: str
    reply: str
    emotion: EmotionResult
