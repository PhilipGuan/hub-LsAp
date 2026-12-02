#!/usr/bin/env python
"""分阶段 CLI：仅运行**进程1**（情感识别）。

用法：
    python scripts/run_sentiment.py "我上周为赶进度偷偷删了个测试用例，评审时也没说。"
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

# 让脚本能 import 项目内的 core / openai_agents
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from openai_agents.orchestrator import analyze  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description="仅运行进程1：情感识别（输出 EmotionResult）")
    parser.add_argument("text", help="用户输入文本")
    args = parser.parse_args()

    emotion = asyncio.run(analyze(args.text))
    print(json.dumps(emotion.model_dump(), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
