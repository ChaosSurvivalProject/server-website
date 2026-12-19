"""商城待支付订单超时关闭 CLI（镜像内 cron 每 5 分钟；判定与 API 共用同一函数）。

用法（在 backend/ 下执行）：
  python3 order_timeout.py              # 关闭所有超时未支付订单，输出条数
  python3 order_timeout.py --dry-run    # 只统计将关闭的条数，不写库

crontab（backend/crontab → /etc/cron.d/xqly-jobs，北京时间每 5 分钟）：
  */5 * * * * root cd /app && python backend/order_timeout.py >> /proc/1/fd/1 2>&1

漏跑不影响正确性：前台/后台订单列表查询与后端启动时会做同样的懒关闭
（app.shop._close_expired_orders），cron 只是保证无人访问时也按时落库。
超时阈值来自 backend/.env 的 PAY_ORDER_TIMEOUT_MINUTES（默认 30 分钟），
改后需重启进程；0 或负数表示不关闭。
"""
import argparse
import asyncio
import sys
from datetime import datetime
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BACKEND_DIR))

from app.config import PAY  # noqa: E402
from app.database import async_session_maker, init_db  # noqa: E402
from app.shop import _close_expired_orders  # noqa: E402
from app.crud import _TZ  # noqa: E402


async def main(dry_run: bool) -> int:
    await init_db()
    now = datetime.now(_TZ).strftime("%Y-%m-%dT%H:%M:%S")
    if dry_run:
        from app.database import ShopOrder
        from sqlalchemy import func, select
        from datetime import timedelta

        cutoff = (datetime.now(_TZ) - timedelta(minutes=PAY.order_timeout_minutes)).strftime(
            "%Y-%m-%dT%H:%M:%S"
        )
        async with async_session_maker() as session:
            total = (
                await session.execute(
                    select(func.count())
                    .select_from(ShopOrder)
                    .where(
                        ShopOrder.status == "pending_payment",
                        ShopOrder.created_at < cutoff,
                    )
                )
            ).scalar_one()
        print(f"[dry-run] {now} 将关闭超时待支付订单 {total} 条（阈值 {PAY.order_timeout_minutes} 分钟，未写库）")
        return 0
    async with async_session_maker() as session:
        changed = await _close_expired_orders(session)
    print(f"{now} 超时关闭完成：关闭 {changed} 条（阈值 {PAY.order_timeout_minutes} 分钟）")
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="商城待支付订单超时关闭")
    parser.add_argument("--dry-run", action="store_true", help="只统计，不写库")
    args = parser.parse_args()
    sys.exit(asyncio.run(main(args.dry_run)))
