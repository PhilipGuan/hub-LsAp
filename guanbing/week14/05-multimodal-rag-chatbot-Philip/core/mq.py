"""Kafka 生产者 / 消费者封装（confluent-kafka）。

Kafka 教学锚点：
- Topic：消息按类别写入的「日志」，这里 = 待解析任务队列。
- Partition：并行单位；用 key（文件 id）决定进哪个分区，同一文件保证有序。
- offset：位移；本消费者关闭自动提交，解析成功后再 commit，失败可重放。
"""
from __future__ import annotations

import json
from typing import Any, Iterator

from confluent_kafka import Consumer, KafkaError, Producer

from core.config import SETTINGS


def make_producer() -> Producer:
    return Producer({"bootstrap.servers": SETTINGS.kafka_bootstrap})


def send_parse_task(payload: dict[str, Any]) -> None:
    """把待解析文件信息投递到解析 topic（生产者快，不阻塞）。"""
    producer = make_producer()
    producer.produce(
        SETTINGS.kafka_topic_parse,
        key=str(payload.get("id", "")),
        value=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
    )
    producer.flush()


def make_consumer() -> Consumer:
    return Consumer(
        {
            "bootstrap.servers": SETTINGS.kafka_bootstrap,
            "group.id": SETTINGS.kafka_group_id,
            # 首次消费从最早开始，便于观察「积压后重放」
            "auto.offset.reset": "earliest",
            # 手动提交：至少一次语义，解析失败可重放
            "enable.auto.commit": False,
        }
    )


def consume_loop(consumer: Consumer, topic: str) -> Iterator[Any]:
    """不断 poll，产出原始消息对象（调用方负责 commit）。"""
    consumer.subscribe([topic])
    while True:
        msg = consumer.poll(1.0)
        if msg is None:
            continue
        if msg.error():
            if msg.error().code() == KafkaError._PARTITION_EOF:
                continue
            print(f"[consumer] error: {msg.error()}")
            continue
        yield msg
