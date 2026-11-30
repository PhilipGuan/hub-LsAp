"""多模态问答：检索（文->文，G4 叠加 文->图）+ qwen3-vl-plus 生成。

支持两种输入：
1) 纯文本提问：只把检索到的文本/图文 chunk 作为资料。
2) 图问一起：用户随问题附带一张图片（base64 内联），与检索资料一起送入 VL 模型。
输出：Markdown 字符串（含 ![](绝对路径) 图片引用），由前端做图文混排渲染。
"""
from __future__ import annotations

import base64
import mimetypes
from pathlib import Path

import openai

from core import store
from core.config import SETTINGS
from core.embedder import embed_text

RAG_PROMPT = """你是一个严谨的多模态知识助手。请只依据下面的【相关资料】回答用户问题。

【相关资料】
{context}

【回答要求】
- 客观、有逻辑，只基于资料与用户附带的图片，禁止编造。
- 若资料包含图片（形如 ![](绝对路径)），把该图片整行原样输出（路径一字不改），放在与内容相关的位置。
- 用 Markdown 组织答案。"""

IMAGE_NOTE = """【附加说明】用户随问题附带了一张图片，该图片同样是可用依据：
- 若用户问题指的是「这张图」，请直接描述你从该附带图片中看到的内容（如表格表头、单元格、图示等）。
- 不要把附带图片误认为资料中的图片路径。"""


def to_data_url(image_path: str) -> str:
    p = Path(image_path)
    mime = mimetypes.guess_type(p.name)[0] or "image/jpeg"
    b64 = base64.b64encode(p.read_bytes()).decode("ascii")
    return f"data:{mime};base64,{b64}"


def retrieve(question: str, topk: int = 5) -> list[dict]:
    """文->文 检索，返回命中的 chunk（含 text / file_name 等）。"""
    vector = embed_text(question)
    hits = store.search_text(vector, topk=topk)
    return [h.get("entity", {}) for h in hits]


def _build_context(hits: list[dict]) -> str:
    if not hits:
        return "（无相关资料）"
    return "\n\n---\n\n".join(h.get("text", "") for h in hits)


def answer(question: str, image_path: str | None = None, topk: int = 5) -> tuple[str, list[dict]]:
    """返回 (markdown 答案, 命中的资料列表)。image_path 非空表示「图问一起」。"""
    hits = retrieve(question, topk=topk)
    context = _build_context(hits)

    content: list[dict] = []
    if image_path:
        content.append({"type": "image_url", "image_url": {"url": to_data_url(image_path)}})
        text = IMAGE_NOTE + "\n\n" + RAG_PROMPT.format(context=context)
    else:
        text = RAG_PROMPT.format(context=context)
    content.append({"type": "text", "text": text + f"\n\n【用户问题】\n{question}"})

    client = openai.OpenAI(api_key=SETTINGS.qwen_api_key, base_url=SETTINGS.qwen_base_url)
    resp = client.chat.completions.create(
        model=SETTINGS.qwen_vl_model,
        messages=[{"role": "user", "content": content}],
        temperature=0.2,
    )
    return resp.choices[0].message.content, hits
