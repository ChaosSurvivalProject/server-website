"""平台级模型配置的“生效值解析”（FLPR-85 / 2026-12-01 调整）。

职责：把 ``model_selections`` → ``model_configs`` → ``model_providers`` 解析成
对话 / 嵌入客户端可直接使用的运行时配置。

2026-12-01 起客服**不再回退 .env 的模型配置**：平台选用为空 / 损坏时返回
``source="unconfigured"`` 的空壳配置（model/base_url/api_key 为空、configured=False），
由 kb.py 据此拒绝对话并在客服设置页展示「模型未配置」警告。.env 的 KB_CHAT_* /
KB_EMBED_* 仅作为历史兼容的构造入参保留（env_chat_config / env_embed_config），
但运行时解析链路不再使用它——必须在后台「模型配置」建 provider + 模型并在
「客服设置」选用后，智能客服才可用。

本模块**不依赖 FastAPI / kb.py**，只依赖 config + database + secret_crypto，
因此 ai_models 路由、kb_llm、kb_ingest、kb_index、kb_retrieve 都能安全复用，
不构成循环导入。

安全红线：明文 api_key 只在内存中短暂存在，绝不进 DB / 日志 / 响应。
"""
import json
import logging
from dataclasses import dataclass, field
from typing import Any, Optional

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from . import secret_crypto
from .config import KB
from .database import ModelConfig, ModelProvider

logger = logging.getLogger("uvicorn.error")

CHAT_SELECTION_KEY = "chatModelConfigId"
EMBED_SELECTION_KEY = "embedModelConfigId"

# 上游识别用请求头：对话与 Embedding 客户端统一携带，便于网关/上游按调用方区分。
# User-Agent 必须显式覆盖：OpenAI SDK 默认发 "AsyncOpenAI/Python x.y.z"，
# 部分网关（如 WorkBuddy 路由面板）按 UA 的 product 段显示客户端名。
# 值固定为客户端标识，不含任何凭据；如需改名只改这里（两处客户端共用）。
CLIENT_ID_HEADERS: dict[str, str] = {
    "X-Client": "XqlyClient",
    "User-Agent": "XqlyClient/1.0",
}

REASONING_EFFORT_VALUES = ("off", "low", "high", "max")
DEFAULT_REASONING_EFFORT = "high"


# ── 运行时配置对象 ────────────────────────────────────────────────


@dataclass(frozen=True)
class ChatRuntimeConfig:
    """对话模型生效配置。source=platform（后台选用）| unconfigured（未选用）。"""

    model: str
    base_url: str
    api_key: str
    extra_body: dict[str, Any] = field(default_factory=dict)
    max_output_tokens: int = 0
    reasoning_effort: str = DEFAULT_REASONING_EFFORT
    context_window: int = 0          # 仅展示/校验，0 = 未知
    provider_id: int = 0             # 缓存分档键（0 = 未选用）
    config_id: int = 0               # 当前选用的 model_configs.id（0 = 未选用）
    source: str = "unconfigured"
    configured: bool = False         # False = 未选用平台模型，智能客服不可用


@dataclass(frozen=True)
class EmbedRuntimeConfig:
    """嵌入模型生效配置。source=platform（后台选用）| unconfigured（未选用）。"""

    model: str
    base_url: str
    api_key: str
    dimension: int = 0
    provider_id: int = 0
    config_id: int = 0
    source: str = "unconfigured"
    configured: bool = False         # False = 未选用平台模型，向量检索不可用


# ── param 归一化（路由校验与运行时解析共用同一口径） ───────────────


def normalize_reasoning_effort(value: str | None) -> str:
    v = (value or "").strip().lower()
    return v if v in REASONING_EFFORT_VALUES else DEFAULT_REASONING_EFFORT


def _as_positive_int(value: Any, default: int) -> int:
    try:
        n = int(value)
    except (TypeError, ValueError):
        return default
    return n if n > 0 else default


def normalize_chat_param(param: dict[str, Any] | None) -> dict[str, Any]:
    """chat 模型 param：contextWindow / maxOutputTokens / reasoningEffort / extraBody。

    缺省值取 .env 的平台默认（max_output_tokens / chat_reasoning_effort /
    chat_extra_body）；contextWindow 无 .env 对应项，缺省 0（未知，仅展示）。
    """
    p = param if isinstance(param, dict) else {}
    extra = p.get("extraBody")
    if not isinstance(extra, dict):
        extra = dict(KB.chat_extra_body)
    return {
        "contextWindow": _as_positive_int(p.get("contextWindow"), 0),
        "maxOutputTokens": _as_positive_int(p.get("maxOutputTokens"), KB.max_output_tokens),
        "reasoningEffort": normalize_reasoning_effort(p.get("reasoningEffort")),
        "extraBody": dict(extra),
    }


def normalize_embed_param(param: dict[str, Any] | None) -> dict[str, Any]:
    """embed 模型 param：dimension（缺省回落 .env 的 KB_EMBED_DIM）。"""
    p = param if isinstance(param, dict) else {}
    return {"dimension": _as_positive_int(p.get("dimension"), KB.embed_dim)}


def _parse_json_param(raw: str | None) -> dict[str, Any]:
    if not raw:
        return {}
    try:
        obj = json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        logger.warning("模型配置 param 不是合法 JSON，按空配置回落默认值")
        return {}
    return obj if isinstance(obj, dict) else {}


# ── kb_settings 读写（不 import kb.py，避免循环依赖） ─────────────


async def get_kb_setting(db: AsyncSession, key: str) -> Optional[str]:
    row = (await db.execute(text("SELECT value FROM kb_settings WHERE key = :k"), {"k": key})).first()
    return row[0] if row else None


async def set_kb_setting(db: AsyncSession, key: str, value) -> None:
    await db.execute(
        text(
            "INSERT INTO kb_settings(key, value) VALUES(:k, :v) "
            "ON CONFLICT(key) DO UPDATE SET value = :v"
        ),
        {"k": key, "v": str(value)},
    )


async def del_kb_setting(db: AsyncSession, key: str) -> None:
    await db.execute(text("DELETE FROM kb_settings WHERE key = :k"), {"k": key})


def _selection_id(raw: Optional[str]) -> int:
    try:
        return int((raw or "").strip())
    except (TypeError, ValueError):
        return 0


# ── .env 回落（与改造前完全一致） ─────────────────────────────────


def env_chat_config(effort: str = "", model: str = "", response_effort: str = "") -> ChatRuntimeConfig:
    """构造 .env 口径的对话配置（仅保留兼容：kb_llm/kb_ingest 无 runtime 时的旧兜底）。

    ⚠️ 运行时客服链路不再调用本函数——`resolve_chat_config` 未选用时返回
    `unconfigured_chat_config()`。保留本函数只为个别无 db 上下文的工具调用。
    """
    chosen_model = (model or "").strip() or KB.chat_model
    chosen_effort = normalize_reasoning_effort(
        (effort or "").strip() or response_effort or KB.chat_reasoning_effort
    )
    return ChatRuntimeConfig(
        model=chosen_model,
        base_url=KB.chat_base_url,
        api_key=KB.chat_api_key,
        extra_body=dict(KB.chat_extra_body),
        max_output_tokens=KB.max_output_tokens,
        reasoning_effort=chosen_effort,
        context_window=0,
        provider_id=0,
        config_id=0,
        source="env",
        configured=True,  # .env 口径对旧工具调用仍视作可用；客服链路不走这里
    )


def env_embed_config() -> EmbedRuntimeConfig:
    """构造 .env 口径的嵌入配置（仅保留兼容；客服运行时不走这里）。"""
    return EmbedRuntimeConfig(
        model=KB.embed_model,
        base_url=KB.embed_base_url,
        api_key=KB.embed_api_key,
        dimension=KB.embed_dim,
        provider_id=0,
        config_id=0,
        source="env",
        configured=True,
    )


def unconfigured_chat_config() -> ChatRuntimeConfig:
    """平台模型未选用：空壳配置，configured=False。客服据此拒绝服务并提示未配置。"""
    return ChatRuntimeConfig(
        model="", base_url="", api_key="", extra_body={},
        max_output_tokens=0, reasoning_effort=DEFAULT_REASONING_EFFORT,
        context_window=0, provider_id=0, config_id=0,
        source="unconfigured", configured=False,
    )


def unconfigured_embed_config() -> EmbedRuntimeConfig:
    """平台模型未选用：空壳配置，configured=False。向量检索据此不可用。"""
    return EmbedRuntimeConfig(
        model="", base_url="", api_key="", dimension=0,
        provider_id=0, config_id=0, source="unconfigured", configured=False,
    )


# ── 平台选用解析 ──────────────────────────────────────────────────


async def _resolve_provider_config(
    db: AsyncSession, selection_key: str, expected_type: str
) -> Optional[tuple[ModelConfig, ModelProvider]]:
    row = await db.execute(text("SELECT value FROM model_selections WHERE key = :k"), {"k": selection_key})
    record = row.first()
    config_id = _selection_id(record[0] if record else None)
    if config_id <= 0:
        return None
    result = await db.execute(
        select(ModelConfig, ModelProvider)
        .join(ModelProvider, ModelConfig.provider_id == ModelProvider.id)
        .where(ModelConfig.id == config_id, ModelProvider.type == expected_type)
    )
    pair = result.first()
    if not pair:
        logger.warning("模型选用 %s=%s 无有效 %s 配置，回落 .env", selection_key, config_id, expected_type)
        return None
    return pair[0], pair[1]


def _decrypt_or_empty(ciphertext: str, provider_id: int) -> str:
    if not ciphertext:
        return ""
    if not secret_crypto.available():
        logger.warning("模型 api_key 主密钥不可用，provider=%s 的密钥按空处理（回落 .env 默认）", provider_id)
        return ""
    try:
        return secret_crypto.decrypt(ciphertext, provider_id)
    except (secret_crypto.CiphertextInvalid, secret_crypto.SecretKeyUnavailable) as e:
        logger.warning("模型 api_key 解密失败，provider=%s：%s（回落 .env 默认）", provider_id, e)
        return ""


async def resolve_chat_config(db: AsyncSession) -> ChatRuntimeConfig:
    """按当前选用解析对话模型；未选用 / 损坏时返回 unconfigured（不再回落 .env）。"""
    pair = await _resolve_provider_config(db, CHAT_SELECTION_KEY, "chat")
    if pair is None:
        return unconfigured_chat_config()
    config, provider = pair
    param = normalize_chat_param(_parse_json_param(config.param))
    api_key = _decrypt_or_empty(provider.api_key, provider.id)
    if provider.api_key and not api_key:
        # 有密文但解不开：整体视为未配置，避免拿错 key 打上游
        logger.warning("对话模型选用 %s 的 api_key 无法解密，按未配置处理", config.id)
        return unconfigured_chat_config()
    return ChatRuntimeConfig(
        model=(config.model or "").strip(),
        base_url=(provider.base_url or "").strip(),
        api_key=api_key,
        extra_body=param["extraBody"],
        max_output_tokens=param["maxOutputTokens"],
        reasoning_effort=param["reasoningEffort"],
        context_window=param["contextWindow"],
        provider_id=provider.id,
        config_id=config.id,
        source="platform",
        configured=True,
    )


async def resolve_embed_config_by_id(
    db: AsyncSession, config_id: int
) -> Optional[EmbedRuntimeConfig]:
    """按 model_configs.id 解析 embed 运行时配置（FLPR-22 预检用）。

    与 `resolve_embed_config` 共用 provider / param / 解密口径，但**不读 model_selections**，
    因此可对「候选配置」做连通性与真实维度测试而不落库、不影响当前生效配置。
    配置不存在 / 类型不符 / 密钥解密失败时返回 None，由调用方拒绝预检。
    """
    if config_id <= 0:
        return None
    result = await db.execute(
        select(ModelConfig, ModelProvider)
        .join(ModelProvider, ModelConfig.provider_id == ModelProvider.id)
        .where(ModelConfig.id == config_id, ModelProvider.type == "embed")
    )
    pair = result.first()
    if not pair:
        return None
    config, provider = pair
    param = normalize_embed_param(_parse_json_param(config.param))
    api_key = _decrypt_or_empty(provider.api_key, provider.id)
    if provider.api_key and not api_key:
        return None
    return EmbedRuntimeConfig(
        model=(config.model or "").strip(),
        base_url=(provider.base_url or "").strip(),
        api_key=api_key,
        dimension=param["dimension"],
        provider_id=provider.id,
        config_id=config.id,
        source="platform",
        configured=True,
    )


async def resolve_embed_config(db: AsyncSession) -> EmbedRuntimeConfig:
    """按当前选用解析嵌入模型；未选用 / 损坏时返回 unconfigured（不再回落 .env）。"""
    pair = await _resolve_provider_config(db, EMBED_SELECTION_KEY, "embed")
    if pair is None:
        return unconfigured_embed_config()
    config, provider = pair
    param = normalize_embed_param(_parse_json_param(config.param))
    api_key = _decrypt_or_empty(provider.api_key, provider.id)
    if provider.api_key and not api_key:
        return unconfigured_embed_config()
    return EmbedRuntimeConfig(
        model=(config.model or "").strip(),
        base_url=(provider.base_url or "").strip(),
        api_key=api_key,
        dimension=param["dimension"],
        provider_id=provider.id,
        config_id=config.id,
        source="platform",
        configured=True,
    )
