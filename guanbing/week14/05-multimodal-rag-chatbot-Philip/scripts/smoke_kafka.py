"""G0/G1 冒烟测试：验证 Kafka 链路（生产 5 条 -> 消费回来）。

运行（项目根目录）：
    python scripts/smoke_kafka.py
"""
from __future__ import annotations

import json
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from confluent_kafka import Consumer, Producer

from core.config import SETTINGS

TOPIC = "smoke-test"
N = 5


def main() -> None:
    producer = Producer({"bootstrap.servers": SETTINGS.kafka_bootstrap})
    for i in range(N):
        producer.produce(
            TOPIC, key=str(i), value=json.dumps({"i": i, "msg": f"hello-{i}"}).encode("utf-8")
        )
    producer.flush()
    print(f"[produce] 已发送 {N} 条到 topic={TOPIC}")

    consumer = Consumer(
        {
            "bootstrap.servers": SETTINGS.kafka_bootstrap,
            "group.id": f"smoke-{uuid.uuid4().hex[:8]}",
            "auto.offset.reset": "earliest",
        }
    )
    consumer.subscribe([TOPIC])

    got = 0
    while got < N:
        msg = consumer.poll(2.0)
        if msg is None:
            continue
        if msg.error():
            print(f"[consume] error: {msg.error()}")
            continue
        print(
            f"[consume] partition={msg.partition()} offset={msg.offset()} value={msg.value().decode()}"
        )
        got += 1
    consumer.close()
    print("OK：Kafka 生产/消费闭环打通")


if __name__ == "__main__":
    main()
