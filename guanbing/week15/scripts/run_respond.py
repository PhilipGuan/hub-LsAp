#!/usr/bin/env python
"""分阶段 CLI：仅运行**进程2**（人设回应）。

不做情感识别——分支由 `--branch` 显式给定，用来单独验证人设与兜底。

用法：
    python scripts/run_respond.py "我上周为赶进度偷偷删了个测试用例。" --branch confession --lang zh
    python scripts/run_respond.py "I shipped 3 features this week." --branch pride --lang en
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

# 让脚本能 import 项目内的 core / openai_agents
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.schema import Branch  # noqa: E402
from openai_agents.orchestrator import respond  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description="仅运行进程2：人设回应（输出 reply）")
    parser.add_argument("text", help="用户输入文本")
    parser.add_argument(
        "--branch",
        required=True,
        choices=[b.value for b in Branch],
        help="路由分支（由进程1 的路由结果给出）",
    )
    parser.add_argument("--lang", default="en", choices=["en", "zh"], help="输出语言")
    args = parser.parse_args()

    reply = asyncio.run(respond(args.text, Branch(args.branch), args.lang))
    print(reply)


if __name__ == "__main__":
    main()
