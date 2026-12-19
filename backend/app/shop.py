"""官网商城 MVP：商品 / 订单 / 快跑云 V2 支付回调 / CDK 导入分配 / 后台管理。

实现依据：docs/商城系统/商城MVP实现PRD.md。三套路由分别挂到 /api 下：
  router        → /api/shop/*          前台（登录用户）
  pay_router    → /api/pay/notify      支付异步通知（无鉴权，纯文本响应，包络例外）
  admin_router  → /api/admin/shop/*    后台（管理员）

所有业务接口返回统一包络 {code, message, data}（code=0 成功）；只有
/api/pay/notify 返回纯文本 success/fail（PRD §6.2，全项目第三个包络例外，
须与 docs/api-reference.md 的 SSE 例外清单一并登记）。

设计要点：
- 金额全程以「分」存整数，对外按元展示两位小数，验签后用 Decimal 严格比较（PR-07）；
- 支付通知处理顺序：验签 → trade_status → pid → 订单存在 → money → 条件更新抢占 →
  事务内原子分配 CDK → 幂等；任一步失败记日志并返回非 success 触发重试；
- CDK 分配用单条条件 UPDATE 的子查询取码 + 影响行数校验，保证一码一单、一单一码（CR-05）。
"""
from __future__ import annotations

import csv
import io
import json
import logging
import secrets
import time
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any, Optional
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import PlainTextResponse, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import func, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from .auth.deps import get_current_user, require_admin
from .config import PAY
from .database import (
    ShopAuditLog,
    ShopCdkCode,
    ShopCdkImportLog,
    ShopOrder,
    ShopPayNotifyLog,
    ShopProduct,
    User,
    async_session_maker,
    get_db,
)
from .pay_sign import sign as rsa_sign
from .pay_sign import verify as rsa_verify

logger = logging.getLogger("uvicorn.error")

_TZ = ZoneInfo("Asia/Shanghai")
router = APIRouter(prefix="/shop", tags=["shop"])
pay_router = APIRouter(prefix="/pay", tags=["pay"])
admin_router = APIRouter(prefix="/admin/shop", tags=["admin-shop"])

# 订单状态（PRD §5）
STATUS_PENDING_PAYMENT = "pending_payment"
STATUS_PAID_PENDING_ASSIGN = "paid_pending_assign"
STATUS_DELIVERED = "delivered"
STATUS_PENDING_RESTOCK = "pending_restock"
STATUS_CANCELLED = "cancelled"

STATUS_LABELS = {
    STATUS_PENDING_PAYMENT: "待支付",
    STATUS_PAID_PENDING_ASSIGN: "已支付待分配",
    STATUS_DELIVERED: "已发放 CDK",
    STATUS_PENDING_RESTOCK: "待补货",
    STATUS_CANCELLED: "已取消",
}

# 可被支付通知 / 手动补发推进的状态（终态一律拒绝，保证幂等）
_ASSIGNABLE_STATUSES = (STATUS_PENDING_PAYMENT, STATUS_PAID_PENDING_ASSIGN, STATUS_PENDING_RESTOCK)
# 超时关闭的订单若收到合法通知（用户可能在关闭前已付款、通知延迟到达），
# 仍允许恢复并发货——钱已到账，不能因超时关闭而丢单；由支付通知路径单独处理。
_CLAIMABLE_STATUSES = (*_ASSIGNABLE_STATUSES, STATUS_CANCELLED)

CDK_AVAILABLE = "available"
CDK_ALLOCATED = "allocated"
CDK_VOID = "void"
CDK_EXPIRED = "expired"

CDK_STATUS_LABELS = {
    CDK_AVAILABLE: "可用",
    CDK_ALLOCATED: "已分配",
    CDK_VOID: "已作废",
    CDK_EXPIRED: "已过期",
}

IMPORT_MAX_BYTES = 5 * 1024 * 1024  # CR-01：≤5MB


def _now_iso() -> str:
    return datetime.now(_TZ).strftime("%Y-%m-%dT%H:%M:%S")


def _cents_to_yuan(cents: int) -> str:
    """整数分 → '元' 字符串（两位小数，全程不经过浮点）。"""
    cents = int(cents or 0)
    sign_prefix = "-" if cents < 0 else ""
    cents = abs(cents)
    return f"{sign_prefix}{cents // 100}.{cents % 100:02d}"


def _yuan_to_cents(value: Any, strict: bool = False) -> int:
    """元（str/int/float）→ 分；strict=True 时拒绝超过两位小数的输入（支付通知用）。"""
    try:
        raw = str(value).strip()
        if not raw:
            raise ValueError("金额为空")
        dec = Decimal(raw)
        if not dec.is_finite():
            raise ValueError("金额非法")
        quantized = dec.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        if strict and quantized != dec:
            raise ValueError("金额超过两位小数")
        if quantized < 0:
            raise ValueError("金额不能为负")
        return int(quantized * 100)
    except (InvalidOperation, ValueError) as e:
        raise ValueError(f"金额格式非法: {value}") from e


def _new_out_trade_no() -> str:
    """全局唯一商户订单号：时间（秒）+ 6 位随机数 + 4 位十六进制，冲突概率可忽略。"""
    return (
        "XQ"
        + datetime.now(_TZ).strftime("%Y%m%d%H%M%S")
        + f"{secrets.randbelow(1_000_000):06d}"
        + secrets.token_hex(2).upper()
    )


def _load_product_images(raw: Optional[str]) -> list[str]:
    """详情图 JSON 文本 → URL 数组；脏数据降级为空数组，不让商品接口 500。"""
    if not raw:
        return []
    try:
        value = json.loads(raw)
        if isinstance(value, list):
            return [str(item) for item in value if isinstance(item, str) and item][:20]
    except (ValueError, TypeError):
        pass
    return []


def _ok(data: Any = None, message: str = "success") -> dict:
    return {"code": 0, "message": message, "data": data}


async def _close_expired_orders(db: AsyncSession, user_id: Optional[int] = None) -> int:
    """超时关闭未支付订单（默认 30 分钟，PAY_ORDER_TIMEOUT_MINUTES 可配）。

    判定权威是 created_at（北京时间 ISO 字符串可直接字典序比较）；条件 UPDATE
    只动 pending_payment，重复执行幂等。返回本次关闭条数。
    """
    minutes = PAY.order_timeout_minutes
    if minutes <= 0:
        return 0
    cutoff = (datetime.now(_TZ) - timedelta(minutes=minutes)).strftime("%Y-%m-%dT%H:%M:%S")
    stmt = (
        update(ShopOrder)
        .where(
            ShopOrder.status == STATUS_PENDING_PAYMENT,
            ShopOrder.created_at < cutoff,
        )
        .values(status=STATUS_CANCELLED, updated_at=_now_iso())
    )
    if user_id is not None:
        stmt = stmt.where(ShopOrder.user_id == user_id)
    result = await db.execute(stmt)
    await db.commit()
    return result.rowcount or 0


# ── 审计日志 ────────────────────────────────────────────────────────
async def _audit(
    db: AsyncSession,
    admin: User,
    action: str,
    target_type: str = "",
    target_id: Any = "",
    detail: str = "",
) -> None:
    db.add(
        ShopAuditLog(
            operator_id=admin.id,
            operator_name=admin.username,
            action=action,
            target_type=target_type,
            target_id=str(target_id),
            detail=detail[:2000],
            created_at=_now_iso(),
        )
    )


# ── 序列化（对外一律 camelCase） ────────────────────────────────────
def _dump_product(p: ShopProduct, available_count: Optional[int] = None) -> dict:
    data = {
        "id": p.id,
        "name": p.name,
        "category": p.category,
        "description": p.description,
        "coverUrl": p.cover_url or "",
        "images": _load_product_images(p.images_json),
        "price": _cents_to_yuan(p.price_cents),
        "priceCents": p.price_cents,
        "isPublished": p.is_published,
        "sortOrder": p.sort_order,
        "createTime": p.created_at,
        "updateTime": p.updated_at,
    }
    if available_count is not None:
        data["availableCount"] = available_count
        data["inStock"] = available_count > 0
        data["lowStock"] = available_count < PAY.cdk_low_stock_threshold
    return data


async def _order_cdk_code(db: AsyncSession, order: ShopOrder) -> Optional[str]:
    if not order.cdk_id:
        return None
    row = await db.execute(select(ShopCdkCode.code).where(ShopCdkCode.id == order.cdk_id))
    return row.scalar_one_or_none()


def _order_expires_at(order: ShopOrder) -> Optional[str]:
    """订单支付有效期（北京时间 ISO，带 +08:00 便于前端按绝对时间倒计时）。

    禁用超时（PAY_ORDER_TIMEOUT_MINUTES<=0）时下发 None，前端不显示倒计时。
    """
    if PAY.order_timeout_minutes <= 0:
        return None
    try:
        created = datetime.strptime(order.created_at, "%Y-%m-%dT%H:%M:%S")
    except (TypeError, ValueError):
        return None
    expires = created + timedelta(minutes=PAY.order_timeout_minutes)
    return expires.strftime("%Y-%m-%dT%H:%M:%S+08:00")


async def _dump_order(db: AsyncSession, order: ShopOrder, reveal_cdk: bool = False) -> dict:
    cdk_code = await _order_cdk_code(db, order) if reveal_cdk else None
    return {
        "id": order.id,
        "outTradeNo": order.out_trade_no,
        "userId": order.user_id,
        "username": order.username,
        "productId": order.product_id,
        "productName": order.product_name,
        "amount": _cents_to_yuan(order.amount_cents),
        "amountCents": order.amount_cents,
        "status": order.status,
        "statusText": STATUS_LABELS.get(order.status, order.status),
        "expiresAt": _order_expires_at(order),
        "payType": order.pay_type,
        "tradeNo": order.trade_no,
        "paidAt": order.paid_at,
        "cdkCode": cdk_code,
        "createTime": order.created_at,
        "updateTime": order.updated_at,
    }


def _dump_notify_log(row: ShopPayNotifyLog) -> dict:
    return {
        "id": row.id,
        "outTradeNo": row.out_trade_no,
        "rawParams": row.raw_params,
        "signValid": row.sign_valid,
        "result": row.result,
        "message": row.message,
        "createTime": row.created_at,
    }


def _dump_import_log(row: ShopCdkImportLog) -> dict:
    return {
        "id": row.id,
        "productId": row.product_id,
        "filename": row.filename,
        "operatorId": row.operator_id,
        "totalCount": row.total_count,
        "successCount": row.success_count,
        "duplicateCount": row.duplicate_count,
        "invalidCount": row.invalid_count,
        "detail": row.detail,
        "createTime": row.created_at,
    }


def _dump_audit_log(row: ShopAuditLog) -> dict:
    return {
        "id": row.id,
        "operatorId": row.operator_id,
        "operatorName": row.operator_name,
        "action": row.action,
        "targetType": row.target_type,
        "targetId": row.target_id,
        "detail": row.detail,
        "createTime": row.created_at,
    }


def _paged(
    items: list[dict], total: int, page: int, page_size: int, extra: Optional[dict] = None
) -> dict:
    total_pages = (total + page_size - 1) // page_size if page_size > 0 else 0
    data = {
        "items": items,
        "page": page,
        "pageSize": page_size,
        "totalPages": total_pages,
        "total": total,
        "hasNext": page < total_pages,
        "hasPrev": page > 1,
    }
    if extra:
        data.update(extra)
    return data


# ── 请求模型 ────────────────────────────────────────────────────────
class OrderCreateRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    product_id: int = Field(..., alias="productId", gt=0, description="商品 ID")
    pay_type: str = Field("", alias="payType", max_length=32, description="支付方式 alipay/wxpay；空=收银台")


class ProductUpsertRequest(BaseModel):
    """后台商品新增 / 编辑（部分更新时未传字段保持原值）。"""

    model_config = ConfigDict(populate_by_name=True)

    name: Optional[str] = Field(None, min_length=1, max_length=100)
    category: Optional[str] = Field(None, max_length=50)
    description: Optional[str] = Field(None, max_length=2000)
    cover_url: Optional[str] = Field(None, alias="coverUrl", max_length=512, description="封面图 URL")
    images: Optional[list[str]] = Field(None, description="详情图 URL 数组（最多 20 张）")
    price: Optional[str | int | float] = Field(None, description="金额（元，两位小数）")
    is_published: Optional[int] = Field(None, alias="isPublished", ge=0, le=1)
    sort_order: Optional[int] = Field(None, alias="sortOrder")

    @field_validator("name", "category", "description", mode="before")
    @classmethod
    def _strip(cls, v):
        return v.strip() if isinstance(v, str) else v

    @field_validator("cover_url", mode="before")
    @classmethod
    def _strip_cover(cls, v):
        return v.strip() if isinstance(v, str) else v

    @field_validator("images", mode="before")
    @classmethod
    def _validate_images(cls, v):
        if v is None:
            return None
        if not isinstance(v, list):
            raise ValueError("images 必须是 URL 数组")
        out: list[str] = []
        for item in v:
            if not isinstance(item, str):
                raise ValueError("images 元素必须是 URL 字符串")
            url = item.strip()
            if not url:
                continue
            if not (
                url.startswith("/api/announcement/uploads/")
                or url.startswith("http://")
                or url.startswith("https://")
            ):
                raise ValueError("图片 URL 必须以 /api/announcement/uploads/ 或 http(s):// 开头")
            out.append(url[:512])
        if len(out) > 20:
            raise ValueError("详情图最多 20 张")
        return out

    @field_validator("price")
    @classmethod
    def _price_to_str(cls, v):
        return str(v) if v is not None else None


# ════════════════════════════════════════════════════════════════════
# 前台：商品 / 订单
# ════════════════════════════════════════════════════════════════════
async def _available_counts(db: AsyncSession) -> dict[int, int]:
    """按商品聚合可用未过期 CDK 数量（一次查询，避免 N+1）。"""
    now = _now_iso()
    result = await db.execute(
        select(ShopCdkCode.product_id, func.count(ShopCdkCode.id))
        .where(
            ShopCdkCode.status == CDK_AVAILABLE,
            (ShopCdkCode.expires_at.is_(None) | (ShopCdkCode.expires_at > now)),
        )
        .group_by(ShopCdkCode.product_id)
    )
    return {pid: count for pid, count in result.all()}


@router.get("/products")
async def front_products(db: AsyncSession = Depends(get_db)):
    """上架商品列表（FR-01）：含分类、价格、简要描述、有货/售罄状态。"""
    rows = (
        await db.execute(
            select(ShopProduct)
            .where(ShopProduct.is_published == 1)
            .order_by(ShopProduct.sort_order, ShopProduct.id)
        )
    ).scalars().all()
    counts = await _available_counts(db)
    return _ok([_dump_product(p, counts.get(p.id, 0)) for p in rows])


@router.get("/products/{product_id}")
async def front_product_detail(product_id: int, db: AsyncSession = Depends(get_db)):
    """商品详情（FR-02）：名称 / 价格 / 描述 / 库存状态。"""
    product = (await db.execute(select(ShopProduct).where(ShopProduct.id == product_id))).scalar_one_or_none()
    if product is None or product.is_published != 1:
        raise HTTPException(status_code=404, detail="商品不存在或已下架")
    counts = await _available_counts(db)
    return _ok(_dump_product(product, counts.get(product.id, 0)))


def _build_pay_form(order: ShopOrder, name: str) -> dict:
    """组装 V2 页面跳转支付表单（下单 / 重新支付共用）。

    ⚠️ 金额必须取订单快照 amount_cents，不能取商品当前价格——否则后台改价后
    重新支付会出现「支付成功但金额与订单不一致」而被回调拒绝。
    """
    if not PAY.pid or not PAY.merchant_private_key:
        raise HTTPException(status_code=503, detail="商城支付尚未配置完成，请联系管理员")
    pay_params: dict[str, str] = {
        "pid": PAY.pid,
        "out_trade_no": order.out_trade_no,
        "notify_url": PAY.notify_url,
        # {out_trade_no} 占位符在 .env 配一次即可，回跳直达订单详情
        "return_url": PAY.return_url.replace("{out_trade_no}", order.out_trade_no),
        "name": name,
        "money": _cents_to_yuan(order.amount_cents),
        "timestamp": str(int(time.time())),
    }
    if order.pay_type:
        pay_params["type"] = order.pay_type
    # sign_type 固定 RSA（V2 协议标识），签名内容里会被剔除，但仍随表单提交
    pay_params["sign_type"] = "RSA"
    try:
        pay_params["sign"] = rsa_sign(
            pay_params, PAY.merchant_private_key, PAY.sign_algorithm
        )
    except Exception as e:
        logger.error("发起支付加签失败: %s", e)
        raise HTTPException(status_code=503, detail="支付签名失败，请联系管理员") from e
    return {"action": PAY.submit_url, "method": "POST", "fields": pay_params}


@router.post("/orders")
async def front_create_order(
    data: OrderCreateRequest,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """下单（FR-03）：需登录；创建订单并返回快跑云 V2 自动提交表单参数。

    支付配置未就绪（pid / 私钥缺失）时直接 503，不产生孤儿待支付订单。
    """
    if not PAY.pid or not PAY.merchant_private_key:
        raise HTTPException(status_code=503, detail="商城支付尚未配置完成，请联系管理员")
    product = (await db.execute(select(ShopProduct).where(ShopProduct.id == data.product_id))).scalar_one_or_none()
    if product is None or product.is_published != 1:
        raise HTTPException(status_code=404, detail="商品不存在或已下架")

    now = _now_iso()
    order = ShopOrder(
        out_trade_no=_new_out_trade_no(),
        user_id=user.id,
        username=user.username,
        product_id=product.id,
        product_name=product.name,
        amount_cents=product.price_cents,
        status=STATUS_PENDING_PAYMENT,
        pay_type=data.pay_type or "",
        trade_no="",
        paid_at=None,
        cdk_id=None,
        created_at=now,
        updated_at=now,
    )
    db.add(order)
    await db.commit()
    await db.refresh(order)

    return _ok(
        {
            "order": await _dump_order(db, order),
            "payForm": _build_pay_form(order, product.name),
        },
        "订单已创建，请完成支付",
    )


@router.get("/orders")
async def front_orders(
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """当前用户订单列表（FR-04）：仅本人订单，按创建时间倒序。"""
    await _close_expired_orders(db, user_id=user.id)
    rows = (
        await db.execute(
            select(ShopOrder).where(ShopOrder.user_id == user.id).order_by(ShopOrder.id.desc())
        )
    ).scalars().all()
    return _ok([await _dump_order(db, o, reveal_cdk=True) for o in rows])


@router.get("/orders/{out_trade_no}")
async def front_order_detail(
    out_trade_no: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """订单详情（FR-04 / AV-09）：仅本人可见；CDK 只在 delivered 后下发。

    用 out_trade_no + user_id 双条件查询——非本人访问返回 404，不泄露订单是否存在。
    """
    # 先做本用户懒关闭，避免超时的待支付订单仍显示「可支付」
    await _close_expired_orders(db, user_id=user.id)
    order = (
        await db.execute(
            select(ShopOrder).where(
                ShopOrder.out_trade_no == out_trade_no, ShopOrder.user_id == user.id
            )
        )
    ).scalar_one_or_none()
    if order is None:
        raise HTTPException(status_code=404, detail="订单不存在")
    reveal = order.status == STATUS_DELIVERED
    return _ok(await _dump_order(db, order, reveal_cdk=reveal))


@router.post("/orders/{out_trade_no}/repay")
async def front_repay_order(
    out_trade_no: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """待支付订单重新发起支付：沿用原订单号与订单快照金额，仅重新加签。

    - 仅订单本人可操作（非本人 404，不泄露订单存在性）；
    - 仅 pending_payment 可重付，已支付 / 已取消订单 400；
    - 商品即便已下架也允许完成旧订单支付（用订单快照商品名与金额）。
    """
    # 超时订单先关闭，避免绕过前端直接调接口重付
    await _close_expired_orders(db, user_id=user.id)
    order = (
        await db.execute(
            select(ShopOrder).where(
                ShopOrder.out_trade_no == out_trade_no, ShopOrder.user_id == user.id
            )
        )
    ).scalar_one_or_none()
    if order is None:
        raise HTTPException(status_code=404, detail="订单不存在")
    if order.status != STATUS_PENDING_PAYMENT:
        raise HTTPException(status_code=400, detail="该订单无需或无法重新支付")

    return _ok(
        {
            "order": await _dump_order(db, order),
            "payForm": _build_pay_form(order, order.product_name),
        },
        "支付参数已刷新，请完成支付",
    )


# ════════════════════════════════════════════════════════════════════
# 支付异步通知（无鉴权，纯文本响应，包络例外）
# ════════════════════════════════════════════════════════════════════
async def _write_notify_log(
    params: dict[str, str], out_trade_no: str, sign_valid: bool, result: str, message: str
) -> None:
    """独立会话写通知日志：即使主处理事务回滚也能留下原始报文（PR-04）。"""
    try:
        async with async_session_maker() as session:
            session.add(
                ShopPayNotifyLog(
                    out_trade_no=out_trade_no,
                    raw_params=json.dumps(params, ensure_ascii=False),
                    sign_valid=1 if sign_valid else 0,
                    result=result,
                    message=message[:2000],
                    created_at=_now_iso(),
                )
            )
            await session.commit()
    except Exception as e:
        logger.error("写支付通知日志失败: %s", e)


async def _allocate_cdk(db: AsyncSession, order: ShopOrder) -> Optional[ShopCdkCode]:
    """事务内原子分配一枚可用未过期 CDK（CR-05 / PR-06）。

    失败返回 None（池空或全过期），调用方据此把订单置 pending_restock。
    两条 UPDATE 都不经 ORM：先作废已过期码，再用子查询条件更新抢占一枚码，
    以 rowcount 判定成败——SQLite 下这是并发不重复分配的可靠写法。
    """
    now = _now_iso()
    await db.execute(
        text(
            "UPDATE shop_cdk_codes SET status = :expired "
            "WHERE status = :available AND expires_at IS NOT NULL AND expires_at <= :now"
        ),
        {"expired": CDK_EXPIRED, "available": CDK_AVAILABLE, "now": now},
    )
    result = await db.execute(
        text(
            "UPDATE shop_cdk_codes SET status = :allocated, order_id = :oid, allocated_at = :now "
            "WHERE id = (SELECT id FROM shop_cdk_codes "
            "WHERE product_id = :pid AND status = :available "
            "AND (expires_at IS NULL OR expires_at > :now) ORDER BY id LIMIT 1)"
        ),
        {
            "allocated": CDK_ALLOCATED,
            "oid": order.id,
            "now": now,
            "pid": order.product_id,
            "available": CDK_AVAILABLE,
        },
    )
    if result.rowcount != 1:
        return None
    row = await db.execute(select(ShopCdkCode).where(ShopCdkCode.order_id == order.id))
    return row.scalar_one_or_none()


async def _finish_order(
    db: AsyncSession, order: ShopOrder, cdk: Optional[ShopCdkCode]
) -> ShopOrder:
    """把抢占成功的订单推进到终态：有码 delivered，无码 pending_restock。"""
    now = _now_iso()
    if cdk is not None:
        await db.execute(
            text(
                "UPDATE shop_orders SET status = :status, cdk_id = :cid, updated_at = :now "
                "WHERE id = :oid"
            ),
            {"status": STATUS_DELIVERED, "cid": cdk.id, "now": now, "oid": order.id},
        )
    else:
        await db.execute(
            text("UPDATE shop_orders SET status = :status, updated_at = :now WHERE id = :oid"),
            {"status": STATUS_PENDING_RESTOCK, "now": now, "oid": order.id},
        )
    await db.refresh(order)
    return order


@pay_router.get("/notify", response_class=PlainTextResponse)
async def pay_notify(request: Request, db: AsyncSession = Depends(get_db)):
    """快跑云 V2 异步通知（GET；无登录态/CSRF；返回纯文本 success/fail）。

    处理顺序严格按 PRD §7 / AV-02~04：验签 → trade_status → pid → 订单存在 →
    money 严格一致 → 条件更新抢占（幂等）→ 事务内分配 CDK。
    任何失败都写日志并返回 fail（非 success 即触发平台重试）。
    """
    params: dict[str, str] = dict(request.query_params)
    out_trade_no = params.get("out_trade_no", "")
    sign_value = params.get("sign", "")
    sign_valid = False
    try:
        # 1) 验签：必须包含实际收到的全部非空参数（含平台扩展字段）
        sign_valid = bool(
            PAY.platform_public_key
            and rsa_verify(params, PAY.platform_public_key, sign_value, PAY.sign_algorithm)
        )
        if not sign_valid:
            await _write_notify_log(params, out_trade_no, False, "fail", "验签失败")
            return PlainTextResponse("fail")

        # 2) 交易状态
        if params.get("trade_status") != "TRADE_SUCCESS":
            await _write_notify_log(params, out_trade_no, True, "fail", "trade_status 非 TRADE_SUCCESS")
            return PlainTextResponse("fail")

        # 3) 商户号
        if not PAY.pid or params.get("pid") != PAY.pid:
            await _write_notify_log(params, out_trade_no, True, "fail", "pid 不一致")
            return PlainTextResponse("fail")

        # 4) 订单存在
        order = (
            await db.execute(select(ShopOrder).where(ShopOrder.out_trade_no == out_trade_no))
        ).scalar_one_or_none()
        if order is None:
            await _write_notify_log(params, out_trade_no, True, "fail", "订单不存在")
            return PlainTextResponse("fail")

        # 5) 金额严格一致（Decimal / 分，禁止浮点）
        try:
            paid_cents = _yuan_to_cents(params.get("money", ""), strict=True)
        except ValueError:
            paid_cents = -1
        if paid_cents != order.amount_cents:
            await _write_notify_log(
                params,
                out_trade_no,
                True,
                "fail",
                f"金额不一致: 通知={params.get('money')} 订单={_cents_to_yuan(order.amount_cents)}",
            )
            return PlainTextResponse("fail")

        # 6) 幂等：终态直接返回 success，不重复分配（AV-03）
        # cancelled（超时关闭）订单若收到合法通知仍继续处理，避免玩家已付款却丢单
        if order.status not in _CLAIMABLE_STATUSES:
            note = f"订单已处理（{STATUS_LABELS.get(order.status, order.status)}），幂等返回"
            await _write_notify_log(params, out_trade_no, True, "success", note)
            return PlainTextResponse("success")
        late_paid = order.status == STATUS_CANCELLED

        # 7) 条件更新抢占：只有抢到的请求继续发货，并发重复通知只分配一枚
        # 用显式占位符展开 IN 列表（SQLAlchemy text() 不会自动展开元组参数）
        status_ph = ", ".join(f":st{i}" for i in range(len(_CLAIMABLE_STATUSES)))
        bind_values = {f"st{i}": s for i, s in enumerate(_CLAIMABLE_STATUSES)}
        now = _now_iso()
        claimed = await db.execute(
            text(
                "UPDATE shop_orders SET status = :paid, trade_no = :trade_no, pay_type = :pay_type, "
                f"paid_at = :now, updated_at = :now WHERE id = :oid AND status IN ({status_ph})"
            ),
            {
                "paid": STATUS_PAID_PENDING_ASSIGN,
                "trade_no": params.get("trade_no", ""),
                "pay_type": params.get("type", ""),
                "now": now,
                "oid": order.id,
                **bind_values,
            },
        )
        if claimed.rowcount != 1:
            await _write_notify_log(params, out_trade_no, True, "success", "并发通知已被其他请求处理，幂等返回")
            return PlainTextResponse("success")

        # 8) 事务内分配 CDK；无码则待补货（不展示空码）
        cdk = await _allocate_cdk(db, order)
        await _finish_order(db, order, cdk)
        if late_paid:
            # 超时关闭后又收到合法通知：自动恢复并发货，并留审计（钱已到账，不丢单）
            db.add(
                ShopAuditLog(
                    operator_id=0,
                    operator_name="system",
                    action="shop_order_timeout_late_paid",
                    target_type="order",
                    target_id=str(order.id),
                    detail=f"订单 {order.out_trade_no} 超时关闭后收到合法支付通知，已自动恢复并发货",
                    created_at=_now_iso(),
                )
            )
        await db.commit()

        note = (
            f"支付成功并分配 CDK（id={cdk.id}）"
            if cdk is not None
            else "支付成功但 CDK 池为空/全部过期，订单进入待补货"
        )
        if late_paid:
            note = "超时关闭后收到合法通知，已自动恢复订单：" + note
        await _write_notify_log(params, out_trade_no, True, "success", note)
        return PlainTextResponse("success")
    except Exception as e:
        logger.exception("支付通知处理异常: %s", e)
        try:
            await db.rollback()
        except Exception:
            pass
        await _write_notify_log(params, out_trade_no, sign_valid, "fail", f"系统异常: {type(e).__name__}: {e}")
        return PlainTextResponse("fail")


# ════════════════════════════════════════════════════════════════════
# 后台：商品管理
# ════════════════════════════════════════════════════════════════════
@admin_router.get("/products")
async def admin_products(
    page: int = Query(default=1, ge=1),
    pageSize: int = Query(default=10, ge=1, le=100),
    keyword: str = Query(default="", description="按名称模糊搜索"),
    db: AsyncSession = Depends(get_db),
    _admin: User = Depends(require_admin),
):
    """后台商品列表（含各商品可用 CDK 数量与预警）。"""
    page_size = min(max(pageSize, 1), 100)
    stmt = select(ShopProduct)
    count_stmt = select(func.count()).select_from(ShopProduct)
    if keyword:
        stmt = stmt.where(ShopProduct.name.contains(keyword))
        count_stmt = count_stmt.where(ShopProduct.name.contains(keyword))
    total = (await db.execute(count_stmt)).scalar_one()
    rows = (
        await db.execute(
            stmt.order_by(ShopProduct.sort_order, ShopProduct.id).offset((page - 1) * page_size).limit(page_size)
        )
    ).scalars().all()
    counts = await _available_counts(db)
    return _ok(
        _paged([_dump_product(p, counts.get(p.id, 0)) for p in rows], total, page, page_size)
    )


@admin_router.post("/products")
async def admin_create_product(
    data: ProductUpsertRequest,
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(require_admin),
):
    """新增商品。"""
    if not data.name:
        raise HTTPException(status_code=400, detail="商品名称不能为空")
    if data.price is None:
        raise HTTPException(status_code=400, detail="请填写商品价格")
    try:
        price_cents = _yuan_to_cents(data.price, strict=True)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    now = _now_iso()
    product = ShopProduct(
        name=data.name,
        category=data.category or "",
        description=data.description or "",
        cover_url=data.cover_url or "",
        images_json=json.dumps(data.images or [], ensure_ascii=False),
        price_cents=price_cents,
        is_published=data.is_published or 0,
        sort_order=data.sort_order or 0,
        created_at=now,
        updated_at=now,
    )
    db.add(product)
    await _audit(db, admin, "shop_product_create", "product", 0, f"新增商品「{product.name}」")
    await db.commit()
    await db.refresh(product)
    return _ok(_dump_product(product), "商品已创建")


@admin_router.put("/products/{product_id}")
async def admin_update_product(
    product_id: int,
    data: ProductUpsertRequest,
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(require_admin),
):
    """编辑商品 / 上下架（部分更新）。"""
    product = (await db.execute(select(ShopProduct).where(ShopProduct.id == product_id))).scalar_one_or_none()
    if product is None:
        raise HTTPException(status_code=404, detail="商品不存在")
    changes: list[str] = []
    if data.name is not None:
        product.name = data.name
        changes.append("名称")
    if data.category is not None:
        product.category = data.category
    if data.description is not None:
        product.description = data.description
    if data.cover_url is not None:
        product.cover_url = data.cover_url
        changes.append("封面")
    if data.images is not None:
        product.images_json = json.dumps(data.images, ensure_ascii=False)
        changes.append("详情图")
    if data.price is not None:
        try:
            product.price_cents = _yuan_to_cents(data.price, strict=True)
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e)) from e
        changes.append("价格")
    if data.is_published is not None:
        product.is_published = data.is_published
        changes.append("上架状态" if data.is_published else "下架")
    if data.sort_order is not None:
        product.sort_order = data.sort_order
    product.updated_at = _now_iso()
    await _audit(
        db,
        admin,
        "shop_product_update",
        "product",
        product_id,
        f"编辑商品「{product.name}」: {', '.join(changes) or '无变更'}",
    )
    await db.commit()
    await db.refresh(product)
    return _ok(_dump_product(product), "商品已更新")


# ════════════════════════════════════════════════════════════════════
# 后台：订单管理
# ════════════════════════════════════════════════════════════════════
@admin_router.get("/orders")
async def admin_orders(
    page: int = Query(default=1, ge=1),
    pageSize: int = Query(default=10, ge=1, le=100),
    outTradeNo: str = Query(default="", description="订单号模糊搜索"),
    username: str = Query(default="", description="玩家账号模糊搜索"),
    status: str = Query(default="", description="订单状态精确筛选"),
    db: AsyncSession = Depends(get_db),
    _admin: User = Depends(require_admin),
):
    """后台订单列表（PRD AR-02）：按订单号 / 玩家 / 状态筛选。"""
    await _close_expired_orders(db)  # 管理员查看时全局兜底关闭超时订单
    page_size = min(max(pageSize, 1), 100)
    stmt = select(ShopOrder)
    count_stmt = select(func.count()).select_from(ShopOrder)
    if outTradeNo:
        stmt = stmt.where(ShopOrder.out_trade_no.contains(outTradeNo))
        count_stmt = count_stmt.where(ShopOrder.out_trade_no.contains(outTradeNo))
    if username:
        stmt = stmt.where(ShopOrder.username.contains(username))
        count_stmt = count_stmt.where(ShopOrder.username.contains(username))
    if status:
        stmt = stmt.where(ShopOrder.status == status)
        count_stmt = count_stmt.where(ShopOrder.status == status)
    total = (await db.execute(count_stmt)).scalar_one()
    rows = (
        await db.execute(stmt.order_by(ShopOrder.id.desc()).offset((page - 1) * page_size).limit(page_size))
    ).scalars().all()
    return _ok(_paged([await _dump_order(db, o, reveal_cdk=True) for o in rows], total, page, page_size))


@admin_router.get("/orders/{order_id}")
async def admin_order_detail(
    order_id: int,
    db: AsyncSession = Depends(get_db),
    _admin: User = Depends(require_admin),
):
    """订单详情：支付信息 + CDK + 全部支付通知日志（PRD AR-02）。"""
    order = (await db.execute(select(ShopOrder).where(ShopOrder.id == order_id))).scalar_one_or_none()
    if order is None:
        raise HTTPException(status_code=404, detail="订单不存在")
    logs = (
        await db.execute(
            select(ShopPayNotifyLog)
            .where(ShopPayNotifyLog.out_trade_no == order.out_trade_no)
            .order_by(ShopPayNotifyLog.id.desc())
            .limit(50)
        )
    ).scalars().all()
    cdk_info = None
    if order.cdk_id:
        cdk = (await db.execute(select(ShopCdkCode).where(ShopCdkCode.id == order.cdk_id))).scalar_one_or_none()
        if cdk is not None:
            cdk_info = {
                "id": cdk.id,
                "code": cdk.code,
                "status": cdk.status,
                "statusText": CDK_STATUS_LABELS.get(cdk.status, cdk.status),
                "batchNo": cdk.batch_no,
                "expiresAt": cdk.expires_at,
                "allocatedAt": cdk.allocated_at,
            }
    return _ok(
        {
            "order": await _dump_order(db, order, reveal_cdk=True),
            "cdk": cdk_info,
            "payLogs": [_dump_notify_log(log) for log in logs],
        }
    )


@admin_router.post("/orders/{order_id}/assign")
async def admin_assign_order(
    order_id: int,
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(require_admin),
):
    """待补货订单手动补发（CR-07 / AV-07）：补导入 CDK 后触发分配，写审计。"""
    order = (await db.execute(select(ShopOrder).where(ShopOrder.id == order_id))).scalar_one_or_none()
    if order is None:
        raise HTTPException(status_code=404, detail="订单不存在")
    if order.status not in (STATUS_PENDING_RESTOCK, STATUS_PAID_PENDING_ASSIGN):
        raise HTTPException(status_code=400, detail="仅待补货 / 已支付待分配订单可手动补发")

    allowed = (STATUS_PENDING_RESTOCK, STATUS_PAID_PENDING_ASSIGN)
    status_ph = ", ".join(f":st{i}" for i in range(len(allowed)))
    bind_values = {f"st{i}": s for i, s in enumerate(allowed)}
    now = _now_iso()
    claimed = await db.execute(
        text(
            "UPDATE shop_orders SET status = :paid, updated_at = :now "
            f"WHERE id = :oid AND status IN ({status_ph})"
        ),
        {
            "paid": STATUS_PAID_PENDING_ASSIGN,
            "now": now,
            "oid": order.id,
            **bind_values,
        },
    )
    if claimed.rowcount != 1:
        raise HTTPException(status_code=400, detail="订单状态已被其他操作改变，请刷新后重试")

    cdk = await _allocate_cdk(db, order)
    await _finish_order(db, order, cdk)
    await _audit(
        db,
        admin,
        "shop_order_assign",
        "order",
        order.id,
        f"手动补发订单 {order.out_trade_no}：{'成功' if cdk else '仍无可用 CDK'}",
    )
    if cdk is None:
        await db.commit()
        raise HTTPException(status_code=400, detail="仍无可用 CDK，请先导入库存后再补发")
    await db.commit()
    return _ok(await _dump_order(db, order, reveal_cdk=True), "补发成功")


# ════════════════════════════════════════════════════════════════════
# 后台：CDK 导入 / 库存 / 作废
# ════════════════════════════════════════════════════════════════════
def _normalize_expires_at(raw: Optional[str]) -> Optional[str]:
    """CSV expires_at → 北京时间 ISO（YYYY-MM-DDTHH:MM:SS）；空 = 永不过期。"""
    if not raw:
        return None
    text = str(raw).strip().replace("T", " ")
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(text, fmt).strftime("%Y-%m-%dT%H:%M:%S")
        except ValueError:
            continue
    raise ValueError(f"expires_at 格式非法: {raw}")


def _parse_cdk_file(content: bytes) -> list[dict[str, str]]:
    """解析 CDK 文件（CSV 表头 code 或每行一个 code），返回行字典列表。"""
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError as e:
        raise HTTPException(status_code=400, detail="文件必须是 UTF-8 编码") from e
    first_line = next((line for line in text.splitlines() if line.strip()), "")
    if "code" in first_line.lower().replace('"', "") and "," in first_line:
        reader = csv.DictReader(io.StringIO(text))
        return [
            {
                "code": (row.get("code") or "").strip(),
                "expires_at": (row.get("expires_at") or "").strip(),
                "batch_no": (row.get("batch_no") or "").strip(),
                "remark": (row.get("remark") or "").strip(),
            }
            for row in reader
        ]
    return [{"code": line.strip(), "expires_at": "", "batch_no": "", "remark": ""} for line in text.splitlines()]


@admin_router.get("/cdk/template")
async def admin_cdk_template(_admin: User = Depends(require_admin)):
    """下载 CDK 导入模板（CR-01）：UTF-8 CSV（带 BOM，Excel 直接打开不乱码）。

    表头固定 code，可选 expires_at（北京时间 YYYY-MM-DD HH:MM:SS）/ batch_no / remark。
    示例行仅演示格式，导入前请删除或替换，避免把示例码当成真实库存。
    """
    content = (
        "\ufeff"
        "code,expires_at,batch_no,remark\n"
        "EXAMPLE-CODE-REPLACE-ME,,示例批次,请删除或替换本行后导入\n"
        "EXAMPLE-CODE-WITH-EXPIRY,2030-12-31 23:59:59,示例批次,有效期示例（北京时间）\n"
    )
    return Response(
        content=content.encode("utf-8"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="cdk-import-template.csv"'},
    )


@admin_router.post("/cdk/import")
async def admin_import_cdk(
    productId: int = Form(..., description="所属商品 ID"),
    file: UploadFile = File(..., description="CSV 或每行一个 code 的 UTF-8 文本，≤5MB"),
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(require_admin),
):
    """CDK 导入（CR-01~03）：重复码/非法行跳过并统计，生成导入报告与审计。"""
    product = (await db.execute(select(ShopProduct).where(ShopProduct.id == productId))).scalar_one_or_none()
    if product is None:
        raise HTTPException(status_code=404, detail="商品不存在")
    content = await file.read()
    if len(content) > IMPORT_MAX_BYTES:
        raise HTTPException(status_code=400, detail="文件超过 5MB 上限")
    rows = _parse_cdk_file(content)

    now = _now_iso()
    seen: set[str] = set()
    existing: set[str] = set(
        (await db.execute(select(ShopCdkCode.code))).scalars().all()
    )
    to_add: list[ShopCdkCode] = []
    duplicates = invalids = 0
    skip_detail: list[str] = []

    for row in rows:
        code = row.get("code", "").strip()
        if not code:
            invalids += 1
            continue
        if code in seen or code in existing:
            duplicates += 1
            if len(skip_detail) < 20:
                skip_detail.append(f"重复跳过: {code}")
            continue
        seen.add(code)
        try:
            expires_at = _normalize_expires_at(row.get("expires_at"))
        except ValueError:
            invalids += 1
            if len(skip_detail) < 20:
                skip_detail.append(f"有效期非法跳过: {code}")
            continue
        status = CDK_AVAILABLE
        if expires_at and expires_at <= now:
            status = CDK_EXPIRED  # 导入时已过期的码直接落 expired，绝不进可用池（AV-08）
        to_add.append(
            ShopCdkCode(
                code=code,
                product_id=productId,
                status=status,
                order_id=None,
                expires_at=expires_at,
                batch_no=(row.get("batch_no") or "")[:64],
                remark=(row.get("remark") or "")[:255],
                imported_by=admin.id,
                imported_at=now,
                allocated_at=None,
            )
        )

    db.add_all(to_add)
    log = ShopCdkImportLog(
        product_id=productId,
        filename=(file.filename or "")[:255],
        operator_id=admin.id,
        total_count=len(rows),
        success_count=len(to_add),
        duplicate_count=duplicates,
        invalid_count=invalids,
        detail="; ".join(skip_detail),
        created_at=now,
    )
    db.add(log)
    await _audit(
        db,
        admin,
        "shop_cdk_import",
        "product",
        productId,
        f"导入 CDK: 成功 {len(to_add)} / 重复 {duplicates} / 非法 {invalids}（{file.filename}）",
    )
    await db.commit()
    return _ok(_dump_import_log(log), "导入完成")


@admin_router.get("/cdk")
async def admin_cdk_list(
    page: int = Query(default=1, ge=1),
    pageSize: int = Query(default=10, ge=1, le=100),
    productId: Optional[int] = Query(default=None, description="按商品筛选"),
    status: str = Query(default="", description="按 CDK 状态筛选"),
    db: AsyncSession = Depends(get_db),
    _admin: User = Depends(require_admin),
):
    """CDK 库存 / 列表：按商品、状态筛选；附带各商品可用数量与预警。"""
    page_size = min(max(pageSize, 1), 100)
    stmt = select(ShopCdkCode)
    count_stmt = select(func.count()).select_from(ShopCdkCode)
    if productId is not None:
        stmt = stmt.where(ShopCdkCode.product_id == productId)
        count_stmt = count_stmt.where(ShopCdkCode.product_id == productId)
    if status:
        stmt = stmt.where(ShopCdkCode.status == status)
        count_stmt = count_stmt.where(ShopCdkCode.status == status)
    total = (await db.execute(count_stmt)).scalar_one()
    rows = (
        await db.execute(stmt.order_by(ShopCdkCode.id.desc()).offset((page - 1) * page_size).limit(page_size))
    ).scalars().all()

    counts = await _available_counts(db)
    products = (await db.execute(select(ShopProduct).order_by(ShopProduct.sort_order, ShopProduct.id))).scalars().all()
    stock = [
        {
            "productId": p.id,
            "productName": p.name,
            "availableCount": counts.get(p.id, 0),
            "lowStock": counts.get(p.id, 0) < PAY.cdk_low_stock_threshold,
        }
        for p in products
    ]
    items = [
        {
            "id": c.id,
            "code": c.code,
            "productId": c.product_id,
            "status": c.status,
            "statusText": CDK_STATUS_LABELS.get(c.status, c.status),
            "orderId": c.order_id,
            "expiresAt": c.expires_at,
            "batchNo": c.batch_no,
            "remark": c.remark,
            "importedBy": c.imported_by,
            "importedAt": c.imported_at,
            "allocatedAt": c.allocated_at,
        }
        for c in rows
    ]
    return _ok(
        _paged(
            items,
            total,
            page,
            page_size,
            {"stock": stock, "lowStockThreshold": PAY.cdk_low_stock_threshold},
        )
    )


@admin_router.post("/cdk/{cdk_id}/void")
async def admin_void_cdk(
    cdk_id: int,
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(require_admin),
):
    """手动作废可用 CDK（CR-08）：已分配/已作废/已过期的码不允许作废。"""
    cdk = (await db.execute(select(ShopCdkCode).where(ShopCdkCode.id == cdk_id))).scalar_one_or_none()
    if cdk is None:
        raise HTTPException(status_code=404, detail="CDK 不存在")
    if cdk.status != CDK_AVAILABLE:
        raise HTTPException(status_code=400, detail="仅可用状态的 CDK 可以作废")
    cdk.status = CDK_VOID
    await _audit(db, admin, "shop_cdk_void", "cdk", cdk_id, f"作废 CDK {cdk.code}")
    await db.commit()
    await db.refresh(cdk)
    return _ok({"id": cdk.id, "code": cdk.code, "status": cdk.status}, "已作废")


# ════════════════════════════════════════════════════════════════════
# 后台：日志查询
# ════════════════════════════════════════════════════════════════════
@admin_router.get("/logs/pay-notify")
async def admin_pay_notify_logs(
    page: int = Query(default=1, ge=1),
    pageSize: int = Query(default=10, ge=1, le=100),
    outTradeNo: str = Query(default="", description="订单号模糊搜索"),
    result: str = Query(default="", description="success/fail"),
    db: AsyncSession = Depends(get_db),
    _admin: User = Depends(require_admin),
):
    """支付通知日志（PR-04 / AR-04）。"""
    page_size = min(max(pageSize, 1), 100)
    stmt = select(ShopPayNotifyLog)
    count_stmt = select(func.count()).select_from(ShopPayNotifyLog)
    if outTradeNo:
        stmt = stmt.where(ShopPayNotifyLog.out_trade_no.contains(outTradeNo))
        count_stmt = count_stmt.where(ShopPayNotifyLog.out_trade_no.contains(outTradeNo))
    if result:
        stmt = stmt.where(ShopPayNotifyLog.result == result)
        count_stmt = count_stmt.where(ShopPayNotifyLog.result == result)
    total = (await db.execute(count_stmt)).scalar_one()
    rows = (
        await db.execute(stmt.order_by(ShopPayNotifyLog.id.desc()).offset((page - 1) * page_size).limit(page_size))
    ).scalars().all()
    return _ok(_paged([_dump_notify_log(r) for r in rows], total, page, page_size))


@admin_router.get("/logs/cdk-import")
async def admin_cdk_import_logs(
    page: int = Query(default=1, ge=1),
    pageSize: int = Query(default=10, ge=1, le=100),
    productId: Optional[int] = Query(default=None),
    db: AsyncSession = Depends(get_db),
    _admin: User = Depends(require_admin),
):
    """CDK 导入日志（AR-04）。"""
    page_size = min(max(pageSize, 1), 100)
    stmt = select(ShopCdkImportLog)
    count_stmt = select(func.count()).select_from(ShopCdkImportLog)
    if productId is not None:
        stmt = stmt.where(ShopCdkImportLog.product_id == productId)
        count_stmt = count_stmt.where(ShopCdkImportLog.product_id == productId)
    total = (await db.execute(count_stmt)).scalar_one()
    rows = (
        await db.execute(stmt.order_by(ShopCdkImportLog.id.desc()).offset((page - 1) * page_size).limit(page_size))
    ).scalars().all()
    return _ok(_paged([_dump_import_log(r) for r in rows], total, page, page_size))


@admin_router.get("/logs/audit")
async def admin_audit_logs(
    page: int = Query(default=1, ge=1),
    pageSize: int = Query(default=10, ge=1, le=100),
    action: str = Query(default="", description="按动作精确筛选"),
    db: AsyncSession = Depends(get_db),
    _admin: User = Depends(require_admin),
):
    """商城操作审计日志（导入 / 作废 / 补发 / 商品编辑）。"""
    page_size = min(max(pageSize, 1), 100)
    stmt = select(ShopAuditLog)
    count_stmt = select(func.count()).select_from(ShopAuditLog)
    if action:
        stmt = stmt.where(ShopAuditLog.action == action)
        count_stmt = count_stmt.where(ShopAuditLog.action == action)
    total = (await db.execute(count_stmt)).scalar_one()
    rows = (
        await db.execute(stmt.order_by(ShopAuditLog.id.desc()).offset((page - 1) * page_size).limit(page_size))
    ).scalars().all()
    return _ok(_paged([_dump_audit_log(r) for r in rows], total, page, page_size))
