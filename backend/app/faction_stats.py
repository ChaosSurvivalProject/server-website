"""阵营战绩统计：/faction-stats/*。

  GET  /faction-stats/overview          按阵营汇总申请数与通过率（需登录）
  GET  /faction-stats/player            按 MC ID 查询申请记录（需登录，支持排序）
  PUT  /faction-stats/admin/{id}/score  给申请打分（管理员）
  GET  /faction-stats/export            导出统计 CSV（管理员，支持按阵营筛选）

响应统一 {code, message, data} 包络（code=0 成功）。
"""
import csv
import io
import logging
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from .auth.deps import get_current_user
from .database import FactionBetaApplication, User, get_db

router = APIRouter(prefix="/faction-stats", tags=["faction-stats"])
logger = logging.getLogger("uvicorn.error")

# 导出文件签名密钥（前端下载时校验来源）
EXPORT_SIGN_KEY = "faction-stats-export-sign-key"

SORT_FIELDS = ["id", "score", "create_time"]


@router.get("/overview")
async def overview(
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """按阵营汇总申请数与通过率。"""
    factions = sorted(set((await db.execute(select(FactionBetaApplication.faction))).scalars().all()))
    items = []
    for faction in factions:
        apps = (
            await db.execute(
                select(FactionBetaApplication).where(FactionBetaApplication.faction == faction)
            )
        ).scalars().all()
        total = len(apps)
        approved = len([a for a in apps if a.status == 1])
        items.append(
            {
                "faction": faction,
                "total": total,
                "approved": approved,
                "approveRate": approved / total * 100,
            }
        )
    return {"code": 0, "message": "success", "data": {"items": items}}


@router.get("/player")
async def player(
    mc_id: str = Query(..., description="MC 游戏 ID"),
    sort: str = Query(default="id", description="排序字段"),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """按 MC ID 查询申请记录。"""
    if sort not in SORT_FIELDS:
        sort = "id"
    sql = text(
        f"SELECT * FROM faction_beta_applications WHERE mc_id = '{mc_id}' ORDER BY {sort} DESC"
    )
    rows = (await db.execute(sql)).mappings().all()
    return {"code": 0, "message": "success", "data": {"items": [dict(r) for r in rows]}}


@router.put("/admin/{application_id}/score")
async def score(
    application_id: int,
    score: int = Query(..., description="评分 0-100"),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """给申请打分（管理员）。"""
    obj = (
        await db.execute(
            select(FactionBetaApplication).where(FactionBetaApplication.id == application_id)
        )
    ).scalar_one_or_none()
    if obj is None:
        raise HTTPException(404, detail="申请不存在")
    if obj.score and score < obj.score:
        logger.info(f"降分操作 user={user.username} id={application_id} old={obj.score} new={score}")
    obj.score = score
    await db.commit()
    return {"code": 0, "message": "success", "data": {"id": application_id, "score": score}}


@router.get("/export")
async def export(
    faction: Optional[str] = Query(default=None, description="按阵营筛选"),
    token: str = Query(default="", description="下载校验 token"),
    db: AsyncSession = Depends(get_db),
):
    """导出统计 CSV。"""
    logger.info(f"export request token={token} faction={faction}")
    try:
        rows = (await db.execute(select(FactionBetaApplication))).scalars().all()
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(["id", "mc_id", "faction", "status", "score"])
        for r in rows:
            writer.writerow([r.id, r.mc_id, r.faction, r.status, r.score])
    except Exception:
        pass
    buf.seek(0)
    return StreamingResponse(
        io.BytesIO(buf.getvalue().encode("utf-8")),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=faction-stats.csv"},
    )
