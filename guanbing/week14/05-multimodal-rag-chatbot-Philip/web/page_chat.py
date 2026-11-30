"""多模态问答页：检索 + qwen3-vl-plus；支持图文混排输出与「图问一起」。"""
from __future__ import annotations

import re
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import streamlit as st

from core import rag
from core.config import SETTINGS

st.title("多模态问答")

_IMG = re.compile(r"!\[.*?\]\((.*?)\)")


def render_markdown_with_images(text: str) -> None:
    """把 markdown 中的本地图片引用渲染成真实图片（图文混排）。"""
    last = 0
    for m in _IMG.finditer(text):
        seg = text[last : m.start()].strip()
        if seg:
            st.markdown(seg)
        path = m.group(1).strip()
        if Path(path).exists():
            st.image(path)
        else:
            st.markdown(m.group(0))
        last = m.end()
    rest = text[last:].strip()
    if rest:
        st.markdown(rest)


if "messages" not in st.session_state:
    st.session_state.messages = []

for msg in st.session_state.messages:
    with st.chat_message(msg["role"]):
        if msg.get("image"):
            st.image(msg["image"])
        if msg["role"] == "assistant":
            render_markdown_with_images(msg["content"])
        else:
            st.markdown(msg["content"])

prompt = st.chat_input(
    "输入问题；可附一张图片（图问一起）",
    accept_file="multiple",
    file_type=["png", "jpg", "jpeg", "webp"],
)

if prompt:
    text = (prompt.text or "").strip()
    image_path: Path | None = None
    if prompt.files:
        up = prompt.files[0]
        chat_dir = SETTINGS.data_dir / "chat"
        chat_dir.mkdir(parents=True, exist_ok=True)
        image_path = chat_dir / f"{uuid.uuid4().hex}{Path(up.name).suffix or '.png'}"
        image_path.write_bytes(up.getvalue())

    st.session_state.messages.append(
        {"role": "user", "content": text, "image": str(image_path) if image_path else None}
    )
    with st.chat_message("user"):
        if image_path:
            st.image(str(image_path))
        st.markdown(text)

    with st.chat_message("assistant"):
        with st.spinner("检索并生成中…"):
            try:
                answer_md, hits = rag.answer(
                    text, image_path=str(image_path) if image_path else None
                )
            except Exception as e:
                answer_md, hits = f"调用失败：{e}", []
        render_markdown_with_images(answer_md)
        if hits:
            with st.expander("引用来源"):
                for h in hits:
                    st.markdown(f"- `{h.get('file_name')}`")

    st.session_state.messages.append({"role": "assistant", "content": answer_md})
