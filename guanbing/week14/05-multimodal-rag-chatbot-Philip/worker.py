"""离线解析 worker：消费 Kafka -> MinerU 解析 -> 切块 -> 向量化 -> 入库 -> 更新状态。

为什么用 Kafka（教学锚点）：生产（上传）快、消费（MinerU 1 分钟/文件）慢，
Kafka 作为持久化缓冲吸收速度差；消费失败可重放（手动提交 offset）。

轻加固（G5）：
- 幂等：写向量前先按 db_id 清空旧向量，重投/重放不会产生重复。
- 失败重试：单条消息最多重试 worker_max_retries 次，间隔 worker_retry_backoff 秒。
- 背压观察：scripts/kafka_lag.py 查看消费组 lag。
"""
from __future__ import annotations

import json
import time
import traceback
from pathlib import Path

from core import db, store
from core.chunker import split_markdown
from core.config import SETTINGS
from core.embedder import embed_texts
from core.mq import consume_loop, make_consumer
from core.parser import parse_pdf

ZERO_CLIP = [0.0] * SETTINGS.clip_dim


def index_chunks(file_id: int, file_name: str, file_path: Path, chunks: list[str]) -> int:
    """向量化并写入 Milvus；幂等：先按 db_id 清空旧向量，再写入。返回写入条数。"""
    vectors = embed_texts(chunks)                    # 批量文本向量化

    rows = [
        {
            "db_id": file_id,
            "file_name": file_name,
            "file_path": str(file_path),
            "text": text[:8000],
            "image_paths": "",
            "text_vector": vec,
            "clip_text_vector": ZERO_CLIP,
            "clip_image_vector": ZERO_CLIP,
        }
        for text, vec in zip(chunks, vectors)
    ]
    # 幂等：同一事务内先清旧向量再写新向量（Milvus Lite 单进程独占，尽量少的持锁次数）
    return store.replace_chunks(file_id, rows)


def handle(payload: dict) -> None:
    file_id = payload["id"]
    file_name = payload["file_name"]
    file_path = Path(payload["file_path"])

    db.set_state(file_id, db.STATE_PARSING)          # 解析中

    md_path = parse_pdf(file_path, SETTINGS.processed_dir)
    chunks = split_markdown(md_path)

    n = index_chunks(file_id, file_name, file_path, chunks)
    db.set_state(file_id, db.STATE_DONE)             # 解析完成
    print(f"[worker] done: {file_name} | chunks={n}")


def handle_with_retry(payload: dict) -> None:
    """失败重试：最多 worker_max_retries 次，间隔 worker_retry_backoff 秒；仍失败则抛出。"""
    last_exc: Exception | None = None
    for attempt in range(1, SETTINGS.worker_max_retries + 1):
        try:
            handle(payload)
            return
        except Exception as e:                        # noqa: BLE001 - 演示：统一重试
            last_exc = e
            print(f"[worker] 第 {attempt}/{SETTINGS.worker_max_retries} 次失败: {e}")
            traceback.print_exc()
            if attempt < SETTINGS.worker_max_retries:
                time.sleep(SETTINGS.worker_retry_backoff)
    assert last_exc is not None
    raise last_exc


def main() -> None:
    consumer = make_consumer()
    print(f"[worker] consuming topic={SETTINGS.kafka_topic_parse} ...")
    for msg in consume_loop(consumer, SETTINGS.kafka_topic_parse):
        payload = json.loads(msg.value().decode("utf-8"))
        print(f"[worker] task received: {payload}")
        try:
            handle_with_retry(payload)
            consumer.commit(msg)                     # 成功 -> 提交 offset
        except Exception:
            traceback.print_exc()
            db.set_state(payload.get("id"), db.STATE_FAILED, error=traceback.format_exc()[-2000:])
            # 重试耗尽后提交，避免坏消息卡住整个分区；生产可改为死信队列 + 人工介入
            consumer.commit(msg)


if __name__ == "__main__":
    main()
