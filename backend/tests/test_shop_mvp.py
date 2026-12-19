"""商城 MVP 后端回归测试（AV-01 ~ AV-11 的核心链路）。

运行（需 fastapi/httpx/cryptography 等依赖）：
    cd backend && python3 -m pytest tests/test_shop_mvp.py -q
或直接用 python 执行：
    cd backend && python3 tests/test_shop_mvp.py

测试在进程启动前设置独立的临时 SQLite 与测试密钥，不触碰真实数据 / 真实支付配置。
"""
import asyncio
import base64
import json
import os
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

TMP_DIR = Path(tempfile.mkdtemp(prefix="xqly-shop-test-"))

# ── 必须在 import app 之前设置环境变量 ─────────────────────────────
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

_merchant_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
_platform_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)


def _pem(key, private: bool) -> str:
    data = (
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
        if private
        else key.public_key().public_bytes(
            serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
        )
    )
    # 模拟 .env 单行写法：字面量 \n
    return data.decode("ascii").replace("\n", "\\n")


os.environ["ANNOUNCEMENT_DB"] = str(TMP_DIR / "announcements.db")
os.environ["JWT_SECRET"] = "shop-mvp-test-secret"
os.environ["PAY_PID"] = "12345678"
os.environ["PAY_MERCHANT_PRIVATE_KEY"] = _pem(_merchant_key, True)
os.environ["PAY_PLATFORM_PUBLIC_KEY"] = _pem(_platform_key, False)
os.environ["PAY_NOTIFY_URL"] = "https://example.com/api/pay/notify"
os.environ["PAY_RETURN_URL"] = "https://example.com/shop/orders/{out_trade_no}"
os.environ["PAY_SIGN_ALGORITHM"] = "RSA2"
os.environ["PAY_CDK_LOW_STOCK_THRESHOLD"] = "10"

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

from fastapi.testclient import TestClient  # noqa: E402

from app.auth.security import create_access_token  # noqa: E402
from app.config import PAY  # noqa: E402
from app.database import (  # noqa: E402
    ShopCdkCode,
    ShopOrder,
    async_session_maker,
    init_db,
)
from app.main import app  # noqa: E402
from app.pay_sign import build_sign_content, sign, verify  # noqa: E402
from sqlalchemy import select, func, text  # noqa: E402

client = TestClient(app)

ADMIN_TOKEN = create_access_token("shop-admin", "admin")
USER_TOKEN = create_access_token("player1", "user")
USER2_TOKEN = create_access_token("player2", "user")


def H(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def make_notify_params(order, money: str, **overrides) -> dict:
    """构造一条已用平台私钥加签的合法异步通知（模拟快跑云）。"""
    params = {
        "pid": PAY.pid,
        "trade_no": "PLAT202612190001",
        "out_trade_no": order["outTradeNo"],
        "api_trade_no": "API001",
        "type": "alipay",
        "trade_status": "TRADE_SUCCESS",
        "addtime": "2026-12-19 15:00:00",
        "endtime": "2026-12-19 15:01:00",
        "name": order["productName"],
        "money": money,
        "param": "",
        "buyer": "buyer@example.com",
        "timestamp": str(int(__import__("time").time())),
        "sign_type": "RSA",
    }
    params.update(overrides)
    # 用平台私钥签名（真实场景由快跑云用平台私钥签，商城用 PAY_PLATFORM_PUBLIC_KEY 验）
    params["sign"] = sign(params, _pem_bytes(_platform_key), PAY.sign_algorithm)
    return params


def _pem_bytes(key) -> str:
    return key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ).decode("ascii")


def setup_users():
    asyncio.run(init_db())

    async def _seed():
        from app.database import User

        async with async_session_maker() as db:
            for name, role in (("shop-admin", "admin"), ("player1", "user"), ("player2", "user")):
                if (await db.execute(select(User).where(User.username == name))).scalar_one_or_none():
                    continue
                db.add(
                    User(
                        username=name,
                        nickname=name,
                        email=f"{name}@example.com",
                        password_hash="x",
                        role=role,
                        status=1,
                        avatar="",
                        email_verified=1,
                        create_time="2026-12-19T00:00:00",
                    )
                )
            await db.commit()

    asyncio.run(_seed())


def run_all():
    setup_users()
    results = []

    def check(name, cond, extra=""):
        results.append((name, bool(cond), extra))
        print(("PASS " if cond else "FAIL ") + name + (f" — {extra}" if extra else ""))

    # ── 1. 签名 / 验签 ────────────────────────────────────────────
    params = {"b": "2", "a": "1", "empty": "", "sign_type": "RSA", "sign": "old"}
    content = build_sign_content(params)
    check("签名串剔除空值与 sign/sign_type 且 ASCII 升序", content == "a=1&b=2", content)
    sig = sign(params, _pem_bytes(_merchant_key), "RSA2")
    check("RSA2 签名可被公钥验证", verify(params, _pem(_merchant_key, False).replace("\\n", "\n"), sig, "RSA2"))
    check("篡改参数后验签失败", not verify({**params, "a": "9"}, _pem(_merchant_key, False).replace("\\n", "\n"), sig, "RSA2"))

    # ── 2. 商品管理 ──────────────────────────────────────────────
    r = client.post(
        "/api/admin/shop/products",
        headers=H(ADMIN_TOKEN),
        json={
            "name": "测试月卡", "category": "权限", "description": "30 天权限", "price": "19.90", "isPublished": 1,
            "coverUrl": "/api/announcement/uploads/202612/cover.png",
            "images": ["/api/announcement/uploads/202612/1.png", "/api/announcement/uploads/202612/2.png"],
        },
    )
    check("后台创建商品", r.status_code == 200 and r.json()["code"] == 0, r.text[:200])
    product_id = r.json()["data"]["id"]

    r = client.get("/api/shop/products")
    check("前台商品列表仅上架商品", r.status_code == 200 and len(r.json()["data"]) == 1, r.text[:200])
    check("商品对外价格为元字符串", r.json()["data"][0]["price"] == "19.90")
    p0 = r.json()["data"][0]
    check("商品下发封面与详情多图",
          p0["coverUrl"] == "/api/announcement/uploads/202612/cover.png"
          and len(p0["images"]) == 2, json.dumps(p0, ensure_ascii=False)[:200])

    r = client.post("/api/admin/shop/products", headers=H(USER_TOKEN), json={"name": "x", "price": "1"})
    check("普通用户访问后台商品接口被拒 403", r.status_code == 403)

    # ── 3. CDK 导入：重复码 / 非法行 / 已过期码 ───────────────────
    files = {
        "file": (
            "cdk.csv",
            "code,expires_at,batch_no,remark\n"
            "CODE-A001,,B1,第一批\n"
            "CODE-A002,2030-01-01 00:00:00,B1,\n"
            "CODE-A001,,B1,重复码\n"
            "CODE-A003,2020-01-01 00:00:00,B1,已过期\n"
            ",2026-01-01 00:00:00,B1,非法行\n".encode("utf-8"),
            "text/csv",
        )
    }
    r = client.post("/api/admin/shop/cdk/import", headers=H(ADMIN_TOKEN), data={"productId": str(product_id)}, files=files)
    check("CDK 导入生成报告", r.status_code == 200 and r.json()["code"] == 0, r.text[:200])
    report = r.json()["data"]
    check("导入统计正确（成功2/重复1/非法1，过期码落 expired 计入成功）",
          report["totalCount"] == 5 and report["successCount"] == 3 and report["duplicateCount"] == 1 and report["invalidCount"] == 1,
          json.dumps(report, ensure_ascii=False))

    def cdk_status(code):
        async def _q():
            async with async_session_maker() as db:
                row = (await db.execute(select(ShopCdkCode).where(ShopCdkCode.code == code))).scalar_one_or_none()
                return row.status if row else None
        return asyncio.run(_q())

    check("已过期码不进可用池", cdk_status("CODE-A003") == "expired")

    # 导入模板下载（管理员；UTF-8 BOM CSV）
    r = client.get("/api/admin/shop/cdk/template", headers=H(ADMIN_TOKEN))
    check(
        "下载 CDK 导入模板返回带 BOM 的 CSV",
        r.status_code == 200
        and r.text.startswith("\ufeffcode,expires_at,batch_no,remark")
        and "attachment" in r.headers.get("content-disposition", ""),
        r.text[:80],
    )
    check("普通用户不能下载导入模板",
          client.get("/api/admin/shop/cdk/template", headers=H(USER_TOKEN)).status_code == 403)

    # ── 4. 下单 + 支付表单 ────────────────────────────────────────
    r = client.post("/api/shop/orders", headers=H(USER_TOKEN), json={"productId": product_id})
    check("登录用户下单成功", r.status_code == 200 and r.json()["code"] == 0, r.text[:200])
    created = r.json()["data"]
    order = created["order"]
    pay_form = created["payForm"]
    fields = pay_form["fields"]
    check("支付表单含 sign/sign_type/timestamp",
          bool(fields.get("sign")) and fields.get("sign_type") == "RSA" and bool(fields.get("timestamp")))
    check("支付表单金额两位小数", fields["money"] == "19.90")
    check("return_url 回填订单号", order["outTradeNo"] in fields["return_url"])
    # 商户私钥签名 → 用商户公钥验证（认证发起链路）
    merchant_pub = _pem(_merchant_key, False).replace("\\n", "\n")
    check("支付请求签名有效", verify(fields, merchant_pub, fields["sign"], "RSA2"))
    expires = datetime.strptime(order["expiresAt"], "%Y-%m-%dT%H:%M:%S+08:00")
    created = datetime.strptime(order["createTime"], "%Y-%m-%dT%H:%M:%S")
    check("订单下发 30 分钟支付有效期", expires - created == timedelta(minutes=30), order["expiresAt"])

    r2 = client.get(f"/api/shop/orders/{order['outTradeNo']}", headers=H(USER2_TOKEN))
    check("非本人访问订单详情返回 404", r2.status_code == 404)

    # 待支付订单重新发起支付
    rr = client.post(f"/api/shop/orders/{order['outTradeNo']}/repay", headers=H(USER_TOKEN))
    check("待支付订单可重新发起支付", rr.status_code == 200, rr.text[:200])
    repay_form = rr.json()["data"]["payForm"]
    check("重付沿用原订单号与快照金额",
          repay_form["fields"]["out_trade_no"] == order["outTradeNo"]
          and repay_form["fields"]["money"] == "19.90")
    check("重付签名有效",
          verify(repay_form["fields"], merchant_pub, repay_form["fields"]["sign"], "RSA2"))
    check("非本人重付返回 404",
          client.post(f"/api/shop/orders/{order['outTradeNo']}/repay", headers=H(USER2_TOKEN)).status_code == 404)

    # ── 5. 异步通知：验签通过 → 分配 CDK ──────────────────────────
    notify = make_notify_params(order, "19.90")
    r = client.get("/api/pay/notify", params=notify)

    async def _latest_notify_log():
        from app.database import ShopPayNotifyLog

        async with async_session_maker() as db:
            row = (
                await db.execute(select(ShopPayNotifyLog).order_by(ShopPayNotifyLog.id.desc()).limit(1))
            ).scalar_one_or_none()
            return f"signValid={row.sign_valid}, result={row.result}, message={row.message}" if row else "no log"

    check("合法通知返回 success", r.status_code == 200 and r.text == "success", asyncio.run(_latest_notify_log()))
    r = client.get(f"/api/shop/orders/{order['outTradeNo']}", headers=H(USER_TOKEN))
    delivered = r.json()["data"]
    check("订单进入已发放 CDK 并展示唯一码",
          delivered["status"] == "delivered" and bool(delivered.get("cdkCode")), json.dumps(delivered, ensure_ascii=False)[:300])
    cdk_code = delivered["cdkCode"]
    check("过期码未被分配", cdk_code != "CODE-A003")
    check("已发放订单不能重新支付",
          client.post(f"/api/shop/orders/{order['outTradeNo']}/repay", headers=H(USER_TOKEN)).status_code == 400)

    # ── 6. 幂等 ──────────────────────────────────────────────────
    for _ in range(2):
        r = client.get("/api/pay/notify", params=notify)
        check("重复通知仍返回 success", r.text == "success")

    async def _count_allocated():
        async with async_session_maker() as db:
            return (await db.execute(select(func.count(ShopCdkCode.id)).where(ShopCdkCode.order_id == order["id"]))).scalar_one()

    check("同一订单只分配一枚 CDK", asyncio.run(_count_allocated()) == 1)

    # ── 7. 篡改金额 / pid 被拒 ────────────────────────────────────
    bad = make_notify_params(order, "0.01")
    r = client.get("/api/pay/notify", params=bad)
    check("篡改金额通知返回 fail", r.text == "fail")
    bad_sign = dict(notify)
    bad_sign["sign"] = base64.b64encode(b"badsignature").decode("ascii")
    r = client.get("/api/pay/notify", params=bad_sign)
    check("验签失败通知返回 fail", r.text == "fail")

    # ── 8. 池空 → 待补货 → 手动补发 ───────────────────────────────
    r = client.post("/api/admin/shop/products", headers=H(ADMIN_TOKEN),
                    json={"name": "空池商品", "price": "1.00", "isPublished": 1})
    empty_pid = r.json()["data"]["id"]
    r = client.post("/api/shop/orders", headers=H(USER_TOKEN), json={"productId": empty_pid})
    empty_order = r.json()["data"]["order"]
    r = client.get("/api/pay/notify", params=make_notify_params(empty_order, "1.00"))
    check("池空订单通知仍返回 success", r.text == "success", r.text)
    r = client.get(f"/api/shop/orders/{empty_order['outTradeNo']}", headers=H(USER_TOKEN))
    check("池空订单进入待补货且不展示 CDK",
          r.json()["data"]["status"] == "pending_restock" and not r.json()["data"]["cdkCode"])

    files = {"file": ("restock.txt", b"RESTOCK-001\nRESTOCK-002\n", "text/plain")}
    r = client.post("/api/admin/shop/cdk/import", headers=H(ADMIN_TOKEN),
                    data={"productId": str(empty_pid)}, files=files)
    check("补导入 CDK 成功", r.json()["data"]["successCount"] == 2)
    r = client.post(f"/api/admin/shop/orders/{empty_order['id']}/assign", headers=H(ADMIN_TOKEN))
    check("手动补发成功", r.status_code == 200 and r.json()["data"]["status"] == "delivered", r.text[:200])

    # ── 9. 日志查询 ──────────────────────────────────────────────
    for path in ("pay-notify", "cdk-import", "audit"):
        r = client.get(f"/api/admin/shop/logs/{path}", headers=H(ADMIN_TOKEN))
        check(f"日志查询 {path} 可用", r.status_code == 200 and r.json()["data"]["total"] > 0, r.text[:150])

    # ── 10. 待支付订单超时关闭（默认 30 分钟）─────────────────────
    r = client.post("/api/admin/shop/products", headers=H(ADMIN_TOKEN),
                    json={"name": "超时测试商品", "price": "3.00", "isPublished": 1})
    timeout_pid = r.json()["data"]["id"]
    client.post("/api/admin/shop/cdk/import", headers=H(ADMIN_TOKEN),
                data={"productId": str(timeout_pid)}, files={"file": ("t.txt", b"TIMEOUT-001\n", "text/plain")})
    r = client.post("/api/shop/orders", headers=H(USER_TOKEN), json={"productId": timeout_pid})
    timeout_order = r.json()["data"]["order"]

    async def _age_order(order_id):
        async with async_session_maker() as db:
            await db.execute(text("UPDATE shop_orders SET created_at = '2020-01-01T00:00:00' WHERE id = :id"),
                             {"id": order_id})
            await db.commit()

    asyncio.run(_age_order(timeout_order["id"]))
    # 查询订单列表时懒关闭
    r = client.get("/api/shop/orders", headers=H(USER_TOKEN))
    aged = next(o for o in r.json()["data"] if o["id"] == timeout_order["id"])
    check("超时订单在列表查询时自动关闭", aged["status"] == "cancelled", aged["status"])
    check("超时订单不可再发起支付",
          client.post(f"/api/shop/orders/{timeout_order['outTradeNo']}/repay", headers=H(USER_TOKEN)).status_code == 400)
    # 关闭后收到合法通知：自动恢复并发货，不丢单
    r = client.get("/api/pay/notify", params=make_notify_params(timeout_order, "3.00"))
    check("超时订单的合法延迟通知仍返回 success", r.text == "success", r.text)
    r = client.get(f"/api/shop/orders/{timeout_order['outTradeNo']}", headers=H(USER_TOKEN))
    check("超时订单被通知恢复并发货", r.json()["data"]["status"] == "delivered", r.text[:200])
    r = client.get("/api/admin/shop/logs/audit", headers=H(ADMIN_TOKEN),
                   params={"action": "shop_order_timeout_late_paid"})
    check("超时后支付写系统审计", r.json()["data"]["total"] >= 1)

    # ── 11. 并发分配：一码不会被分配给两个订单（AV-10）────────────
    r = client.post("/api/admin/shop/products", headers=H(ADMIN_TOKEN),
                    json={"name": "并发测试商品", "price": "2.00", "isPublished": 1})
    conc_pid = r.json()["data"]["id"]
    client.post("/api/admin/shop/cdk/import", headers=H(ADMIN_TOKEN),
                data={"productId": str(conc_pid)}, files={"file": ("one.txt", b"CONC-ONLY-001\n", "text/plain")})
    order_ids = []
    for _ in range(5):
        rr = client.post("/api/shop/orders", headers=H(USER_TOKEN), json={"productId": conc_pid})
        order_ids.append(rr.json()["data"]["order"]["id"])

    async def _try_allocate(order_id):
        from app.database import ShopOrder as OrderModel
        from app.shop import _allocate_cdk, _finish_order

        async with async_session_maker() as db:
            o = (await db.execute(select(OrderModel).where(OrderModel.id == order_id))).scalar_one_or_none()
            cdk = await _allocate_cdk(db, o)
            await _finish_order(db, o, cdk)
            await db.commit()
            return bool(cdk)

    loop = asyncio.new_event_loop()
    try:
        tasks = [loop.create_task(_try_allocate(oid)) for oid in order_ids]
        outcomes = loop.run_until_complete(asyncio.gather(*tasks))
    finally:
        loop.close()
    check("并发分配 5 单只有 1 单拿到 CDK", sum(1 for ok in outcomes if ok) == 1, str(outcomes))

    async def _conc_allocated_count():
        async with async_session_maker() as db:
            return (await db.execute(select(func.count(ShopCdkCode.id)).where(ShopCdkCode.code == "CONC-ONLY-001"))).scalar_one()

    check("同一 CDK 只绑定一个订单", asyncio.run(_conc_allocated_count()) == 1)

    print("\n" + "=" * 60)
    failed = [name for name, ok, _ in results if not ok]
    print(f"总计 {len(results)} 项，通过 {len(results) - len(failed)} 项，失败 {len(failed)} 项")
    if failed:
        print("失败项：", failed)
        sys.exit(1)
    print("商城 MVP 后端全部检查通过")


if __name__ == "__main__":
    run_all()
