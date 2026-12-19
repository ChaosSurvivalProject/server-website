"""平台级模型密钥加解密（AES-256-GCM，FLPR-85）。

设计要点（与 GITHUB_PAT / MCP token 同一安全红线）：
- 主密钥为 base64 编码的 32 字节。来源优先级（2026-12-06）：
  环境变量 ``MODEL_SECRET_KEY``（.env / 进程环境，显式指定即以此为准）
  → 数据目录 ``model_master_key.txt``（0600，与 SQLite 同卷，随数据卷备份/迁移）
  → 两者都没有时首次启动自动生成并落盘。
  **不落库、不进代码仓库、不出现在任何响应 / 日志 / 堆栈**。
- 密文格式 ``v1:<base64(nonce 12B)>:<base64(ciphertext+tag)>``，版本前缀便于将来换算法
  或换密钥重加密；nonce 每次随机（os.urandom），禁止复用；
- AAD 固定为 ``provider:<id>``，密文与所属 provider 行绑定，防止密文被挪到别的行；
- 只有 ``encrypt`` / ``decrypt`` 在内存里接触明文；DB 里只存密文串。

启动期 ``available()`` 校验主密钥；自动生成后正常情况下必然可用。``/api/models/*``
**无条件注册**（2026-12-06 调整）：主密钥不可用只影响需要加解密的接口（返回 503 + 明确原因），
不再让整组路由消失——否则后台只能看到 404，无法区分「接口没上」与「密钥/权限问题」。
"""
import base64
import binascii
import hashlib
import logging
import os
from pathlib import Path
from typing import Optional

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from . import config as _config  # noqa: F401 —— 导入即触发 .env 加载（主密钥环境变量优先）
from .database import DB_FILE

logger = logging.getLogger("uvicorn.error")

# 主密钥文件：与 SQLite 同目录（backend/data 或 compose 挂载的 /app/data），
# 已被 .gitignore 忽略；0600 权限，随数据卷持久化。
_DATA_DIR = Path(DB_FILE).parent
_KEY_FILE = _DATA_DIR / "model_master_key.txt"

VERSION = "v1"
NONCE_BYTES = 12
KEY_BYTES = 32

_key_cache: Optional[bytes] = None
_key_checked = False


class SecretKeyUnavailable(Exception):
    """主密钥缺失 / 非法，无法加解密。"""


class CiphertextInvalid(Exception):
    """密文格式错误、版本不支持或认证失败（篡改检测）。消息不含敏感内容。"""


def _decode_key(raw: str, origin: str) -> Optional[bytes]:
    """把 base64 文本解成 32 字节主密钥；非法只记来源与长度，绝不记录内容。"""
    try:
        key = base64.b64decode(raw, validate=True)
    except (binascii.Error, ValueError):
        logger.error("平台模型主密钥非法（来源：%s）：不是有效的 base64 编码", origin)
        return None
    if len(key) != KEY_BYTES:
        logger.error("平台模型主密钥非法（来源：%s）：解码后应为 %d 字节，实际 %d 字节", origin, KEY_BYTES, len(key))
        return None
    return key


def _generate_key_file() -> Optional[bytes]:
    """首次启动生成主密钥并原子写入数据目录；失败返回 None（路由不注册，但不影响其他功能）。"""
    key = os.urandom(KEY_BYTES)
    raw = base64.b64encode(key).decode("ascii")
    try:
        _DATA_DIR.mkdir(parents=True, exist_ok=True)
        tmp = _KEY_FILE.with_name(_KEY_FILE.name + ".tmp")
        tmp.write_text(raw + "\n", encoding="utf-8")
        try:
            tmp.chmod(0o600)
        except OSError:
            pass
        tmp.replace(_KEY_FILE)
    except OSError as e:
        logger.error("平台模型主密钥自动生成失败（%s）：/api/models/* 不可用", e)
        return None
    logger.warning(
        "已自动生成平台模型主密钥：%s（0600，随数据卷持久化；丢失后已保存的 api_key 无法解密，需重新录入）",
        _KEY_FILE,
    )
    return key


def _load_key() -> Optional[bytes]:
    """读取并校验主密钥；结果进程内缓存一次。只记录长度/合法性，绝不记录密钥本身。

    优先级：环境变量（显式指定） > 数据目录 model_master_key.txt > 自动生成。
    """
    global _key_cache, _key_checked
    if _key_checked:
        return _key_cache
    _key_checked = True

    env_raw = (_config.MODEL_SECRET_KEY or "").strip()
    if env_raw:
        key = _decode_key(env_raw, "环境变量")
        _key_cache = key
        return key

    if _KEY_FILE.exists():
        try:
            raw = _KEY_FILE.read_text(encoding="utf-8").strip()
        except OSError as e:
            logger.error("平台模型主密钥文件不可读（%s）：/api/models/* 不可用", e)
            return None
        key = _decode_key(raw, str(_KEY_FILE))
        _key_cache = key
        return key

    _key_cache = _generate_key_file()
    return _key_cache


def available() -> bool:
    """主密钥是否可用（供 main.py 决定是否注册 /api/models/*）。"""
    return _load_key() is not None


def aad_for(provider_id: int) -> bytes:
    """关联数据：密文与 provider 行绑定。"""
    return f"provider:{provider_id}".encode("utf-8")


def fingerprint(value: str) -> str:
    """密钥指纹（仅用于进程内缓存键，避免明文出现在 lru_cache 的 repr/堆栈里）。"""
    return hashlib.sha256((value or "").encode("utf-8")).hexdigest()[:16]


def encrypt(plaintext: str, provider_id: int) -> str:
    """加密 api_key，返回 ``v1:<b64(nonce)>:<b64(ct+tag)>``。"""
    key = _load_key()
    if key is None:
        raise SecretKeyUnavailable("平台模型主密钥不可用，无法加密 api_key")
    nonce = os.urandom(NONCE_BYTES)  # 每次随机，绝不复用
    ciphertext = AESGCM(key).encrypt(nonce, (plaintext or "").encode("utf-8"), aad_for(provider_id))
    return f"{VERSION}:{base64.b64encode(nonce).decode('ascii')}:{base64.b64encode(ciphertext).decode('ascii')}"


def decrypt(stored: str, provider_id: int) -> str:
    """解密 api_key；空串直接返回空串（ provider 未配置 key ）。"""
    if not stored:
        return ""
    key = _load_key()
    if key is None:
        raise SecretKeyUnavailable("平台模型主密钥不可用，无法解密 api_key")
    parts = (stored or "").split(":")
    if len(parts) != 3 or parts[0] != VERSION:
        raise CiphertextInvalid("api_key 密文格式不支持（版本或分段错误）")
    try:
        nonce = base64.b64decode(parts[1], validate=True)
        ciphertext = base64.b64decode(parts[2], validate=True)
    except (binascii.Error, ValueError):
        raise CiphertextInvalid("api_key 密文 base64 解码失败")
    if len(nonce) != NONCE_BYTES or len(ciphertext) < 16:
        raise CiphertextInvalid("api_key 密文长度非法")
    try:
        plaintext = AESGCM(key).decrypt(nonce, ciphertext, aad_for(provider_id))
    except InvalidTag:
        raise CiphertextInvalid("api_key 密文校验失败（密钥不匹配、密文被篡改或 provider 归属不符）")
    try:
        return plaintext.decode("utf-8")
    except UnicodeDecodeError:
        raise CiphertextInvalid("api_key 密文解密后不是有效 UTF-8 文本")
