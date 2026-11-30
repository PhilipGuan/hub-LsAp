"""集中配置：唯一事实源。

- 读取仓库根目录的 .env（唯一根 .env），支持 MMRAG_ENV_FILE 显式覆盖。
- 各模块通过 load_settings() 拿配置，显式传参，不修改全局环境变量。
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

# 项目根目录（core/config.py -> core -> 项目根）
PROJECT_DIR = Path(__file__).resolve().parent.parent


def _find_env_file() -> Path | None:
    explicit = os.getenv("MMRAG_ENV_FILE")
    if explicit and Path(explicit).exists():
        return Path(explicit)
    local = PROJECT_DIR / ".env"
    if local.exists():
        return local
    # 向上找仓库根 .env
    for parent in PROJECT_DIR.parents:
        candidate = parent / ".env"
        if candidate.exists():
            return candidate
    return None


ENV_FILE = _find_env_file()
if ENV_FILE:
    load_dotenv(ENV_FILE, override=False)


def _get(key: str, default: str = "") -> str:
    return os.getenv(key, default)


@dataclass(frozen=True)
class Settings:
    """所有可调参数集中于此。"""

    # Kafka
    kafka_bootstrap: str
    kafka_topic_parse: str
    kafka_group_id: str

    # Qwen / DashScope
    qwen_api_key: str
    qwen_base_url: str
    qwen_vl_model: str
    qwen_embedding_model: str
    qwen_embedding_dim: int

    # MinerU 4.x（子命令式 CLI：mineru-kit parse）
    mineru_cmd: str
    mineru_tier: str
    mineru_timeout: int

    # worker 轻加固
    worker_max_retries: int
    worker_retry_backoff: int

    # 存储
    data_dir: Path
    milvus_collection: str

    # CLIP（G4 可选）
    clip_model: str
    clip_dim: int

    # ---- 派生路径 ----
    @property
    def pdf_dir(self) -> Path:
        return self.data_dir / "pdf"

    @property
    def processed_dir(self) -> Path:
        """MinerU 解析产物（md + images）落盘目录。"""
        return self.data_dir / "processed"

    @property
    def db_path(self) -> Path:
        return self.data_dir / "db.db"

    @property
    def milvus_uri(self) -> str:
        """Milvus Lite：指向本地文件，零运维。"""
        return str(self.data_dir / "milvus.db")

    def ensure_dirs(self) -> None:
        for d in (self.data_dir, self.pdf_dir, self.processed_dir):
            d.mkdir(parents=True, exist_ok=True)


def load_settings() -> Settings:
    settings = Settings(
        kafka_bootstrap=_get("KAFKA_BOOTSTRAP", "localhost:9092"),
        kafka_topic_parse=_get("KAFKA_TOPIC_PARSE", "rag-parse-task"),
        kafka_group_id=_get("KAFKA_GROUP_ID", "rag-parse-worker"),
        qwen_api_key=_get("QWEN_API_KEY"),
        qwen_base_url=_get("QWEN_BASE_URL", "https://dashscope-intl.aliyuncs.com/compatible-mode/v1"),
        qwen_vl_model=_get("QWEN_VL_MODEL", "qwen3-vl-plus"),
        qwen_embedding_model=_get("QWEN_EMBEDDING_MODEL", "text-embedding-v4"),
        qwen_embedding_dim=int(_get("QWEN_EMBEDDING_DIMENSIONS", "1024")),
        mineru_cmd=_get("MINERU_CMD", "mineru-kit"),
        mineru_tier=_get("MINERU_TIER", "basic"),
        mineru_timeout=int(_get("MINERU_TIMEOUT", "600")),
        worker_max_retries=int(_get("WORKER_MAX_RETRIES", "3")),
        worker_retry_backoff=int(_get("WORKER_RETRY_BACKOFF", "5")),
        data_dir=PROJECT_DIR / "data",
        milvus_collection=_get("MILVUS_COLLECTION", "rag_multimodal"),
        clip_model=_get("CLIP_MODEL", "jinaai/jina-clip-v2"),
        clip_dim=int(_get("CLIP_DIM", "1024")),
    )
    settings.ensure_dirs()
    return settings


SETTINGS = load_settings()
