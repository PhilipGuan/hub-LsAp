"""Agent 定义（openai-agents）。

- 进程1：``SentimentAnalyst``，结构化输出 ``EmotionResult``；
- 进程2：按分支取人设（``Confessor`` / ``Counselor`` / ``Aletheia``），
  模型对象由调用方传入，便于失败时切换兜底模型。
"""

from __future__ import annotations

from agents import Agent

from core.config import get_sentiment_settings
from core.llm import build_model
from core.prompts import (
    coach_instructions,
    confessor_instructions,
    neutral_instructions,
    sentiment_instructions,
)
from core.schema import Branch, EmotionResult, Lang


def sentiment_agent() -> Agent:
    """进程1：情感识别（结构化输出）。"""
    return Agent(
        name="SentimentAnalyst",
        model=build_model(get_sentiment_settings()),
        instructions=sentiment_instructions(),
        output_type=EmotionResult,
    )


def persona_agent(branch: Branch, lang: Lang, model) -> Agent:
    """进程2：按分支选择人设，复用传入的模型对象。"""
    if branch is Branch.CONFESSION:
        name, instructions = "Confessor", confessor_instructions(lang)
    elif branch is Branch.PRIDE:
        name, instructions = "Counselor", coach_instructions(lang)
    else:
        name, instructions = "Aletheia", neutral_instructions(lang)
    return Agent(name=name, model=model, instructions=instructions)
