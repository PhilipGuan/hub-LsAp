"""Milvus Lite 向量库：零运维（本地文件），API 与 Milvus 服务端一致。

一条记录 = 一个 chunk：
- text_vector：Qwen 文本向量（文->文 检索）
- clip_text_vector / clip_image_vector：CLIP 文/图向量（文->图 检索，G4 打开）

关于并发（重要）：
Milvus Lite 对同一个 data/milvus.db 加「排他文件锁」，同一时刻只允许一个进程打开。
而 Kafka 架构下 worker（写）与 Streamlit（读）是两个进程，若客户端长期常驻就会互相
占锁 -> 打开失败（Open local milvus failed）。

因此这里统一采用「用完即关」的短事务：打开 -> 确保集合 -> 操作 -> 关闭并
**显式释放锁**，并在打开时对锁争用做重试。任何时刻只有一个进程短暂持锁。

⚠️ 关键坑：`MilvusClient.close()` 只关闭 gRPC 连接，**不会**释放 milvus_lite 对
data 目录的排他 flock；锁被 pymilvus 内部 server_manager 缓存的 MilvusLite 实例
持有，只有 `release_server()`（或进程退出）才会 `db.close()` 释放。所以会话结束时
必须显式 `release_server()`，否则 worker 会长期独占、Streamlit 永远打不开。
"""
from __future__ import annotations

import time
from contextlib import contextmanager
from typing import Iterator

from pymilvus import DataType, MilvusClient

from core.config import SETTINGS

# 打开库遇到「被另一个进程占用」时的重试参数
_OPEN_RETRIES = 10
_OPEN_BACKOFF = 0.5  # 秒


def _open_client() -> MilvusClient:
    """打开 Milvus Lite；若锁被另一进程占用则重试，直到拿到锁或超过重试次数。"""
    last: Exception | None = None
    for _ in range(_OPEN_RETRIES):
        try:
            return MilvusClient(uri=SETTINGS.milvus_uri)
        except Exception as e:  # noqa: BLE001 - 锁争用时 DataDirLockedError 会被包成 ConnectionConfigException
            msg = str(e).lower()
            if "lock" not in msg and "open local milvus failed" not in msg:
                raise
            last = e
            time.sleep(_OPEN_BACKOFF)
    assert last is not None
    raise last


def _is_local_lite() -> bool:
    """是否为 Milvus Lite 本地文件模式（而非 Milvus 服务端）。"""
    return not SETTINGS.milvus_uri.startswith(("http://", "https://", "tcp://"))


def _release_local_server() -> None:
    """显式释放 Milvus Lite 对 data 目录的排他锁。

    `MilvusClient.close()` 只关 gRPC 连接，锁仍被 server_manager 缓存的 MilvusLite
    实例持有；只有 release_server()（内部 db.close()）才会真正释放 flock。不释放的
    直接后果：worker 会长期独占，Streamlit 报 `Open local milvus failed`。
    """
    if not _is_local_lite():
        return
    try:
        from milvus_lite.server_manager import server_manager_instance

        server_manager_instance.release_server(SETTINGS.milvus_uri)
    except Exception:  # noqa: BLE001 - 释放失败不应影响主流程；进程退出时 atexit 兜底
        pass


@contextmanager
def milvus_session() -> Iterator[MilvusClient]:
    """短事务：打开库 -> 确保集合可用 -> yield -> 关闭并释放锁。"""
    client = _open_client()
    try:
        _ensure_collection(client)
        yield client
    finally:
        client.close()
        _release_local_server()  # close() 不释放 flock，必须显式释放


def _ensure_collection(client: MilvusClient) -> None:
    name = SETTINGS.milvus_collection
    if not client.has_collection(name):
        schema = client.create_schema(auto_id=True, enable_dynamic_field=False)
        schema.add_field("pk", DataType.INT64, is_primary=True)
        schema.add_field("db_id", DataType.INT64)
        schema.add_field("file_name", DataType.VARCHAR, max_length=512)
        schema.add_field("file_path", DataType.VARCHAR, max_length=1024)
        schema.add_field("text", DataType.VARCHAR, max_length=8192)
        schema.add_field("image_paths", DataType.VARCHAR, max_length=4096)
        schema.add_field("text_vector", DataType.FLOAT_VECTOR, dim=SETTINGS.qwen_embedding_dim)
        schema.add_field("clip_text_vector", DataType.FLOAT_VECTOR, dim=SETTINGS.clip_dim)
        schema.add_field("clip_image_vector", DataType.FLOAT_VECTOR, dim=SETTINGS.clip_dim)

        index_params = client.prepare_index_params()
        for field in ("text_vector", "clip_text_vector", "clip_image_vector"):
            index_params.add_index(field_name=field, index_type="AUTOINDEX", metric_type="COSINE")

        client.create_collection(collection_name=name, schema=schema, index_params=index_params)

    # 集合重开后可能处于 released 状态，search 前必须 load（幂等：已加载则跳过）
    state = str(client.get_load_state(collection_name=name).get("state", "")).lower()
    if "loaded" not in state or "not" in state:
        client.load_collection(name)


_OUTPUT_FIELDS = ["text", "db_id", "file_name", "file_path", "image_paths"]


def replace_chunks(db_id: int, rows: list[dict]) -> int:
    """幂等写入：同一事务内先按 db_id 清空旧向量，再写入新向量。返回写入条数。"""
    with milvus_session() as client:
        client.delete(collection_name=SETTINGS.milvus_collection, filter=f"db_id == {db_id}")
        if rows:
            client.insert(collection_name=SETTINGS.milvus_collection, data=rows)
    return len(rows)


def insert_chunks(rows: list[dict]) -> int:
    if not rows:
        return 0
    with milvus_session() as client:
        return client.insert(collection_name=SETTINGS.milvus_collection, data=rows)


def search_text(vector: list[float], topk: int = 5) -> list[dict]:
    """文->文 检索。"""
    with milvus_session() as client:
        res = client.search(
            collection_name=SETTINGS.milvus_collection,
            data=[vector],
            anns_field="text_vector",
            limit=topk,
            output_fields=_OUTPUT_FIELDS,
        )
    return res[0] if res else []


def search_image(vector: list[float], topk: int = 5) -> list[dict]:
    """文->图 检索（query 的 CLIP 文本向量 vs 图片向量）。"""
    with milvus_session() as client:
        res = client.search(
            collection_name=SETTINGS.milvus_collection,
            data=[vector],
            anns_field="clip_image_vector",
            limit=topk,
            output_fields=_OUTPUT_FIELDS,
        )
    return res[0] if res else []


def delete_by_db_id(db_id: int) -> None:
    with milvus_session() as client:
        client.delete(collection_name=SETTINGS.milvus_collection, filter=f"db_id == {db_id}")
