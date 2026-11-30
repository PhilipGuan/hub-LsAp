"""MinerU 文档解析封装：pdf -> markdown（含图片）。

适配 MinerU 4.x 子命令式 CLI：
    mineru-kit parse <pdf> -o <out_root> -p all --tier <tier> -f zip
产出 <out_root>/<文件名去后缀>.zip，zip 内为扁平结构：
    images/*.jpg + markdown.md + middle_json.json + structured_content.json
本模块负责解压并返回 markdown.md 路径；图片以相对路径 images/xxx.jpg 引用，
会被 chunker._fix_image_paths 自动改写为绝对路径。
"""
from __future__ import annotations

import glob
import shutil
import subprocess
import zipfile
from pathlib import Path

from core.config import SETTINGS


def parse_pdf(pdf_path: Path, out_root: Path) -> Path:
    """调用 MinerU 4.x 把 pdf 解析为 markdown，返回 md 文件路径。"""
    pdf_path = Path(pdf_path)
    out_root = Path(out_root)
    doc_out = out_root / pdf_path.stem

    cmd = [
        SETTINGS.mineru_cmd, "parse", str(pdf_path),
        "-o", str(out_root),
        "-p", "all",
        "--tier", SETTINGS.mineru_tier,
        "-f", "zip",
    ]
    print(f"[mineru] $ {' '.join(cmd)}")
    result = subprocess.run(
        cmd,
        check=False,
        timeout=SETTINGS.mineru_timeout,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    if result.returncode != 0:
        raise RuntimeError(f"MinerU 解析失败(rc={result.returncode}):\n{result.stdout[-2000:]}")

    zip_path = out_root / f"{pdf_path.stem}.zip"
    if not zip_path.exists():
        raise FileNotFoundError(f"MinerU 未产出 zip，预期路径：{zip_path}")

    # 解压到 <out_root>/<stem>/（先清理旧产物，避免脏数据）
    if doc_out.exists():
        shutil.rmtree(doc_out)
    doc_out.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path) as zf:
        zf.extractall(doc_out)

    md_files = sorted(glob.glob(str(doc_out / "**" / "*.md"), recursive=True))
    if not md_files:
        raise FileNotFoundError(f"MinerU 未产出 markdown，目录：{doc_out}")
    return Path(md_files[0])
