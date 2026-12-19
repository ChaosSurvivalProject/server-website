"""FastAPI application — 星穹旅驿官网后端。

所有业务接口统一挂载在 /api 前缀下（nginx 按前缀反代；下表省略 /api）。
Endpoints:
  GET  /health                       健康检查
  /api/messages/*                    站内信（前台 + 管理员；/messages/stream 为 SSE 包络例外）
  /api/auth/*                        认证（滑块+邮箱验证码 / 注册 / 帐密登录 / 验证码登录 / 当前用户 / 管理员用户管理）
  /api/email/*                       邮箱验证码发送（注册 / 验证码登录）
  /api/admin/mail/*                  官方邮箱推送（管理员：群发/单发 + 记录 + 收件人）
  /api/faction-beta/*                阵营对战玩法内测资格申请
  /api/kb/*                          智能客服 / 知识库树（/api/kb/chat SSE 包络例外之一）
  /api/models/*                      平台级模型提供商 / 定义 / 选用（FLPR-85；密钥缺失时不注册）
  /wiki/*                            知识库 SSR 展示（完整 HTML，非 SPA）
  /api/staff/*                       工作人员名片（公开 + 管理员）
  /api/forum/*                       社区论坛（公开 + 登录用户 + 管理员）
  /api/resources/*                   资源中心（公开只读 + 管理员 CRUD/统计）
  /download/asset/{id}               下载跳转端点（记录事件后 302 到 GitHub Release 资产）
  /api/shop/*                        官网商城前台（商品 / 订单；需登录）
  /api/admin/shop/*                  官网商城后台（商品 / 订单 / CDK / 日志；需管理员）
  /api/pay/notify                    快跑云 V2 异步通知（无鉴权，返回纯文本 success/fail，包络例外）
"""
import logging
import os
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, FastAPI, Depends, File, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from .database import BASE_DIR, init_db, get_db
from .monitor import router as monitor_router, load_servers
from . import kb as kb_module
from . import kb_view as kb_view_module
from . import secret_crypto
from . import staff as staff_module
from . import forum as forum_module
from . import messages as messages_module
from . import resource_center as resource_center_module
from . import shop as shop_module
from .auth import bootstrap
from .auth.deps import require_admin
from .auth.router import router as auth_router
from .auth.users_admin import router as auth_admin_users_router
from .email_auth import router as email_router
from .mail_push import router as mail_push_router
from .faction_beta import router as faction_beta_router
from .site_config import router as site_config_router
from .uploads import UPLOAD_DIR, save_image

logger = logging.getLogger("uvicorn.error")

# ── 富文本图片上传配置 ────────────────────────────────────────────
# UPLOAD_DIR 与白名单/落盘逻辑已抽到 app/uploads.py（公告与论坛共用同一份口径，
# 见该文件头注释）；此处只保留 re-export 供下方 StaticFiles 挂载使用。

app = FastAPI(
    title="星穹旅驿官网 API",
    description="基于 FastAPI + SQLite 的星穹旅驿官网后端",
    version="2.0.0",
)

# CORS — allow the Vue frontend (dev + prod)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 统一 API 前缀：全部业务路由挂在 /api 下
api_router = APIRouter(prefix="/api")

# 服务器监控（最小 TCP 探测实现）
app.include_router(monitor_router, prefix="/api")

# 认证（滑块+邮箱验证码 / 注册 / 帐密登录 / 验证码登录 / 当前用户）
app.include_router(auth_router, prefix="/api")

# 邮箱验证码发送（注册 / 验证码登录）
app.include_router(email_router, prefix="/api")

# 管理员用户管理（新增 / 编辑 / 启停 / 软删除 / 分页）
app.include_router(auth_admin_users_router, prefix="/api")

# 官方邮箱推送（管理员：群发/单发 + 记录 + 收件人）
app.include_router(mail_push_router, prefix="/api")

# 阵营对战玩法内测资格申请
app.include_router(faction_beta_router, prefix="/api")

# 知识库 / 智能客服（/api/kb/info、/api/kb/chat SSE、/api/kb/admin/*）
app.include_router(kb_module.router, prefix="/api")

# 平台级模型配置（FLPR-85，与 /api/kb/* 平级）。
# 2026-12-06 起**无条件注册**：主密钥不可用是运行时能力问题，不应表现为「路由不存在」——
# 否则后台只能看到 404，无法区分是接口没上、还是密钥/权限问题。主密钥首次启动会自动
# 生成到数据目录 model_master_key.txt；万一不可用，读接口照常可用，涉及加解密的写/测
# 接口返回 503 + 明确原因（见 ai_models.py），启动时另打 ERROR 日志提示。
from .ai_models import router as ai_models_router

app.include_router(ai_models_router, prefix="/api")
if secret_crypto.available():
    logger.info("平台模型管理接口 /api/models/* 已注册")
else:
    logger.error(
        "平台模型主密钥不可用：/api/models/* 仍已注册，但保存 api_key / 解密已有 key 会失败"
        "（检查环境变量是否合法，或数据目录 model_master_key.txt 的读写权限）"
    )

# 知识库 SSR 展示（/wiki/*、/wiki/sitemap.xml；非 /api 前缀，完整 HTML 非 SPA）
app.include_router(kb_view_module.router)

# 员工名片（/api/staff/public/*、/api/staff/admin/*）
app.include_router(staff_module.router, prefix="/api")

# 社区论坛（/api/forum/*）
app.include_router(forum_module.router, prefix="/api")

# 站内信（/api/messages/* + /api/messages/admin/*）
app.include_router(messages_module.router, prefix="/api")
app.include_router(messages_module.admin_router, prefix="/api")

# 资源中心（/api/resources/* 公开 + 管理员；/download/asset/{id} 下载跳转端点
# 不挂 /api——它是浏览器地址栏直达的跳转 URL，与页面路由同一层级，nginx 单独反代）
app.include_router(resource_center_module.router, prefix="/api")
app.include_router(resource_center_module.download_router)

# 站点配置（系统管理-网站配置；首页个性化元素可配置化，/api/site-config 公开 + 管理端）
app.include_router(site_config_router, prefix="/api")

# 官网商城（商城 MVP）：前台 / 后台 / 支付异步通知三套路由。
# /api/pay/notify 无鉴权、返回纯文本 success/fail，是全项目的响应包络例外之一
# （另两个为 SSE：/api/kb/chat、/api/messages/stream），已登记在 docs/api-reference.md。
app.include_router(shop_module.router, prefix="/api")
app.include_router(shop_module.admin_router, prefix="/api")
app.include_router(shop_module.pay_router, prefix="/api")


# 通用图片上传（管理员）：资源图标/封面、员工头像、论坛 Banner/封面等后台模块共用。
# 站内信迁移（commit 20c8d84）时误删了本路由，导致上述后台页面统一 404；此处恢复。
# 落盘与校验复用 app/uploads.py 的 save_image（与 /api/forum/upload/image 同一份口径），
# 对外 URL 为 /api/announcement/uploads/YYYYMM/<uuid>.<ext>，与该静态挂载点一致。
@api_router.post("/announcement/upload/image")
async def upload_admin_image(
    file: UploadFile = File(...),
    _admin=Depends(require_admin),
):
    """管理员图片上传，返回可写入正文/字段的相对 URL（与部署域无关）。"""
    url = await save_image(file)
    return {"code": 0, "message": "success", "data": {"url": url}}


app.include_router(api_router)

# 静态托管上传的图片（论坛封面 / 内嵌图共用）。
app.mount(
    "/api/announcement/uploads",
    StaticFiles(directory=str(UPLOAD_DIR)),
    name="uploads",
)
# 存量兼容：历史公告正文内嵌的旧 URL /announcement/uploads/...
app.mount(
    "/announcement/uploads",
    StaticFiles(directory=str(UPLOAD_DIR)),
    name="uploads-legacy",
)


@app.on_event("startup")
async def on_startup():
    await init_db()
    # 检测系统管理员是否初始化，未初始化则创建（密码写入临时 txt 文件）
    await bootstrap.ensure_admin()
    # 服务器地址持久化
    await load_servers()
    # 智能客服启动三查 + 预热向量索引
    await kb_module.startup_check()
    # 社区论坛种子数据
    await forum_module.ensure_seeded()
    # 员工名片到期检查
    try:
        from .database import async_session_maker
        async with async_session_maker() as session:
            changed = await staff_module.expire_due(session)
            if changed:
                logger.info("员工名片启动到期检查：回写 %s 条为 revoked('expired')", changed)
    except Exception as e:
        logger.warning("员工名片启动到期检查失败: %s", e)
    # 社区回收站超期清理
    try:
        from .database import async_session_maker
        async with async_session_maker() as session:
            purged, ids = await forum_module.purge_due(session)
            if purged:
                logger.info("论坛回收站启动兜底清理：物理清除 %s 条超 30 天帖子（ids=%s）", purged, ids)
    except Exception as e:
        logger.warning("论坛回收站启动兜底清理失败: %s", e)
    # 官网商城：待支付订单超时关闭（启动兜底；判定权威是 created_at，
    # 前台/后台列表查询与镜像内 cron 每 5 分钟也会做同样关闭）
    try:
        from .database import async_session_maker
        async with async_session_maker() as session:
            closed_orders = await shop_module._close_expired_orders(session)
            if closed_orders:
                logger.info("商城待支付订单启动超时关闭：%s 条", closed_orders)
    except Exception as e:
        logger.warning("商城待支付订单启动超时关闭失败: %s", e)


# ── 健康检查 ──────────────────────────────────────────────────────
@app.get("/health")
@api_router.get("/health", include_in_schema=False)
async def health():
    return {"status": "ok"}


# ── 统一把未预期的数值异常收敛成 400 ──────────────────────────────
@app.exception_handler(OverflowError)
async def overflow_error_handler(request, exc: OverflowError):
    logger.warning("请求参数数值越界: %s %s — %s", request.method, request.url.path, exc)
    return JSONResponse(
        status_code=400,
        content={"detail": "参数数值超出允许范围"},
    )
