"""LangGraph 图的端到端测试：验证节点执行顺序与最终输出结构。

用 FakeModel 替换真实 LLM，离线、确定性。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import pytest
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.runnables import RunnableConfig

import lg_pipeline.orchestrator as orch
from core.schema import Branch, EmotionResult


# --------------------------------------------------------------------------- #
# Fake 模型
# --------------------------------------------------------------------------- #
@dataclass
class FakeStructuredOutput:
    """模拟 ChatOpenAI.with_structured_output(EmotionResult) 的返回。"""

    emotion: EmotionResult

    def invoke(self, messages: list[BaseMessage]) -> EmotionResult:
        return self.emotion


@dataclass
class FakeChatModel:
    """模拟 ChatOpenAI.invoke() 的返回。"""

    reply: str
    raise_on_invoke: bool = False
    structured_output: FakeStructuredOutput | None = None

    def invoke(self, messages: list[BaseMessage]) -> AIMessage:
        if self.raise_on_invoke:
            raise RuntimeError("simulated model failure")
        return AIMessage(content=self.reply)

    def with_structured_output(self, schema: Any) -> FakeStructuredOutput:
        assert schema is EmotionResult
        assert self.structured_output is not None
        return self.structured_output


def _make_ctx(reply: str, emotion: EmotionResult, *, writer_raises: bool = False,
              fallback_reply: str | None = None) -> orch._NodeCtx:
    sentiment = FakeChatModel(
        reply="",
        structured_output=FakeStructuredOutput(emotion=emotion),
    )
    writer = FakeChatModel(reply=reply, raise_on_invoke=writer_raises)
    fallback: FakeChatModel | None = None
    if fallback_reply is not None:
        fallback = FakeChatModel(reply=fallback_reply)
    return orch._NodeCtx(sentiment, writer, fallback)


def _make_emotion(**overrides) -> EmotionResult:
    base: dict = {
        "primary_family": "confession",
        "sub_emotions": ["guilt"],
        "confession_score": 0.9,
        "pride_score": 0.1,
        "intensity": 0.8,
        "confidence": 0.9,
        "evidence": "quote",
        "rationale": "reason",
        "detected_lang": "en",
    }
    base.update(overrides)
    return EmotionResult(**base)


# --------------------------------------------------------------------------- #
# 测试
# --------------------------------------------------------------------------- #
@pytest.mark.anyio
async def test_graph_has_sentiment_route_persona_structure():
    """验证图结构：START → sentiment → route →(条件边)→ persona → END。

    LangGraph 编译时已绑定节点函数引用，运行时 monkeypatch 模块名不生效，
    故改为直接校验图的拓扑结构。
    """
    g = orch.GRAPH.get_graph()
    nodes = set(g.nodes.keys())
    assert {"sentiment", "route", "persona"}.issubset(nodes)

    # 校验边：START → sentiment → route → persona → END
    edges = {(e.source, e.target) for e in g.edges}
    assert ("__start__", "sentiment") in edges
    assert ("sentiment", "route") in edges
    assert ("persona", "__end__") in edges

    # route 节点有条件边指向 persona（三个分支 confession/pride/neutral 汇入同一节点）
    route_edges = [e for e in g.edges if e.source == "route"]
    assert any(e.target == "persona" and e.conditional for e in route_edges)


@pytest.mark.anyio
async def test_graph_branches_correctly_to_pride():
    """route 节点正确把 pride 类消息路由到对应人设（仍经同一个 persona 节点）。"""
    emotion = _make_emotion(
        primary_family="pride",
        confession_score=0.1,
        pride_score=0.9,
    )
    ctx = _make_ctx(reply="sober counsel", emotion=emotion)
    result = await orch.GRAPH.ainvoke(
        {"text": "I nailed it", "lang": "en"},
        config={"configurable": {"ctx": ctx}},
    )
    assert result["branch"] is Branch.PRIDE
    assert result["identity"] == "Aletheia · Counselor"
    assert result["reply"] == "sober counsel"


@pytest.mark.anyio
async def test_graph_falls_back_on_writer_failure():
    """主模型失败时，persona 节点内部切兜底模型。"""
    emotion = _make_emotion()
    ctx = _make_ctx(
        reply="will not be used",
        emotion=emotion,
        writer_raises=True,
        fallback_reply="fallback reply",
    )
    result = await orch.GRAPH.ainvoke(
        {"text": "I messed up", "lang": "en"},
        config={"configurable": {"ctx": ctx}},
    )
    assert result["reply"] == "fallback reply"


@pytest.mark.anyio
async def test_graph_returns_safe_reply_when_no_fallback():
    """主模型失败且无兜底时，返回中性安全文案，不抛异常。"""
    emotion = _make_emotion()
    ctx = _make_ctx(
        reply="will not be used",
        emotion=emotion,
        writer_raises=True,
        fallback_reply=None,  # 无兜底
    )
    result = await orch.GRAPH.ainvoke(
        {"text": "I messed up", "lang": "en"},
        config={"configurable": {"ctx": ctx}},
    )
    assert result["reply"] == orch._SAFE_REPLY["en"]


@pytest.mark.anyio
async def test_run_pipeline_returns_counseling_result():
    """对外入口 run_pipeline 返回完整的 CounselingResult。"""
    emotion = _make_emotion()
    ctx = _make_ctx(reply="full reply", emotion=emotion)

    orig_build = orch._build_ctx
    orch._build_ctx = lambda: ctx
    try:
        result = await orch.run_pipeline("I messed up", "en")
    finally:
        orch._build_ctx = orig_build

    assert result.branch is Branch.CONFESSION
    assert result.identity == "Aletheia · Confessor"
    assert result.reply == "full reply"
    assert result.emotion is emotion
