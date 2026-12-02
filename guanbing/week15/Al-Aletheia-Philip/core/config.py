"""配置层：.env 查找、模型设置、路由阈值。

设计原则（沿用既有范式）：
- 只 **产出** 配置，绝不改写 ``os.environ``，避免模块间污染；
- Key 缺失时直接报错，报错信息只说"缺什么"，不回显任何密钥。
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv


class ConfigError(RuntimeError):
    """配置缺失时抛出。"""


def find_up(filename: str) -> Path | None:
    """从当前工作目录逐级向上查找文件，返回第一个命中的绝对路径。"""
    here = Path.cwd().resolve()
    for p in [here, *here.parents]:
        if (p / filename).exists():
            return p / filename
    return None


def load_env() -> Path:
    """.env 逐级向上查找并加载；找不到直接报错。"""
    env_path = find_up(".env")
    if env_path is None:
        raise ConfigError(
            "没找到 .env：请在项目目录或仓库根目录放置 .env（可从 .env.example 复制）"
        )
    load_dotenv(env_path, override=False)
    return env_path


def redact(p: str | Path) -> str:
    """把家目录替换成 ~，避免把本机用户名 / 绝对路径写进输出。"""
    return str(p).replace(str(Path.home()), "~")


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


# provider -> (key_var, base_var, 默认 base_url, 默认 model)
_PROVIDERS: dict[str, tuple[str, str, str, str]] = {
    "deepseek": (
        "DEEPSEEK_API_KEY",
        "DEEPSEEK_BASE_URL",
        "https://api.deepseek.com/v1",
        "deepseek-v4-flash",
    ),
    "qwen": (
        "QWEN_API_KEY",
        "QWEN_BASE_URL",
        "https://dashscope-intl.aliyuncs.com/compatible-mode/v1",
        "qwen-plus",
    ),
}


@dataclass(frozen=True)
class LLMSettings:
    """一次 LLM 接入所需的全部信息（provider 无关）。"""

    provider: str
    model: str
    api_key: str
    base_url: str

    def describe(self) -> str:
        """脱敏描述，可直接打印 / 写进日志。"""
        return f"provider={self.provider} model={self.model} base_url={self.base_url}"


def get_settings(provider: str, model: str | None = None) -> LLMSettings:
    """按 provider（+ 可选 model 覆盖）组装模型设置。不改写 os.environ。"""
    load_env()
    provider = provider.strip().lower()
    if provider not in _PROVIDERS:
        raise ConfigError(f"不支持的 provider={provider!r}，可选：{sorted(_PROVIDERS)}")

    key_var, base_var, default_base, default_model = _PROVIDERS[provider]
    api_key = _env(key_var)
    if not api_key:
        raise ConfigError(f"环境变量 {key_var} 未配置（请检查 .env）")

    model_var = base_var.replace("_BASE_URL", "_MODEL")
    return LLMSettings(
        provider=provider,
        model=model or _env(model_var) or default_model,
        api_key=api_key,
        base_url=_env(base_var) or default_base,
    )


def get_sentiment_settings() -> LLMSettings:
    """进程1 情感识别：默认 deepseek-v4-flash（快且便宜）。"""
    return get_settings(
        _env("ALETHEIA_SENTIMENT_PROVIDER") or "deepseek",
        _env("ALETHEIA_SENTIMENT_MODEL") or "deepseek-v4-flash",
    )


def get_writer_settings() -> LLMSettings:
    """进程2 人设写作：默认 deepseek-chat（质量优先）。"""
    return get_settings(
        _env("ALETHEIA_WRITER_PROVIDER") or "deepseek",
        _env("ALETHEIA_WRITER_MODEL") or "deepseek-chat",
    )


def get_fallback_settings() -> LLMSettings | None:
    """兜底模型设置；未配置返回 None（由调用方决定是否启用）。"""
    provider = _env("ALETHEIA_FALLBACK_PROVIDER")
    if not provider:
        return None
    return get_settings(provider, _env("ALETHEIA_FALLBACK_MODEL") or None)


@dataclass(frozen=True)
class RouteConfig:
    """路由阈值。"""

    confidence_threshold: float = 0.6
    intensity_threshold: float = 0.4
    family_threshold: float = 0.5

    @classmethod
    def from_env(cls) -> "RouteConfig":
        load_env()

        def _f(name: str, default: float) -> float:
            raw = _env(name)
            try:
                return float(raw) if raw else default
            except ValueError:
                return default

        return cls(
            confidence_threshold=_f("ALETHEIA_CONFIDENCE_THRESHOLD", 0.6),
            intensity_threshold=_f("ALETHEIA_INTENSITY_THRESHOLD", 0.4),
            family_threshold=_f("ALETHEIA_FAMILY_THRESHOLD", 0.5),
        )
