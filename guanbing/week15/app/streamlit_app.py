"""Aletheia — Streamlit 前端（用户输入）。

对应 PRD §12：
- 顶部身份标签 + 右上角 **EN/ZH 蓝色切换按钮**；
- 单输入框 + **对话流**（前端保留历史，后端仍单轮、无状态）；
- **折叠区**展示情感识别结果（透明度）；
- **低饱和度**、克制的配色。

启动：
    streamlit run app/streamlit_app.py
"""

from __future__ import annotations

import asyncio
import concurrent.futures
import sys
from pathlib import Path

import streamlit as st

# 让 app 能 import 项目内的 core / openai_agents
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from openai_agents.orchestrator import run_pipeline  # noqa: E402

# --------------------------------------------------------------------------- #
# UI 文案（仅界面标签；模型输出语言由传入的 lang 决定）
# --------------------------------------------------------------------------- #
UI: dict[str, dict[str, str]] = {
    "en": {
        "title": "Aletheia",
        "subtitle": "A truth-first counselor. Tell it what you did — or what you pulled off.",
        "placeholder": "Write what weighs on you, or what you just pulled off…",
        "toggle": "中文",
        "thinking": "Reading you…",
        "details": "What I read in your message",
        "family": "Family",
        "sub_emotions": "Sub-emotions",
        "confession": "Confession",
        "pride": "Pride",
        "intensity": "Intensity",
        "confidence": "Confidence",
        "evidence": "Evidence",
        "rationale": "Why",
        "error": "Something went wrong. Please try again.",
    },
    "zh": {
        "title": "Aletheia",
        "subtitle": "一位以真相为先的谘议者。写下你的懊悔，或你的得意。",
        "placeholder": "写下让你耿耿于怀的事，或你刚刚做成的事……",
        "toggle": "ENG",
        "thinking": "正在读你……",
        "details": "我从你的话里读到的",
        "family": "情绪家族",
        "sub_emotions": "子情绪",
        "confession": "忏悔",
        "pride": "自豪",
        "intensity": "强度",
        "confidence": "置信度",
        "evidence": "原文依据",
        "rationale": "判断理由",
        "error": "出了点问题，请稍后再试。",
    },
}


# 头像必须是 emoji / 图片路径（"◇" 这类几何符号会被当成图片路径而报错）
ASSISTANT_AVATAR = "⚖️"
USER_AVATAR = "🧭"


def run_async(coro):
    """在 Streamlit（同步）里安全执行协程。"""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)
    # 已有事件循环时，另开线程跑，避免 "coroutine already running"
    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(asyncio.run, coro).result()


def render_emotion(emo: dict, t: dict[str, str]) -> None:
    """折叠区内容：情感识别结果（透明度）。"""
    st.markdown(f"**{t['family']}** · `{emo['primary_family']}`")
    subs = ", ".join(emo.get("sub_emotions") or []) or "—"
    st.markdown(f"**{t['sub_emotions']}** · {subs}")

    c1, c2, c3, c4 = st.columns(4)
    c1.metric(t["confession"], f"{emo['confession_score']:.2f}")
    c2.metric(t["pride"], f"{emo['pride_score']:.2f}")
    c3.metric(t["intensity"], f"{emo['intensity']:.2f}")
    c4.metric(t["confidence"], f"{emo['confidence']:.2f}")

    st.markdown(f"**{t['evidence']}** · “{emo['evidence']}”")
    st.markdown(f"**{t['rationale']}** · {emo['rationale']}")


# --------------------------------------------------------------------------- #
# 页面
# --------------------------------------------------------------------------- #
st.set_page_config(page_title="Aletheia", page_icon="◇", layout="centered")

# 低饱和度 + 蓝色切换按钮
st.markdown(
    """
    <style>
    .block-container { padding-top: 2.2rem; max-width: 780px; }
    /* 语言切换按钮：蓝色底 */
    .st-key-lang_toggle button {
        background-color: #2f5d8a;
        color: #ffffff;
        border: none;
        font-weight: 600;
    }
    .st-key-lang_toggle button:hover {
        background-color: #274d72;
        color: #ffffff;
    }
    /* 身份标签 pill */
    .identity-pill {
        display: inline-block;
        padding: 0.12rem 0.6rem;
        border: 1px solid #cfd8e3;
        border-radius: 999px;
        color: #3f5872;
        font-size: 0.8rem;
        letter-spacing: 0.02em;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

if "lang" not in st.session_state:
    st.session_state.lang = "en"
if "messages" not in st.session_state:
    st.session_state.messages = []

t = UI[st.session_state.lang]

# 顶栏：左标题 + 右语言切换
left, right = st.columns([5, 1])
with left:
    st.markdown(f"## {t['title']}")
    last_identity = next(
        (m.get("identity") for m in reversed(st.session_state.messages) if m["role"] == "assistant"),
        "Aletheia",
    )
    # 占位符：本轮出结果后原地刷新身份标签，无需整页 rerun
    pill_slot = st.empty()
    pill_slot.markdown(f"<span class='identity-pill'>◇ {last_identity}</span>", unsafe_allow_html=True)
    st.caption(t["subtitle"])
with right:
    st.write("")
    if st.button(t["toggle"], key="lang_toggle", use_container_width=True):
        st.session_state.lang = "zh" if st.session_state.lang == "en" else "en"
        st.rerun()

st.divider()

# 历史对话流
for m in st.session_state.messages:
    avatar = ASSISTANT_AVATAR if m["role"] == "assistant" else USER_AVATAR
    with st.chat_message(m["role"], avatar=avatar):
        st.markdown(m["content"])
        if m["role"] == "assistant" and m.get("emotion"):
            with st.expander(t["details"]):
                render_emotion(m["emotion"], t)

# 输入
prompt = st.chat_input(t["placeholder"])
if prompt:
    st.session_state.messages.append({"role": "user", "content": prompt})
    with st.chat_message("user", avatar=USER_AVATAR):
        st.markdown(prompt)

    with st.chat_message("assistant", avatar=ASSISTANT_AVATAR):
        box = st.empty()
        box.markdown(t["thinking"])
        try:
            result = run_async(run_pipeline(prompt, st.session_state.lang))
            data = result.model_dump()
            box.markdown(data["reply"])
            pill_slot.markdown(
                f"<span class='identity-pill'>◇ {data['identity']}</span>",
                unsafe_allow_html=True,
            )
            with st.expander(t["details"]):
                render_emotion(data["emotion"], t)
            st.session_state.messages.append(
                {
                    "role": "assistant",
                    "content": data["reply"],
                    "identity": data["identity"],
                    "emotion": data["emotion"],
                }
            )
        except Exception as exc:  # noqa: BLE001 - 前端兜底，避免崩页
            box.error(t["error"])
            st.caption(f"{type(exc).__name__}: {exc}")
