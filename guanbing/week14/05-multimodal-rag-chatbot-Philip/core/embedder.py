"""向量化：
- 文本：Qwen text-embedding-v4（DashScope OpenAI 兼容接口）—— Q7 选定。
- 跨模态（G4 可选）：本地 CLIP，文本/图片同一向量空间，用于「文->图」检索。
"""
from __future__ import annotations

import openai

from core.config import SETTINGS

# DashScope embedding 单次批量上限较小，分批调用
_BATCH = 10


def _client() -> openai.OpenAI:
    return openai.OpenAI(api_key=SETTINGS.qwen_api_key, base_url=SETTINGS.qwen_base_url)


def embed_texts(texts: list[str]) -> list[list[float]]:
    """批量文本向量化，返回顺序与输入一致。"""
    if not texts:
        return []
    client = _client()
    vectors: list[list[float]] = []
    for i in range(0, len(texts), _BATCH):
        part = texts[i : i + _BATCH]
        resp = client.embeddings.create(model=SETTINGS.qwen_embedding_model, input=part)
        vectors.extend([list(d.embedding) for d in sorted(resp.data, key=lambda x: x.index)])
    return vectors


def embed_text(text: str) -> list[float]:
    return embed_texts([text])[0]


# ---------------- CLIP（G4 可选）----------------
_clip = None


def _get_clip():
    global _clip
    if _clip is None:
        from sentence_transformers import SentenceTransformer  # 延迟导入，避免非 G4 场景强依赖

        _clip = SentenceTransformer(
            SETTINGS.clip_model, trust_remote_code=True, truncate_dim=SETTINGS.clip_dim
        )
    return _clip


def embed_clip_text(text: str) -> list[float]:
    return list(_get_clip().encode(text, normalize_embeddings=True))


def embed_clip_image(image_path: str) -> list[float]:
    return list(_get_clip().encode(image_path, normalize_embeddings=True))
