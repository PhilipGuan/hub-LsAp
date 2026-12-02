"""LangGraph 编排层：进程1（情感识别）→ 代码路由 → 进程2（人设回应）。

对应 V1 openai-agents 版的 ``openai_agents/orchestrator.py``，仅替换编排框架，
``core/`` 内核（schema / prompts / pipeline / config / llm）完全复用。

包名取 ``lg_pipeline`` 而非 ``langgraph``，避免与第三方库 langgraph 同名冲突。

图结构：

    START
      │
      ▼
   sentiment ──(LLM 结构化输出 EmotionResult)──▶ state.emotion
      │
      ▼
   route ──(纯函数 route())──▶ state.branch
      │
      ├─ confession ─▶ persona ─▶ state.reply
      ├─ pride      ─▶ persona ─▶ state.reply
      └─ neutral    ─▶ persona ─▶ state.reply
                                    │
                                    ▼
                                   END

设计决策（经 Grill-Me 确认）：
- 单 persona 节点，内部按 state.branch 选 prompt（不拆三个节点）；
- 跨供应商兜底在 persona 节点内部 try/except 实现（不引入 fallback 节点）；
- 单轮无状态，不加 Checkpointer；
- 非流式，整段返回。
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Annotated, Any

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_core.runnables import RunnableConfig
from langchain_openai import ChatOpenAI
from langgraph.graph import END, START, StateGraph
from typing_extensions import TypedDict

from core.config import (
    RouteConfig,
    get_fallback_settings,
    get_sentiment_settings,
    get_writer_settings,
)
from core.pipeline import identity_for, route
from core.prompts import (
    coach_instructions,
    confessor_instructions,
    neutral_instructions,
    sentiment_instructions,
)
from core.schema import Branch, CounselingResult, EmotionResult, Lang

logger = logging.getLogger("aletheia")

# 人设写作彻底失败时的中性安全文案（不暴露内部错误）
_SAFE_REPLY: dict[Lang, str] = {
    "en": "I can't respond properly right now. Please try again in a moment.",
    "zh": "我这边暂时无法回应，请稍后再试。",
}


# --------------------------------------------------------------------------- #
# 图状态
# --------------------------------------------------------------------------- #
class PipelineState(TypedDict, total=False):
    """在节点间传递的状态。"""

    text: str
    lang: Lang
    emotion: EmotionResult | None
    branch: Branch | None
    reply: str | None
    identity: str | None


@dataclass
class _NodeCtx:
    """节点内部使用的上下文（不进 state，避免污染）。"""

    sentiment_model: ChatOpenAI
    writer_model: ChatOpenAI
    fallback_model: ChatOpenAI | None


def _build_ctx() -> _NodeCtx:
    """构造本图所需的全部模型实例。"""
    s = get_sentiment_settings()
    w = get_writer_settings()
    sentiment_model = ChatOpenAI(
        model=s.model, api_key=s.api_key, base_url=s.base_url
    )
    writer_model = ChatOpenAI(
        model=w.model, api_key=w.api_key, base_url=w.base_url
    )
    fallback_model: ChatOpenAI | None = None
    fb = get_fallback_settings()
    if fb is not None:
        fallback_model = ChatOpenAI(
            model=fb.model, api_key=fb.api_key, base_url=fb.base_url
        )
    return _NodeCtx(sentiment_model, writer_model, fallback_model)


# --------------------------------------------------------------------------- #
# 节点
# --------------------------------------------------------------------------- #
def sentiment_node(state: PipelineState, config: RunnableConfig) -> PipelineState:
    """进程1：情感识别，结构化输出 EmotionResult。"""
    ctx: _NodeCtx = config["configurable"]["ctx"]
    structured = ctx.sentiment_model.with_structured_output(EmotionResult)
    messages = [
        SystemMessage(content=sentiment_instructions()),
        HumanMessage(content=state["text"]),
    ]
    emotion: EmotionResult = structured.invoke(messages)
    return {"emotion": emotion}


def route_node(state: PipelineState) -> dict[str, Any]:
    """代码路由：由 core.pipeline.route() 裁决，非 LLM。"""
    cfg = RouteConfig.from_env()
    branch = route(state["emotion"], cfg)
    return {"branch": branch, "identity": identity_for(branch)}


def persona_node(state: PipelineState, config: RunnableConfig) -> PipelineState:
    """进程2：按 state.branch 选 prompt，生成回应。含跨供应商兜底。"""
    ctx: _NodeCtx = config["configurable"]["ctx"]
    branch: Branch = state["branch"]  # type: ignore[assignment]
    lang: Lang = state["lang"]  # type: ignore[assignment]

    if branch is Branch.CONFESSION:
        instructions = confessor_instructions(lang)
    elif branch is Branch.PRIDE:
        instructions = coach_instructions(lang)
    else:
        instructions = neutral_instructions(lang)

    messages = [
        SystemMessage(content=instructions),
        HumanMessage(content=state["text"]),
    ]

    # 主模型
    try:
        reply = ctx.writer_model.invoke(messages).content
        return {"reply": str(reply)}
    except Exception as exc:  # noqa: BLE001
        logger.warning("人设写作失败：%s", exc)

    # 兜底模型
    if ctx.fallback_model is not None:
        logger.warning("切换兜底模型重试")
        try:
            reply = ctx.fallback_model.invoke(messages).content
            return {"reply": str(reply)}
        except Exception as exc2:  # noqa: BLE001
            logger.error("兜底模型亦失败：%s", exc2)

    logger.error("未配置兜底模型或兜底失败，返回安全文案")
    return {"reply": _SAFE_REPLY[lang]}


# --------------------------------------------------------------------------- #
# 条件边
# --------------------------------------------------------------------------- #
def route_branch(state: PipelineState) -> str:
    """根据 state.branch 决定下一步（统一进 persona 节点）。

    虽然三个分支都进同一个 persona 节点，但保留条件边是为了：
    1. 图结构语义清晰（路由确实由条件边驱动）；
    2. 日后若要拆成三个节点，只需改条件边目标。
    """
    branch = state["branch"]
    if branch is Branch.CONFESSION:
        return "confession"
    if branch is Branch.PRIDE:
        return "pride"
    return "neutral"


# --------------------------------------------------------------------------- #
# 编译图
# --------------------------------------------------------------------------- #
def build_graph():
    """构造并编译 Aletheia 管线图。"""
    builder = StateGraph(PipelineState)
    builder.add_node("sentiment", sentiment_node)
    builder.add_node("route", route_node)
    builder.add_node("persona", persona_node)

    builder.add_edge(START, "sentiment")
    builder.add_edge("sentiment", "route")
    # 条件边：三个分支都指向同一个 persona 节点
    builder.add_conditional_edges(
        "route",
        route_branch,
        {
            "confession": "persona",
            "pride": "persona",
            "neutral": "persona",
        },
    )
    builder.add_edge("persona", END)
    return builder.compile()


GRAPH = build_graph()


# --------------------------------------------------------------------------- #
# 对外入口（与 V1 openai_agents.orchestrator.run_pipeline 签名一致）
# --------------------------------------------------------------------------- #
async def run_pipeline(
    text: str, lang: Lang = "en", history: list | None = None
) -> CounselingResult:
    """后端进程：通过 LangGraph 图串联进程1→路由→进程2。

    与 V1 的 ``openai_agents.orchestrator.run_pipeline`` 签名一致，
    前端可无缝替换。
    """
    del history  # 单轮无状态，预留参数

    ctx = _build_ctx()
    final_state = await GRAPH.ainvoke(
        {"text": text, "lang": lang},
        config={"configurable": {"ctx": ctx}},
    )

    return CounselingResult(
        branch=final_state["branch"],  # type: ignore[arg-type]
        identity=final_state["identity"],  # type: ignore[arg-type]
        reply=final_state["reply"],  # type: ignore[arg-type]
        emotion=final_state["emotion"],  # type: ignore[arg-type]
    )
