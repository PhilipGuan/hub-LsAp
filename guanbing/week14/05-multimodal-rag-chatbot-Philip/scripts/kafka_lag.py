"""G5：观察消费组 lag（背压水位）。

lag = 分区最新 offset（high watermark） - 消费组已提交 offset。
lag 即「已入队但还没被 worker 处理完」的消息数，是「待解析文件数」的真实水位。

运行（项目根目录）：
    python scripts/kafka_lag.py
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from confluent_kafka import Consumer, TopicPartition

from core.config import SETTINGS


def main() -> None:
    topic = SETTINGS.kafka_topic_parse
    group = SETTINGS.kafka_group_id

    consumer = Consumer(
        {
            "bootstrap.servers": SETTINGS.kafka_bootstrap,
            "group.id": group,
            "enable.auto.commit": False,
        }
    )

    meta = consumer.list_topics(topic, timeout=10.0).topics[topic]
    partitions = sorted(meta.partitions.keys())

    print(f"topic={topic}  group={group}")
    print(f"{'partition':>9} {'committed':>10} {'end(high)':>10} {'lag':>8}")
    total = 0
    for p in partitions:
        tp = TopicPartition(topic, p)
        committed = consumer.committed([tp], timeout=10.0)[0].offset
        if committed < 0:                            # 该分区尚无提交（从未消费过）
            committed = 0
        _, high = consumer.get_watermark_offsets(tp, timeout=10.0)
        lag = max(high - committed, 0)
        total += lag
        print(f"{p:>9} {committed:>10} {high:>10} {lag:>8}")
    consumer.close()

    print(f"{'TOTAL':>9} {'':>10} {'':>10} {total:>8}")
    if total == 0:
        print("无积压：所有任务都已处理并提交 offset。")
    else:
        print(f"存在 {total} 条未处理（≈ worker 待解析任务数）。")


if __name__ == "__main__":
    main()
