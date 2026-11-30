"""平台级模型密钥加解密（AES-256-GCM，FLPR-85）。

设计要点（与 GITHUB_PAT / MCP token 同一安全红线）：
- 主密钥只从环境变量 ``MODEL_SECRET_KEY`` 读取（base64 编码的 32 字节），
  **不落库、不进代码仓库、不出现在任何响应 / 日志 / 堆栈**；
- 密文格式 ``v1:<base64(nonce 12B)>:<base64(ciphertext+tag)>``，版本前缀便于将来换算法
  或换密钥重加密；nonce 每次随机（os.urandom），禁止复用；
- AAD 固定为 ``provider:<id>``，密文与所属 provider 行绑定，防止密文被挪到别的行；
- 只有 ``encrypt`` / ``decrypt`` 在内存里接触明文；DB 里只存密文串。

启动期 ``available()`` 校验主密钥是否可用；缺失或非法时 ``/api/models/*`` 不注册，
回落 .env 的现有能力不受影响（见 main.py 的条件注册）。
"""
import base64
import binascii
import hashlib
import logging
import os
from typing import Optional

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from . import config as _config  # noqa: F401 —— 导入即触发 .env 加载（MODEL_SECRET_KEY 来自 .env 或进程环境）

logger = logging.getLogger("uvicorn.error")

VERSION = "v1"
NONCE_BYTES = 12
KEY_BYTES = 32

_key_cache: Optional[bytes] = None
_key_checked = False


class SecretKeyUnavailable(Exception):
    """主密钥缺失 / 非法，无法加解密。"""


class CiphertextInvalid(Exception):
    """密文格式错误、版本不支持或认证失败（篡改检测）。消息不含敏感内容。"""


def _load_key() -> Optional[bytes]:
    """读取并校验主密钥；结果进程内缓存一次。只记录长度/合法性，绝不记录密钥本身。"""
    global _key_cache, _key_checked
    if _key_checked:
        return _key_cache
    _key_checked = True

    raw = (_config.MODEL_SECRET_KEY or "").strip()
    if not raw:
        logger.warning("MODEL_SECRET_KEY 未配置：平台模型管理接口不注册，客服回落 .env 默认配置")
        return None
    try:
        key = base64.b64decode(raw, validate=True)
    except (binascii.Error, ValueError):
        logger.error("MODEL_SECRET_KEY 非法：不是有效的 base64 编码（已隐藏具体内容）")
        return None
    if len(key) != KEY_BYTES:
        logger.error("MODEL_SECRET_KEY 非法：解码后应为 %d 字节，实际 %d 字节（已隐藏具体内容）", KEY_BYTES, len(key))
        return None
    _key_cache = key
    return key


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
        raise SecretKeyUnavailable("MODEL_SECRET_KEY 未配置或非法，无法加密 api_key")
    nonce = os.urandom(NONCE_BYTES)  # 每次随机，绝不复用
    ciphertext = AESGCM(key).encrypt(nonce, (plaintext or "").encode("utf-8"), aad_for(provider_id))
    return f"{VERSION}:{base64.b64encode(nonce).decode('ascii')}:{base64.b64encode(ciphertext).decode('ascii')}"


def decrypt(stored: str, provider_id: int) -> str:
    """解密 api_key；空串直接返回空串（ provider 未配置 key ）。"""
    if not stored:
        return ""
    key = _load_key()
    if key is None:
        raise SecretKeyUnavailable("MODEL_SECRET_KEY 未配置或非法，无法解密 api_key")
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
