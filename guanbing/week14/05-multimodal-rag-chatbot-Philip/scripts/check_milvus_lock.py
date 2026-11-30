"""回归测试：验证 Milvus Lite「单进程独占」锁被正确释放（用完即关）。

背景（见 设计.md §9）：
Milvus Lite 对 data/milvus.db 加排他文件锁，同一时刻仅一个进程可打开。
关键坑：`MilvusClient.close()` 只关 gRPC 连接，**不释放**该 flock；锁被 pymilvus
内部 server_manager 缓存的 MilvusLite 实例持有，只有显式 `release_server()` 或
进程退出才释放。历史上因此导致 worker（写）与 Streamlit（读）互相占锁，报
`Open local milvus failed / another process holds the lock`。

本测试用「临时 data 目录」隔离，断言两个不变式：
  1) 本进程 store.milvus_session() 结束后，一个全新进程能立即打开同一个库
     —— 证明「用完即关」真的释放了锁（修复回归点）；
  2) 另一进程短暂持锁期间，本进程能靠重试拿到锁，而不是直接失败。

运行（项目根目录）：
    python scripts/check_milvus_lock.py
"""
from __future__ import annotations

import logging
import subprocess
import sys
import tempfile
import time
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import core.store as store  # noqa: E402
from core.config import SETTINGS  # noqa: E402

# 锁争用重试期间 milvus_lite 会打一堆 traceback 日志，此处仅用于「预期内」的测试，静音之
logging.getLogger("milvus_lite").setLevel(logging.CRITICAL)


def _open_in_child(uri: str, timeout: float = 60.0) -> tuple[bool, str]:
    """在全新子进程中尝试打开 uri，返回 (是否成功, 输出)。"""
    code = (
        "import sys\n"
        "from pymilvus import MilvusClient\n"
        "try:\n"
        f"    c = MilvusClient(uri={uri!r})\n"
        "    c.close()\n"
        "    print('OPEN_OK')\n"
        "except Exception as e:\n"
        "    print('OPEN_FAIL', type(e).__name__, e)\n"
        "    sys.exit(2)\n"
    )
    r = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    return r.returncode == 0, (r.stdout + r.stderr).strip()


def main() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        # 用临时 data 目录隔离，避免受本机真实 worker / Streamlit 影响
        store.SETTINGS = replace(SETTINGS, data_dir=Path(tmp))
        uri = store.SETTINGS.milvus_uri

        # 不变式 1：本进程用完即关 -> 其他进程可立即打开
        with store.milvus_session() as client:
            client.has_collection(store.SETTINGS.milvus_collection)
        ok, out = _open_in_child(uri)
        if not ok:
            print("FAIL 不变式1：本进程会话结束（close）后，子进程仍无法打开库 —— 锁未释放")
            print(out)
            sys.exit(1)
        print("PASS 不变式1：会话结束后，另一进程可立即打开同一库（锁已释放）")

        # 不变式 2：别人短暂持锁时，本进程靠重试仍能成功
        holder = (
            "import sys, time\n"
            "from pymilvus import MilvusClient\n"
            f"c = MilvusClient(uri={uri!r})\n"
            "print('LOCKED', flush=True)\n"  # 明确告知「已拿到锁」
            "time.sleep(3.0)\n"             # 持有但不在进程内释放（模拟旧版常驻连接）
        )
        p = subprocess.Popen([sys.executable, "-c", holder], stdout=subprocess.PIPE, text=True)
        assert p.stdout is not None
        got = p.stdout.readline().strip()   # 阻塞等子进程确认已持锁
        if got != "LOCKED":
            print(f"FAIL 不变式2：持锁子进程未就绪（收到 {got!r}）")
            p.wait()
            sys.exit(1)

        t0 = time.time()
        with store.milvus_session() as client:
            client.has_collection(store.SETTINGS.milvus_collection)
        cost = time.time() - t0
        p.wait()
        if cost < 1.0:
            print(f"FAIL 不变式2：未发生等待（{cost:.2f}s），说明锁未真正被占用，测试无效")
            sys.exit(1)
        print(f"PASS 不变式2：锁被占用期间仍成功打开（重试等待 {cost:.1f}s）")

    print("OK：Milvus Lite 并发回归通过（用完即关 + 重试有效）。")


if __name__ == "__main__":
    main()
