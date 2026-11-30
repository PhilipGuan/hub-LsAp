"""Markdown 切块：按标题优先切分，并把图片引用改写为绝对路径（便于前端渲染）。"""
from __future__ import annotations

import re
from pathlib import Path

_IMG_RE = re.compile(r"!\[.*?\]\((.*?)\)")
_HEADING_SPLIT = re.compile(r"\n(?=#{1,6}\s)")


def _fix_image_paths(text: str, md_dir: Path) -> str:
    def _repl(m: re.Match) -> str:
        raw = m.group(1).strip()
        if raw.startswith(("http://", "https://", "data:", "/")):
            return m.group(0)
        return f"![]({(md_dir / raw).resolve()})"

    return _IMG_RE.sub(_repl, text)


def split_markdown(md_path: Path, chunk_size: int = 800) -> list[str]:
    """返回 chunk 列表。图片引用已就地改写为绝对路径。"""
    md_path = Path(md_path)
    md_dir = md_path.parent
    text = md_path.read_text(encoding="utf-8")

    blocks = [b.strip() for b in _HEADING_SPLIT.split(text) if b.strip()]
    chunks: list[str] = []
    buf = ""
    for block in blocks:
        if not buf:
            buf = block
        elif len(buf) + len(block) <= chunk_size:
            buf = f"{buf}\n\n{block}"
        else:
            chunks.append(buf)
            buf = block
    if buf:
        chunks.append(buf)

    return [_fix_image_paths(c, md_dir) for c in chunks]
