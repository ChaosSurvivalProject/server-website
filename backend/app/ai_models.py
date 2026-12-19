"""平台级模型配置路由：/api/models/*（FLPR-85，与 /api/kb/* 平级）。

全部端点 require_admin，统一 {code, message, data} 包络 + camelCase 对外字段。
provider.type 仅 chat / embed；模型类型由 provider 推导，model_configs 无 scene 字段。
api_key 只以 AES-256-GCM 密文落库，响应只回 hasApiKey 布尔；编辑不传 key 即保留原值。
连通性测试 / 拉模型列表按 provider id 读取 base_url + key（内存解密），不写死 .env。
"""
import json
import logging
import time
from datetime import datetime
from typing import Any, Optional

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from . import model_runtime, secret_crypto
from .auth.deps import require_admin
from .config import KB
from .crud import _TZ as BEIJING_TZ
from .database import ModelConfig, ModelProvider, ModelSelection, get_db

logger = logging.getLogger("uvicorn.error")

router = APIRouter(prefix="/models", tags=["models"])

PROVIDER_TYPES = ("chat", "embed")
SELECTION_KEYS = {"chatModelConfigId": "chat", "embedModelConfigId": "embed"}


def _now_iso() -> str:
    return datetime.now(BEIJING_TZ).strftime("%Y-%m-%dT%H:%M:%S")


def _envelope(data) -> dict:
    return {"code": 0, "message": "success", "data": data}


def _json_obj(raw: str | None) -> dict[str, Any]:
    if not raw:
        return {}
    try:
        obj = json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        return {}
    return obj if isinstance(obj, dict) else {}


def _check_provider_type(value: str) -> str:
    t = (value or "").strip().lower()
    if t not in PROVIDER_TYPES:
        raise HTTPException(status_code=400, detail="提供商类型只能是 chat 或 embed（不支持 both）")
    return t


# ── 出入参模型 ────────────────────────────────────────────────────


class ProviderUpsert(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    name: str = Field(..., min_length=1, max_length=64)
    type: str = Field(..., alias="type")
    base_url: str = Field(..., alias="baseUrl", max_length=512)
    api_key: Optional[str] = Field(default=None, alias="apiKey", max_length=2048)
    extra_body: dict[str, Any] = Field(default_factory=dict, alias="extraBody")
    remark: str = Field(default="", max_length=255)


class ConfigUpsert(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    provider_id: int = Field(..., alias="providerId", gt=0)
    model: str = Field(..., min_length=1, max_length=200)
    display_name: str = Field(default="", alias="displayName", max_length=128)
    param: dict[str, Any] = Field(default_factory=dict)


class SelectionsUpsert(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    chat_model_config_id: Optional[int] = Field(default=None, alias="chatModelConfigId")
    embed_model_config_id: Optional[int] = Field(default=None, alias="embedModelConfigId")


# ── 输出转换（红线：绝不下发 api_key 明文） ───────────────────────


def _provider_out(p: ModelProvider) -> dict:
    return {
        "id": p.id,
        "name": p.name,
        "type": p.type,
        "baseUrl": p.base_url,
        "hasApiKey": bool(p.api_key),
        "extraBody": _json_obj(p.extra_body),
        "remark": p.remark,
        "createTime": p.create_time,
        "updateTime": p.update_time,
    }


def _config_out(c: ModelConfig, provider: ModelProvider) -> dict:
    return {
        "id": c.id,
        "providerId": c.provider_id,
        "providerName": provider.name,
        "type": provider.type,  # 模型类型由 provider.type 推导，无 scene 字段
        "model": c.model,
        "displayName": c.display_name,
        "param": _json_obj(c.param),
        "createTime": c.create_time,
        "updateTime": c.update_time,
    }


def _validate_param(provider_type: str, param: dict[str, Any] | None) -> dict[str, Any]:
    """按 provider.type 校验并归一化 param：chat 四项 / embed 一项。"""
    p = param if isinstance(param, dict) else {}
    if provider_type == "chat":
        if "contextWindow" in p and p["contextWindow"] is not None:
            try:
                if int(p["contextWindow"]) < 0:
                    raise ValueError
            except (TypeError, ValueError):
                raise HTTPException(status_code=400, detail="contextWindow 必须是非负整数")
        if "maxOutputTokens" in p and p["maxOutputTokens"] is not None:
            try:
                if int(p["maxOutputTokens"]) <= 0:
                    raise ValueError
            except (TypeError, ValueError):
                raise HTTPException(status_code=400, detail="maxOutputTokens 必须是正整数")
        if "reasoningEffort" in p and (p["reasoningEffort"] or "") not in model_runtime.REASONING_EFFORT_VALUES:
            raise HTTPException(status_code=400, detail="reasoningEffort 只能是 off / low / high / max")
        if "extraBody" in p and not isinstance(p["extraBody"], dict):
            raise HTTPException(status_code=400, detail="extraBody 必须是 JSON 对象")
        return model_runtime.normalize_chat_param(p)
    if "dimension" in p and p["dimension"] is not None:
        try:
            if int(p["dimension"]) <= 0:
                raise ValueError
        except (TypeError, ValueError):
            raise HTTPException(status_code=400, detail="dimension 必须是正整数")
    return model_runtime.normalize_embed_param(p)


async def _get_provider(db: AsyncSession, provider_id: int) -> ModelProvider:
    provider = (await db.execute(select(ModelProvider).where(ModelProvider.id == provider_id))).scalar_one_or_none()
    if provider is None:
        raise HTTPException(status_code=404, detail="模型提供商不存在")
    return provider


async def _get_config_with_provider(
    db: AsyncSession, config_id: int
) -> Optional[tuple[ModelConfig, ModelProvider]]:
    result = await db.execute(
        select(ModelConfig, ModelProvider)
        .join(ModelProvider, ModelConfig.provider_id == ModelProvider.id)
        .where(ModelConfig.id == config_id)
    )
    row = result.first()
    return (row[0], row[1]) if row else None


async def _duplicate_name(db: AsyncSession, name: str, exclude_id: int = 0) -> bool:
    stmt = select(ModelProvider.id).where(ModelProvider.name == name)
    if exclude_id:
        stmt = stmt.where(ModelProvider.id != exclude_id)
    return (await db.execute(stmt)).first() is not None


def _field_present(model: BaseModel, field_name: str, alias: str) -> bool:
    """区分「字段未传」与「显式传 null / 空串」。"""
    provided = model.model_fields_set
    return field_name in provided or alias in provided


# ── 上游代理（按 provider id 读取，不写死 .env） ───────────────────


def _decode_models(payload: Any) -> list[dict]:
    rows = payload.get("data") if isinstance(payload, dict) else payload
    if not isinstance(rows, list):
        return []
    seen: set[str] = set()
    models: list[dict] = []
    for item in rows:
        if not isinstance(item, dict):
            continue
        mid = str(item.get("id") or "").strip()
        if not mid or mid in seen:
            continue
        seen.add(mid)
        models.append(
            {
                "id": mid,
                "name": item.get("display_name") or item.get("magpie_label") or mid,
                "ownedBy": item.get("owned_by") or "",
                "reasoning": bool(item.get("reasoning")),
            }
        )
    models.sort(key=lambda m: m["id"].lower())
    return models


async def _fetch_models(base_url: str, api_key: str) -> tuple[list[dict], str, int]:
    """GET {base}/models（兼容带/不带 /v1），返回 (models, 错误摘要, 耗时ms)。"""
    base = (base_url or "").strip().rstrip("/")
    if not base:
        return [], "未配置 baseUrl", 0
    urls = [f"{base}/models"]
    if not base.endswith("/v1"):
        urls.append(f"{base}/v1/models")
    headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
    started = time.monotonic()
    last_err = ""
    async with httpx.AsyncClient(timeout=12.0) as client:
        for url in urls:
            try:
                resp = await client.get(url, headers=headers)
            except Exception as e:  # 网络异常：换候选 URL
                last_err = f"{type(e).__name__}: {str(e)[:160]}"
                continue
            if resp.status_code != 200:
                last_err = f"HTTP {resp.status_code}"
                continue
            try:
                payload = resp.json()
            except Exception:
                last_err = "响应不是 JSON"
                continue
            models = _decode_models(payload)
            return models, "", int((time.monotonic() - started) * 1000)
    return [], last_err or "上游不可达", int((time.monotonic() - started) * 1000)


def _provider_api_key(provider: ModelProvider) -> tuple[str, str]:
    """内存解密；返回 (api_key, 错误摘要)。绝不把密文/明文写进响应。"""
    if not provider.api_key:
        return "", ""
    if not secret_crypto.available():
        return "", "平台模型主密钥不可用，无法解密已保存的 api_key（检查数据目录 model_master_key.txt 是否可读）"
    try:
        return secret_crypto.decrypt(provider.api_key, provider.id), ""
    except (secret_crypto.CiphertextInvalid, secret_crypto.SecretKeyUnavailable) as e:
        return "", str(e)


# ── 提供商 CRUD ───────────────────────────────────────────────────


@router.get("/providers")
async def list_providers(
    db: AsyncSession = Depends(get_db),
    _admin=Depends(require_admin),
):
    rows = (await db.execute(select(ModelProvider).order_by(ModelProvider.id))).scalars().all()
    return _envelope({"providers": [_provider_out(p) for p in rows], "count": len(rows)})


@router.post("/providers")
async def create_provider(
    req: ProviderUpsert,
    db: AsyncSession = Depends(get_db),
    _admin=Depends(require_admin),
):
    name = req.name.strip()
    if not name:
        raise HTTPException(status_code=400, detail="名称不能为空")
    provider_type = _check_provider_type(req.type)
    if await _duplicate_name(db, name):
        raise HTTPException(status_code=409, detail=f"提供商名称已存在：{name}")

    now = _now_iso()
    provider = ModelProvider(
        name=name,
        type=provider_type,
        base_url=req.base_url.strip(),
        api_key="",  # 先落行拿到自增 id，再用 provider:<id> 作 AAD 加密
        extra_body=json.dumps(req.extra_body or {}, ensure_ascii=False),
        remark=req.remark.strip(),
        create_time=now,
        update_time=now,
    )
    db.add(provider)
    await db.flush()
    if req.api_key:
        try:
            provider.api_key = secret_crypto.encrypt(req.api_key, provider.id)
        except secret_crypto.SecretKeyUnavailable:
            # 路由始终注册，密钥不可用是运行时故障：明确 503，而不是 500 堆栈
            raise HTTPException(
                status_code=503,
                detail="平台模型主密钥不可用，无法加密保存 api_key（检查数据目录 model_master_key.txt 的写权限后重启后端）",
            )
    await db.commit()
    await db.refresh(provider)
    return _envelope(_provider_out(provider))


@router.put("/providers/{provider_id}")
async def update_provider(
    provider_id: int,
    req: ProviderUpsert,
    db: AsyncSession = Depends(get_db),
    _admin=Depends(require_admin),
):
    provider = await _get_provider(db, provider_id)
    name = req.name.strip()
    if not name:
        raise HTTPException(status_code=400, detail="名称不能为空")
    if await _duplicate_name(db, name, exclude_id=provider_id):
        raise HTTPException(status_code=409, detail=f"提供商名称已存在：{name}")
    provider_type = _check_provider_type(req.type)
    if provider_type != provider.type:
        existing = (
            await db.execute(
                select(ModelConfig.id).where(ModelConfig.provider_id == provider_id).limit(1)
            )
        ).first()
        if existing:
            raise HTTPException(status_code=400, detail="该提供商下已有模型定义，请先删除后再更改类型")

    provider.name = name
    provider.type = provider_type
    provider.base_url = req.base_url.strip()
    provider.extra_body = json.dumps(req.extra_body or {}, ensure_ascii=False)
    provider.remark = req.remark.strip()
    # 编辑时不传 apiKey = 保留原值；显式空串 = 清除
    if _field_present(req, "api_key", "apiKey") and req.api_key is not None:
        if req.api_key:
            try:
                provider.api_key = secret_crypto.encrypt(req.api_key, provider.id)
            except secret_crypto.SecretKeyUnavailable:
                raise HTTPException(
                    status_code=503,
                    detail="平台模型主密钥不可用，无法加密保存 api_key（检查数据目录 model_master_key.txt 的写权限后重启后端）",
                )
        else:
            provider.api_key = ""
    provider.update_time = _now_iso()
    await db.commit()
    await db.refresh(provider)
    return _envelope(_provider_out(provider))


@router.delete("/providers/{provider_id}")
async def delete_provider(
    provider_id: int,
    db: AsyncSession = Depends(get_db),
    _admin=Depends(require_admin),
):
    provider = await _get_provider(db, provider_id)
    linked = (
        await db.execute(select(ModelConfig.id).where(ModelConfig.provider_id == provider_id).limit(1))
    ).first()
    if linked:
        raise HTTPException(status_code=400, detail="该提供商下仍有模型定义，请先删除其模型后再删除提供商")
    await db.delete(provider)
    await db.commit()
    return _envelope({"id": provider_id, "deleted": True})


@router.post("/providers/{provider_id}/test")
async def test_provider(
    provider_id: int,
    db: AsyncSession = Depends(get_db),
    _admin=Depends(require_admin),
):
    """按 provider id 现场连通性测试；失败按先例返回 200 + ok=false（不抛 500）。"""
    provider = await _get_provider(db, provider_id)
    api_key, err = _provider_api_key(provider)
    if err:
        return _envelope({"ok": False, "message": err, "models": [], "elapsedMs": 0})
    models, err, elapsed = await _fetch_models(provider.base_url, api_key)
    if err:
        return _envelope({"ok": False, "message": f"连接失败：{err}", "models": [], "elapsedMs": elapsed})
    return _envelope(
        {
            "ok": True,
            "message": f"连接成功，发现 {len(models)} 个模型",
            "models": models[:50],
            "elapsedMs": elapsed,
        }
    )


@router.get("/providers/{provider_id}/models")
async def provider_models(
    provider_id: int,
    db: AsyncSession = Depends(get_db),
    _admin=Depends(require_admin),
):
    """拉取该提供商的 OpenAI 兼容模型列表（按 provider id 读 key，只读代理）。"""
    provider = await _get_provider(db, provider_id)
    api_key, err = _provider_api_key(provider)
    if err:
        raise HTTPException(status_code=502, detail=err)
    models, err, _elapsed = await _fetch_models(provider.base_url, api_key)
    if err:
        raise HTTPException(status_code=502, detail=f"获取模型列表失败：{err}")
    return _envelope({"models": models, "count": len(models)})


# ── 模型定义 CRUD ─────────────────────────────────────────────────


@router.get("/configs")
async def list_configs(
    providerType: Optional[str] = Query(default=None, alias="providerType"),
    providerId: Optional[int] = Query(default=None, alias="providerId", gt=0),
    db: AsyncSession = Depends(get_db),
    _admin=Depends(require_admin),
):
    stmt = select(ModelConfig, ModelProvider).join(ModelProvider, ModelConfig.provider_id == ModelProvider.id)
    if providerType:
        stmt = stmt.where(ModelProvider.type == _check_provider_type(providerType))
    if providerId:
        stmt = stmt.where(ModelConfig.provider_id == providerId)
    rows = (await db.execute(stmt.order_by(ModelConfig.id))).all()
    return _envelope(
        {"configs": [_config_out(c, p) for c, p in rows], "count": len(rows)}
    )


@router.post("/configs")
async def create_config(
    req: ConfigUpsert,
    db: AsyncSession = Depends(get_db),
    _admin=Depends(require_admin),
):
    provider = await _get_provider(db, req.provider_id)
    param = _validate_param(provider.type, req.param)
    now = _now_iso()
    config = ModelConfig(
        provider_id=provider.id,
        model=req.model.strip(),
        display_name=req.display_name.strip(),
        param=json.dumps(param, ensure_ascii=False),
        create_time=now,
        update_time=now,
    )
    db.add(config)
    await db.commit()
    await db.refresh(config)
    return _envelope(_config_out(config, provider))


@router.put("/configs/{config_id}")
async def update_config(
    config_id: int,
    req: ConfigUpsert,
    db: AsyncSession = Depends(get_db),
    _admin=Depends(require_admin),
):
    pair = await _get_config_with_provider(db, config_id)
    if pair is None:
        raise HTTPException(status_code=404, detail="模型定义不存在")
    config, old_provider = pair
    provider = await _get_provider(db, req.provider_id)
    merged_param = {**_json_obj(config.param), **(req.param or {})}
    param = _validate_param(provider.type, merged_param)
    config.provider_id = provider.id
    config.model = req.model.strip()
    config.display_name = req.display_name.strip()
    config.param = json.dumps(param, ensure_ascii=False)
    config.update_time = _now_iso()
    await db.commit()
    await db.refresh(config)
    return _envelope(_config_out(config, provider))


@router.delete("/configs/{config_id}")
async def delete_config(
    config_id: int,
    db: AsyncSession = Depends(get_db),
    _admin=Depends(require_admin),
):
    pair = await _get_config_with_provider(db, config_id)
    if pair is None:
        raise HTTPException(status_code=404, detail="模型定义不存在")
    for key in SELECTION_KEYS:
        row = (
            await db.execute(select(ModelSelection.value).where(ModelSelection.key == key))
        ).first()
        if row and str(row[0]).strip() == str(config_id):
            raise HTTPException(status_code=400, detail="该模型正被当前选用，请先切换选用后再删除")
    await db.delete(pair[0])
    await db.commit()
    return _envelope({"id": config_id, "deleted": True})


# ── 当前选用 ──────────────────────────────────────────────────────


async def _selection_out(db: AsyncSession) -> dict:
    result: dict[str, Any] = {}
    for key in SELECTION_KEYS:
        row = (await db.execute(select(ModelSelection.value).where(ModelSelection.key == key))).first()
        config_id = 0
        if row:
            try:
                config_id = int(str(row[0]).strip())
            except (TypeError, ValueError):
                config_id = 0
        result[key] = config_id or None
        pair = await _get_config_with_provider(db, config_id) if config_id else None
        result["chatModelConfig" if key == "chatModelConfigId" else "embedModelConfig"] = (
            _config_out(pair[0], pair[1]) if pair else None
        )
    result["chatDefault"] = {"model": KB.chat_model, "baseUrl": KB.chat_base_url}
    result["embedDefault"] = {
        "model": KB.embed_model,
        "dimension": KB.embed_dim,
        "baseUrl": KB.embed_base_url,
    }
    # 2026-12-01：客服不再回退 .env，前端按这两个标记显示「模型未配置」警告横幅
    result["chatConfigured"] = result.get("chatModelConfigId") is not None
    result["embedConfigured"] = result.get("embedModelConfigId") is not None
    pending = await model_runtime.get_kb_setting(db, "embed_pending_rebuild")
    result["embedPendingRebuild"] = (pending or "").strip() == "1"
    return result


async def _bump_index_version(db: AsyncSession) -> None:
    raw = await model_runtime.get_kb_setting(db, "index_version") or "0"
    try:
        nxt = int(raw) + 1
    except (TypeError, ValueError):
        nxt = 1
    await model_runtime.set_kb_setting(db, "index_version", nxt)


async def _apply_embed_selection_change(db: AsyncSession, config_id: int) -> None:
    """嵌入模型/维度变更：写 kb_settings 标记 + bump 索引版本；本任务不执行重建。"""
    pair = await _get_config_with_provider(db, config_id) if config_id else None
    if pair is None:
        await model_runtime.del_kb_setting(db, "embed_model")
        await model_runtime.del_kb_setting(db, "embed_dim")
    else:
        config, _provider = pair
        param = model_runtime.normalize_embed_param(_json_obj(config.param))
        await model_runtime.set_kb_setting(db, "embed_model", config.model)
        await model_runtime.set_kb_setting(db, "embed_dim", param["dimension"])
    await model_runtime.set_kb_setting(db, "embed_pending_rebuild", "1")
    await _bump_index_version(db)


@router.get("/selections")
async def get_selections(
    db: AsyncSession = Depends(get_db),
    _admin=Depends(require_admin),
):
    return _envelope(await _selection_out(db))


@router.put("/selections")
async def update_selections(
    req: SelectionsUpsert,
    db: AsyncSession = Depends(get_db),
    _admin=Depends(require_admin),
):
    updates: list[tuple[str, str, int]] = []
    for field_name, alias, key in (
        ("chat_model_config_id", "chatModelConfigId", "chatModelConfigId"),
        ("embed_model_config_id", "embedModelConfigId", "embedModelConfigId"),
    ):
        if not _field_present(req, field_name, alias):
            continue
        value = getattr(req, field_name)
        config_id = int(value) if value else 0
        if config_id < 0:
            raise HTTPException(status_code=400, detail=f"{key} 必须是正整数或 null")
        if config_id:
            pair = await _get_config_with_provider(db, config_id)
            if pair is None:
                raise HTTPException(status_code=404, detail=f"模型定义不存在：{config_id}")
            expected_type = SELECTION_KEYS[key]
            if pair[1].type != expected_type:
                raise HTTPException(
                    status_code=400,
                    detail=f"{key} 只能选用 {expected_type} 类型的模型定义",
                )
        updates.append((key, alias, config_id))

    embed_changed = False
    for key, _alias, config_id in updates:
        row = (await db.execute(select(ModelSelection.value).where(ModelSelection.key == key))).first()
        old_id = 0
        if row:
            try:
                old_id = int(str(row[0]).strip())
            except (TypeError, ValueError):
                old_id = 0
        existing = (
            await db.execute(select(ModelSelection).where(ModelSelection.key == key))
        ).scalar_one_or_none()
        if config_id:
            if existing is None:
                db.add(ModelSelection(key=key, value=str(config_id)))
            else:
                existing.value = str(config_id)
        elif existing is not None:
            await db.delete(existing)
        if key == "embedModelConfigId" and old_id != config_id:
            embed_changed = True

    if embed_changed:
        new_embed_id = next((cid for k, _a, cid in updates if k == "embedModelConfigId"), None)
        await _apply_embed_selection_change(db, new_embed_id or 0)
    await db.commit()
    return _envelope(await _selection_out(db))
