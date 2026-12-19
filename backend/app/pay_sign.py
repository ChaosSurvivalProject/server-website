"""快跑云支付 V2 签名 / 验签（商城 MVP，PRD §2.1 / PR-02）。

签名规则（来自 V2 文档 §签名规则 + 官方 PHP SDK V2.0）：
  1. 取所有**非空**参数（空串 / None 不参与），剔除 `sign` 与 `sign_type`；
  2. 按参数名 ASCII 升序排序；
  3. 拼成 `k1=v1&k2=v2&...`；
  4. 请求用**商户私钥**签名，异步通知 / 返回用**平台公钥**验签；
  5. 摘要默认 SHA256（RSA2，即 SHA256withRSA），签名字节 Base64 后作为 `sign` 参数。

对外只暴露 build_sign_content / sign / verify 三个函数；密钥字符串由调用方从
app.config.PAY 读取，本模块不读 .env、不打日志、不落库。

⚠️ 平台可能新增扩展字段：验签时必须把**实际收到的全部非空参数**传进来
（含扩展字段），否则验签必然失败（PRD §2.1 明确要求）。
"""
from __future__ import annotations

import base64
import logging
from typing import Mapping

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

logger = logging.getLogger("uvicorn.error")

# 参与签名时恒定剔除的字段（PR-02）
_EXCLUDED = {"sign", "sign_type"}


def build_sign_content(params: Mapping[str, object]) -> str:
    """拼接待签名串：非空参数、剔除 sign/sign_type、按参数名 ASCII 升序、k=v&k=v。

    值一律转 str；布尔值若误入按 Python 的 'True'/'False'（业务参数不会传布尔，
    这里只为不抛异常）。金额为字符串时保持调用方给出的原文，不在此处做格式化。
    """
    items = []
    for key, value in params.items():
        if key in _EXCLUDED:
            continue
        if value is None:
            continue
        text = str(value)
        if text == "":
            continue
        items.append((key, text))
    items.sort(key=lambda kv: kv[0])
    return "&".join(f"{k}={v}" for k, v in items)


def _wrap_bare_base64(body: str, label: str) -> str:
    """把商户后台常见的「裸 base64 DER」补成 PEM（64 字符折行 + 头尾）。"""
    compact = "".join(body.split())
    lines = "\n".join(compact[i : i + 64] for i in range(0, len(compact), 64))
    return f"-----BEGIN {label}-----\n{lines}\n-----END {label}-----"


def _private_key(pem: str) -> rsa.RSAPrivateKey:
    """加载私钥：支持完整 PEM（PKCS#1 / PKCS#8）与裸 base64 DER。

    快跑云商户后台复制出来的常常是一整串 base64（没有 BEGIN/END 行），
    直接 load_pem_private_key 会报 MalformedFraming；这里先尝试补 PKCS#8
    头尾，再尝试 PKCS#1，两种都失败才判定为非法密钥。
    """
    if not pem or not pem.strip():
        raise ValueError("商户私钥未配置（PAY_MERCHANT_PRIVATE_KEY）")
    text = pem.strip()
    if "-----BEGIN" in text:
        key = serialization.load_pem_private_key(text.encode("utf-8"), password=None)
    else:
        key = None
        for label in ("PRIVATE KEY", "RSA PRIVATE KEY"):
            try:
                key = serialization.load_pem_private_key(
                    _wrap_bare_base64(text, label).encode("utf-8"), password=None
                )
                break
            except Exception:
                continue
        if key is None:
            raise ValueError("商户私钥不是合法的 PEM / Base64 DER")
    if not isinstance(key, rsa.RSAPrivateKey):
        raise ValueError("商户私钥不是 RSA 私钥")
    return key


def _public_key(pem: str) -> rsa.RSAPublicKey:
    """加载平台公钥（支持完整 PEM 或仅 base64 正文）。"""
    if not pem or not pem.strip():
        raise ValueError("平台公钥未配置（PAY_PLATFORM_PUBLIC_KEY）")
    text = pem.strip()
    if "BEGIN PUBLIC KEY" not in text:
        # 有些商户后台只给 base64 正文，补上 PKCS#8 的 PEM 头尾即可解析
        body = "".join(text.split())
        text = (
            "-----BEGIN PUBLIC KEY-----\n"
            + "\n".join(body[i : i + 64] for i in range(0, len(body), 64))
            + "\n-----END PUBLIC KEY-----"
        )
    key = serialization.load_pem_public_key(text.encode("utf-8"))
    if not isinstance(key, rsa.RSAPublicKey):
        raise ValueError("平台公钥不是 RSA 公钥")
    return key


def _hash_algorithm(sign_algorithm: str):
    """RSA2=SHA256（默认）；RSA=SHA1（联调若确认平台用旧算法可切换）。"""
    alg = (sign_algorithm or "RSA2").upper()
    if alg in ("RSA2", "SHA256", "SHA-256"):
        return hashes.SHA256()
    if alg in ("RSA", "SHA1", "SHA-1"):
        return hashes.SHA1()
    raise ValueError(f"不支持的签名算法: {sign_algorithm}（仅支持 RSA2 / RSA）")


def sign(params: Mapping[str, object], private_key_pem: str, sign_algorithm: str = "RSA2") -> str:
    """用商户私钥对待签名串加签，返回 Base64 字符串。"""
    content = build_sign_content(params)
    signature = _private_key(private_key_pem).sign(
        content.encode("utf-8"),
        padding.PKCS1v15(),
        _hash_algorithm(sign_algorithm),
    )
    return base64.b64encode(signature).decode("ascii")


def verify(
    params: Mapping[str, object],
    public_key_pem: str,
    signature: str,
    sign_algorithm: str = "RSA2",
) -> bool:
    """用平台公钥验签；参数需含通知携带的全部非空字段（含 sign 本身，函数内会剔除）。

    任何密钥格式 / Base64 解码异常都按验签失败处理并记 warning，不向调用方抛异常
    ——通知处理链路必须对脏数据健壮，失败统一返回非 success 触发平台重试。
    """
    if not signature:
        return False
    try:
        sig_bytes = base64.b64decode(signature, validate=True)
    except Exception:
        logger.warning("支付通知 sign 字段不是合法 Base64")
        return False
    try:
        _public_key(public_key_pem).verify(
            sig_bytes,
            build_sign_content(params).encode("utf-8"),
            padding.PKCS1v15(),
            _hash_algorithm(sign_algorithm),
        )
        return True
    except InvalidSignature:
        return False
    except Exception as e:
        logger.warning("支付通知验签异常: %s", e)
        return False
