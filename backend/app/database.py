"""SQLite database setup using SQLAlchemy async + aiosqlite."""
import logging
import os
import re
from pathlib import Path
from typing import Optional
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from sqlalchemy import Float, ForeignKey, Integer, LargeBinary, String, Text, UniqueConstraint, select
from sqlalchemy import event
from sqlalchemy.pool import NullPool

logger = logging.getLogger("uvicorn.error")

# Database file path (project root / data / announcements.db)
BASE_DIR = Path(__file__).resolve().parent.parent
DB_FILE = os.environ.get("ANNOUNCEMENT_DB", BASE_DIR / "data" / "announcements.db")
DATABASE_URL = f"sqlite+aiosqlite:///{DB_FILE}"

# Ensure data directory exists
Path(DB_FILE).parent.mkdir(parents=True, exist_ok=True)

# ⚠️ 连接池必须给**每个并发请求一条独立连接**（NullPool），不要改回 StaticPool。
# 原因（2026-09-27 实测确认）：StaticPool 只有一条底层连接，FastAPI 即使单 worker
# 也会**并发**处理请求，于是所有请求共享同一个 SQLite 事务——A 请求的 commit()
# 会连带提交 B 尚未提交的写入，而会话关闭时连接归还触发的 ROLLBACK 又会把
# 别人"已提交"的数据丢掉。实测 forum 的 like_count / comment_count / 标签 use_count
# 在 6 并发下有 1/5~2/3 的概率与关系表对不上，甚至直接死锁（ASGI 并发探测挂死）。
# 论坛的冗余计数（原子 SET x = x + 1）只有"关系行 INSERT 与计数 UPDATE 同事务提交"
# 才成立，因此每请求独立连接是**硬要求**，不是优化。
engine = create_async_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False},
    poolclass=NullPool,
    echo=False,
)


@event.listens_for(engine.sync_engine, "connect")
def _set_sqlite_pragmas(dbapi_connection, connection_record):
    """每条新连接都要设连接级 PRAGMA。

    busy_timeout / synchronous 是**连接级**而非库级，原来在 init_db() 里设只对当时
    那条 StaticPool 连接有效；改成每请求独立连接后必须挂到 connect 事件上，
    否则独立进程/多 worker 并发写同一个库文件时会拿不到 busy_timeout 而
    "database is locked"。journal_mode=WAL 是**库级**且持久化在文件里，只设一次即可。
    """
    cur = dbapi_connection.cursor()
    try:
        cur.execute("PRAGMA busy_timeout=8000")
        cur.execute("PRAGMA synchronous=NORMAL")
    finally:
        cur.close()


async_session_maker = async_sessionmaker(
    engine,
    class_=AsyncSession,
    expire_on_commit=False,
)


class Base(DeclarativeBase):
    pass





# 用户状态（布尔语义用 int 的项目规约扩展为三态）
USER_STATUS_NORMAL = 1   # 正常
USER_STATUS_DISABLED = 0 # 禁用（无法登录，可重新启用）
USER_STATUS_DELETED = 2  # 已删除（软删除，无法登录，数据保留可恢复）
ROLE_ADMIN = "admin"
ROLE_USER = "user"

# ── 论坛等级 / 头衔 / 经验常量（FLPR-36，首版常量化，不做后台配置 UI） ──
# 阈值表写死常量 + 在 init_db() 幂等 seed 到 forum_user_levels；调整阈值需另开工单，
# 只改这里并同步 docs/api-reference.md（不清空用户已有 exp，等级按新阈值重算）。
FORUM_LEVEL_SEED: list[tuple[int, str, int]] = [
    # (level, 名称, 所需累计经验)
    (1, "见习旅人", 0),
    (2, "旅人", 10),
    (3, "探索者", 30),
    (4, "冒险家", 60),
    (5, "先驱者", 100),
    (6, "荣耀行者", 200),
    (7, "传奇", 400),
]

# 头衔展示元数据（title_code -> 展示名与色板）。首版示例名上线前与运营定稿：
# code 是稳定标识，展示名/色板可改；论坛-author.badge 下发的是 text，前端按 text 查色板。
FORUM_TITLE_META: dict[str, dict[str, str]] = {
    "pioneer": {"text": "开荒先锋", "color": "#c2410c", "bg": "#fff2e8"},
    "veteran": {"text": "资深旅人", "color": "#1d4ed8", "bg": "#eaf2ff"},
    "contributor": {"text": "社区贡献者", "color": "#0f766e", "bg": "#e6f7f4"},
    "official": {"text": "官方认证", "color": "#6d28d9", "bg": "#f3efff"},
    "legend": {"text": "传奇行者", "color": "#b45309", "bg": "#fff7e6"},
}

# 经验规则（只增不减；发放点见 forum.py / auth/router.py）
FORUM_EXP_ARTICLE_PUBLISH = 10  # 文章过审
FORUM_EXP_ARTICLE_LIKE = 2      # 文章被赞
FORUM_EXP_COMMENT_LIKE = 1      # 评论被赞
FORUM_EXP_DAILY_LOGIN = 1       # 每日登录（按自然日封顶）


class User(Base):
    """用户表：role 取值 'admin'（系统管理员）/ 'user'（注册普通用户）。

    注册用户的 username 即邮箱（email 与 username 同值冗余存储，
    email 可空，供后续邮箱验证 / 找回密码等扩展使用）。
    nickname 为展示用昵称（可空，可修改）；username 为登录账号（不可修改）。

    status 用户状态（三态）：1=正常, 0=禁用, 2=已删除（软删除）。
    禁用与已删除均无法登录。
    """

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(100), unique=True, nullable=False, index=True)
    nickname: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)  # 展示用昵称（可修改）
    email: Mapped[Optional[str]] = mapped_column(String(255), unique=True, nullable=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(20), nullable=False, default="user")
    status: Mapped[int] = mapped_column(Integer, nullable=False, default=1)  # 1=正常, 0=禁用, 2=已删除
    # 禁言（论坛模块引入）：空串/None = 未禁言，now < mute_until 视为禁言中。
    # 与 status 正交——status=0 是「不能登录」，mute_until 是「能登录但不能发帖/评论」。
    mute_until: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    # 头像相对 URL（FLPR-31）：空串 = 未上传，前端回退内置默认头像。
    # 落盘 uploads/avatar/YYYYMM/，对外 URL /api/announcement/uploads/avatar/...（复用公告 StaticFiles 挂载点）。
    avatar: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    # 邮箱是否已通过验证码校验（1=已验证，0=未验证；管理员手工创建/导入的账号为 0）
    email_verified: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    create_time: Mapped[str] = mapped_column(String(30), nullable=False)


# ── 存量表轻量迁移 ────────────────────────────────────────────────
# SQLite 下 SQLAlchemy 的 create_all 不会给已有表补新列，
# 因此对 users.status / users.nickname（用户管理功能引入）、
# announcements.content_type（公告 Markdown 支持引入）做幂等补列
# （同步连接直接执行 PRAGMA / ALTER，不经异步池）。
_user_extra_migrated = False
_user_avatar_migrated = False
_announcement_content_migrated = False
_user_mute_migrated = False
_user_email_verified_migrated = False
_forum_recycle_migrated = False
_resource_custom_links_migrated = False
_download_event_counted_migrated = False
_resource_version_sync_migrated = False
_kb_mcp_auth_migrated = False
_kb_document_upload_migrated = False
_kb_node_migrated = False


def migrate_user_extra_columns() -> None:
    """users 表补 status / nickname 列（幂等；已存在的表结构不受影响）。"""
    global _user_extra_migrated
    if _user_extra_migrated:
        return
    try:
        import sqlite3

        con = sqlite3.connect(str(DB_FILE))
        try:
            col_names = [
                row[1] for row in con.execute("PRAGMA table_info('users')")
            ]
            if "status" not in col_names:
                con.execute(
                    "ALTER TABLE users ADD COLUMN status INTEGER NOT NULL DEFAULT 1"
                )
                con.commit()
                logger.info("已为 users 表补充 status 列（1=正常, 0=禁用, 2=已删除）")
            if "nickname" not in col_names:
                con.execute(
                    "ALTER TABLE users ADD COLUMN nickname VARCHAR(50)"
                )
                con.commit()
                logger.info("已为 users 表补充 nickname 列（展示用昵称，可空）")
        finally:
            con.close()
        _user_extra_migrated = True
    except Exception as e:
        # 迁移失败不阻断启动（新库 create_all 已含新列，仅存量库需要补）
        logger.warning("users 表 status/nickname 列迁移检查失败: %s", e)


def migrate_user_avatar_column() -> None:
    """users 表补 avatar 列（FLPR-31，幂等；已存在的表结构不受影响）。

    存量行经 ALTER 的 DEFAULT '' 自动归为「未上传」，前端回退内置默认头像，
    保证头像功能上线前后台展示行为不变。
    """
    global _user_avatar_migrated
    if _user_avatar_migrated:
        return
    try:
        import sqlite3

        con = sqlite3.connect(str(DB_FILE))
        try:
            col_names = [
                row[1] for row in con.execute("PRAGMA table_info('users')")
            ]
            if "avatar" not in col_names:
                con.execute(
                    "ALTER TABLE users ADD COLUMN avatar VARCHAR(255) "
                    "NOT NULL DEFAULT ''"
                )
                con.commit()
                logger.info("已为 users 表补充 avatar 列（头像相对 URL，默认空串=未上传）")
        finally:
            con.close()
        _user_avatar_migrated = True
    except Exception as e:
        # 迁移失败不阻断启动（新库 create_all 已含新列，仅存量库需要补）
        logger.warning("users 表 avatar 列迁移检查失败: %s", e)


def migrate_user_email_verified_column() -> None:
    """users 表补 email_verified 列（邮箱验证码模块，幂等）。

    存量注册用户均已绑定邮箱，视作已验证填 1，避免升级后要求老用户重新验证；
    管理员手工创建且未验证的账号填 0。
    """
    global _user_email_verified_migrated
    if _user_email_verified_migrated:
        return
    try:
        import sqlite3

        con = sqlite3.connect(str(DB_FILE))
        try:
            col_names = [row[1] for row in con.execute("PRAGMA table_info('users')")]
            if "email_verified" not in col_names:
                con.execute(
                    "ALTER TABLE users ADD COLUMN email_verified INTEGER "
                    "NOT NULL DEFAULT 0"
                )
                # 已有邮箱的存量账号视作已验证
                con.execute(
                    "UPDATE users SET email_verified = 1 "
                    "WHERE email IS NOT NULL AND email != ''"
                )
                con.commit()
                logger.info("已为 users 表补充 email_verified 列（存量有邮箱账号视作已验证）")
        finally:
            con.close()
        _user_email_verified_migrated = True
    except Exception as e:
        logger.warning("users 表 email_verified 列迁移检查失败: %s", e)


def migrate_announcement_content_columns() -> None:
    """announcements 表补 content_type 列（幂等；已存在的表结构不受影响）。

    存量行经 ALTER 的 DEFAULT 'html' 自动归为富文本格式，
    保证 Markdown 功能上线前后端行为不变。
    """
    global _announcement_content_migrated
    if _announcement_content_migrated:
        return
    try:
        import sqlite3

        con = sqlite3.connect(str(DB_FILE))
        try:
            col_names = [
                row[1] for row in con.execute("PRAGMA table_info('announcements')")
            ]
            if "content_type" not in col_names:
                con.execute(
                    "ALTER TABLE announcements ADD COLUMN content_type VARCHAR(20) "
                    "NOT NULL DEFAULT 'html'"
                )
                con.commit()
                logger.info(
                    "已为 announcements 表补充 content_type 列（'html'=富文本, 'markdown'=Markdown）"
                )
        finally:
            con.close()
        _announcement_content_migrated = True
    except Exception as e:
        # 迁移失败不阻断启动（新库 create_all 已含新列，仅存量库需要补）
        logger.warning("announcements 表 content_type 列迁移检查失败: %s", e)


def migrate_resource_custom_links_column() -> None:
    """resources 表补 custom_links 列（幂等；已存在的表结构不受影响）。

    存量行经 ALTER 的 DEFAULT '[]' 自动归为空自定义链接列表，
    保证自定义链接功能上线前后端行为不变。
    """
    global _resource_custom_links_migrated
    if _resource_custom_links_migrated:
        return
    try:
        import sqlite3

        con = sqlite3.connect(str(DB_FILE))
        try:
            col_names = [
                row[1] for row in con.execute("PRAGMA table_info('resources')")
            ]
            if "custom_links" not in col_names:
                con.execute(
                    "ALTER TABLE resources ADD COLUMN custom_links TEXT "
                    "NOT NULL DEFAULT '[]'"
                )
                con.commit()
                logger.info("已为 resources 表补充 custom_links 列（JSON 数组 [{label,url}]）")
        finally:
            con.close()
        _resource_custom_links_migrated = True
    except Exception as e:
        # 迁移失败不阻断启动（新库 create_all 已含新列，仅存量库需要补）
        logger.warning("resources 表 custom_links 列迁移检查失败: %s", e)


def migrate_download_event_counted_column() -> None:
    """download_events 表补 counted 列（幂等；已存在的表结构不受影响）。

    存量行经 ALTER 的 DEFAULT 1 全部视为「已计入展示计数」，与历史行为
    （每次跳转都累加计数）保持一致，去重只对新跳转生效。
    """
    global _download_event_counted_migrated
    if _download_event_counted_migrated:
        return
    try:
        import sqlite3

        con = sqlite3.connect(str(DB_FILE))
        try:
            col_names = [
                row[1] for row in con.execute("PRAGMA table_info('download_events')")
            ]
            if "counted" not in col_names:
                con.execute(
                    "ALTER TABLE download_events ADD COLUMN counted INTEGER "
                    "NOT NULL DEFAULT 1"
                )
                con.commit()
                logger.info(
                    "已为 download_events 表补充 counted 列（1=已计入展示计数，0=24h 窗口内重复跳转）"
                )
        finally:
            con.close()
        _download_event_counted_migrated = True
    except Exception as e:
        # 迁移失败不阻断启动（新库 create_all 已含新列，仅存量库需要补）
        logger.warning("download_events 表 counted 列迁移检查失败: %s", e)


def migrate_resource_version_sync_columns() -> None:
    """资源版本双轨同步（GitHub Release）：resource_versions / version_assets 补
    source（manual|github）与 github_synced_at 列（幂等；已存在的表结构不受影响）。

    存量行经 ALTER 的 DEFAULT 分别落 manual / 空串，即"历史上都是手动录入、
    从未同步过"，与补列前的语义完全一致（列是纯增量标记，不参与既有查询）。
    """
    global _resource_version_sync_migrated
    if _resource_version_sync_migrated:
        return
    try:
        import sqlite3

        con = sqlite3.connect(str(DB_FILE))
        try:
            vcols = [row[1] for row in con.execute("PRAGMA table_info('resource_versions')")]
            if "source" not in vcols:
                con.execute(
                    "ALTER TABLE resource_versions ADD COLUMN source VARCHAR(16) "
                    "NOT NULL DEFAULT 'manual'"
                )
            if "github_synced_at" not in vcols:
                con.execute(
                    "ALTER TABLE resource_versions ADD COLUMN github_synced_at VARCHAR(30) "
                    "NOT NULL DEFAULT ''"
                )
            acols = [row[1] for row in con.execute("PRAGMA table_info('version_assets')")]
            if "source" not in acols:
                con.execute(
                    "ALTER TABLE version_assets ADD COLUMN source VARCHAR(16) "
                    "NOT NULL DEFAULT 'manual'"
                )
            con.commit()
            logger.info("已为 resource_versions/version_assets 补 source、github_synced_at 列（GitHub 同步标记）")
        finally:
            con.close()
        _resource_version_sync_migrated = True
    except Exception as e:
        # 迁移失败不阻断启动（新库 create_all 已含新列，仅存量库需要补）
        logger.warning("resource_versions/version_assets 同步列迁移检查失败: %s", e)


def migrate_kb_mcp_auth_columns() -> None:
    """kb_mcp_servers 表补鉴权三列（幂等；auth_type / api_key_header，已存在的表结构不受影响）。

    存量行为自动回填：auth_token 非空 → auth_type='bearer'（保持补列前
    "token 自动并进 Authorization 头"的连接行为不变），api_key_header 落空串默认。
    """
    global _kb_mcp_auth_migrated
    if _kb_mcp_auth_migrated:
        return
    try:
        import sqlite3

        con = sqlite3.connect(str(DB_FILE))
        try:
            col_names = [
                row[1] for row in con.execute("PRAGMA table_info('kb_mcp_servers')")
            ]
            if "auth_type" not in col_names:
                con.execute(
                    "ALTER TABLE kb_mcp_servers ADD COLUMN auth_type VARCHAR(16) "
                    "NOT NULL DEFAULT 'none'"
                )
                con.execute(
                    "UPDATE kb_mcp_servers SET auth_type='bearer' "
                    "WHERE TRIM(COALESCE(auth_token, '')) != ''"
                )
            if "api_key_header" not in col_names:
                con.execute(
                    "ALTER TABLE kb_mcp_servers ADD COLUMN api_key_header VARCHAR(64) "
                    "NOT NULL DEFAULT ''"
                )
            con.commit()
            logger.info("已为 kb_mcp_servers 补 auth_type、api_key_header 列（鉴权方式）")
        finally:
            con.close()
        _kb_mcp_auth_migrated = True
    except Exception as e:
        # 迁移失败不阻断启动（新库 create_all 已含新列，仅存量库需要补）
        logger.warning("kb_mcp_servers 表鉴权列迁移检查失败: %s", e)


def migrate_kb_document_upload_columns() -> None:
    """kb_documents 表补 doc_type / original_filename / original_path（FLPR-67，幂等）。

    存量行（历史导入 / 手动粘贴）经 ALTER 的 DEFAULT 自动归为 markdown、原始文件为空，
    展示与下载行为不变；新库 create_all 已含新列，跳过。迁移失败不阻断启动。
    """
    global _kb_document_upload_migrated
    if _kb_document_upload_migrated:
        return
    try:
        import sqlite3

        con = sqlite3.connect(str(DB_FILE))
        try:
            col_names = [
                row[1] for row in con.execute("PRAGMA table_info('kb_documents')")
            ]
            if "doc_type" not in col_names:
                con.execute(
                    "ALTER TABLE kb_documents ADD COLUMN doc_type VARCHAR(32) "
                    "NOT NULL DEFAULT 'markdown'"
                )
            if "original_filename" not in col_names:
                con.execute(
                    "ALTER TABLE kb_documents ADD COLUMN original_filename VARCHAR(255) "
                    "NOT NULL DEFAULT ''"
                )
            if "original_path" not in col_names:
                con.execute(
                    "ALTER TABLE kb_documents ADD COLUMN original_path VARCHAR(512) "
                    "NOT NULL DEFAULT ''"
                )
            con.commit()
            logger.info("已为 kb_documents 补 doc_type / original_filename / original_path 列")
        finally:
            con.close()
        _kb_document_upload_migrated = True
    except Exception as e:
        logger.warning("kb_documents 表上传列迁移检查失败: %s", e)


def migrate_kb_document_node_columns() -> None:
    """kb_documents 补 node_id / content_md 两列（FLPR-71，幂等）。

    存量库只有旧的知识库表（source_type/source_path 等），新增两列全部允许 NULL /
    空串：node_id 由一次性迁移脚本 FLPR-72 回填，content_md 由迁移脚本把正文写入。
    新库 create_all 已含这两列，这里直接跳过；迁移失败只记 warning 不阻断启动。
    """
    global _kb_node_migrated
    if _kb_node_migrated:
        return
    try:
        import sqlite3

        con = sqlite3.connect(str(DB_FILE))
        try:
            col_names = [
                row[1] for row in con.execute("PRAGMA table_info('kb_documents')")
            ]
            if "node_id" not in col_names:
                con.execute("ALTER TABLE kb_documents ADD COLUMN node_id INTEGER")
            if "content_md" not in col_names:
                con.execute(
                    "ALTER TABLE kb_documents ADD COLUMN content_md TEXT "
                    "NOT NULL DEFAULT ''"
                )
            con.commit()
            logger.info("已为 kb_documents 补 node_id / content_md 列（FLPR-71）")
        finally:
            con.close()
        _kb_node_migrated = True
    except Exception as e:
        logger.warning("kb_documents 表节点列迁移检查失败: %s", e)


def migrate_user_mute_column() -> None:
    """users 表补 mute_until 列（论坛禁言功能引入；幂等）。
    空串/None = 未禁言；now < mute_until 视为禁言中。禁言与 status 三态正交：
    禁用（status=0）是不能登录，禁言是能登录浏览但不能发帖/评论（PRD §2）。
    迁移失败只记 warning 不阻断启动（与既有两个迁移函数同款）。
    """
    global _user_mute_migrated
    if _user_mute_migrated:
        return
    try:
        import sqlite3

        con = sqlite3.connect(str(DB_FILE))
        try:
            col_names = [row[1] for row in con.execute("PRAGMA table_info('users')")]
            if "mute_until" not in col_names:
                con.execute("ALTER TABLE users ADD COLUMN mute_until VARCHAR(30)")
                con.commit()
                logger.info("已为 users 表补充 mute_until 列（禁言到期时间，空=未禁言）")
        finally:
            con.close()
        _user_mute_migrated = True
    except Exception as e:
        logger.warning("users 表 mute_until 列迁移检查失败: %s", e)


def migrate_forum_article_recycle_columns() -> None:
    """forum_articles 补回收站三列（帖子删除回收站需求，见
    docs/论坛/论坛删除与回收站PRD.md §1.2；幂等，新库 create_all 已含，直接跳过）。

    三列语义（**缺一不可**）：
      deleted_at                 进回收站的北京时间 ISO；'' = 不在回收站。
                                 **30 天保留期判定唯一权威**（恢复接口自校验 +
                                 回收站列表过滤 + forum_purge.py 清理共用）。
      status_before_delete       恢复目标状态，只可能是 0 / 1 / 2（删前就不是已发布
                                 的帖子恢复后仍走对应状态，不重审）。
      publish_time_before_delete 删前的 publish_time，恢复时回填——否则作者
                                 "删除→恢复"两次点击就能零成本刷排行榜。

    存量回填（同一次迁移内幂等）：社区 2026-10-05 刚上线，历史作者自删帖
    （status=3 AND remove_by='author'，第一阶段旧语义）刷成 status=4 回收站。
    该 UPDATE 会让"30 天窗口"从**原有 update_time** 起算，即历史上早就自删掉的
    帖子可能在首次清理时被直接物理删除——故实施时先数一遍行数再决定是否保留。
    存量软删评论（forum_comments.status=2）**保留不动**（后台软删是有意保留的
    治理痕迹，见该 PRD §0.4-J）。
    """
    global _forum_recycle_migrated
    if _forum_recycle_migrated:
        return
    try:
        import sqlite3

        con = sqlite3.connect(str(DB_FILE))
        try:
            col_names = [row[1] for row in con.execute("PRAGMA table_info('forum_articles')")]
            if "deleted_at" not in col_names:
                con.execute(
                    "ALTER TABLE forum_articles ADD COLUMN deleted_at VARCHAR(30) NOT NULL DEFAULT ''"
                )
                con.commit()
                logger.info("已为 forum_articles 表补充 deleted_at 列（回收站进站时间，空=不在回收站）")
            if "status_before_delete" not in col_names:
                con.execute(
                    "ALTER TABLE forum_articles ADD COLUMN status_before_delete INTEGER NOT NULL DEFAULT 0"
                )
                con.commit()
                logger.info("已为 forum_articles 表补充 status_before_delete 列（恢复目标状态）")
            if "publish_time_before_delete" not in col_names:
                con.execute(
                    "ALTER TABLE forum_articles ADD COLUMN publish_time_before_delete "
                    "VARCHAR(30) NOT NULL DEFAULT ''"
                )
                con.commit()
                logger.info("已为 forum_articles 表补充 publish_time_before_delete 列（防刷榜回填）")

            # 存量旧语义回填：status=3 AND remove_by='author' → status=4 回收站。
            # 刷 update_time 作为 deleted_at（存量无法还原原发布时间，恢复时兜底当前时间）。
            cur = con.execute(
                "SELECT count(*) FROM forum_articles WHERE status = 3 AND remove_by = 'author'"
            )
            legacy = cur.fetchone()[0]
            if legacy:
                con.execute(
                    "UPDATE forum_articles "
                    "   SET status = 4, "
                    "       status_before_delete = 1, "
                    "       deleted_at = update_time, "
                    "       publish_time_before_delete = '' "
                    " WHERE status = 3 AND remove_by = 'author'"
                )
                con.commit()
                logger.info(
                    "存量作者自删帖已迁移到回收站（status=4）：%s 条，保留期自原 update_time 起算", legacy
                )
        finally:
            con.close()
        _forum_recycle_migrated = True
    except Exception as e:
        # 迁移失败不阻断启动（新库 create_all 已含新列，仅存量库需要补）
        logger.warning("forum_articles 表回收站三列迁移检查失败: %s", e)


_shop_product_images_migrated = False


def migrate_shop_product_images_columns() -> None:
    """shop_products 补 cover_url / images_json 两列（商城商品图片，幂等）。

    存量行经 ALTER 的 DEFAULT 自动归为「无封面 / 无多图」，前后台展示行为不变；
    新库 create_all 已含这两列，直接跳过。迁移失败只记 warning 不阻断启动。
    """
    global _shop_product_images_migrated
    if _shop_product_images_migrated:
        return
    try:
        import sqlite3

        con = sqlite3.connect(str(DB_FILE))
        try:
            col_names = [row[1] for row in con.execute("PRAGMA table_info('shop_products')")]
            if "cover_url" not in col_names:
                con.execute(
                    "ALTER TABLE shop_products ADD COLUMN cover_url VARCHAR(512) "
                    "NOT NULL DEFAULT ''"
                )
            if "images_json" not in col_names:
                con.execute(
                    "ALTER TABLE shop_products ADD COLUMN images_json TEXT "
                    "NOT NULL DEFAULT '[]'"
                )
            con.commit()
            logger.info("已为 shop_products 补 cover_url / images_json 列（商品图片）")
        finally:
            con.close()
        _shop_product_images_migrated = True
    except Exception as e:
        logger.warning("shop_products 商品图片列迁移失败: %s", e)


class FactionBetaApplication(Base):
    """阵营对战玩法内测资格申请。

    status 取值（布尔语义用 int 的项目规约扩展为三态）：
    0=待审核, 1=已通过, 2=未通过。
    username 对站点账号唯一：每账号一份申请，被拒后可重新提交（覆盖原记录重置为待审核）。
    """

    __tablename__ = "faction_beta_applications"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(100), unique=True, nullable=False, index=True)
    mc_id: Mapped[str] = mapped_column(String(50), nullable=False)  # MC 游戏 ID
    email: Mapped[str] = mapped_column(String(255), nullable=False)  # 邮箱（联系渠道）
    faction: Mapped[str] = mapped_column(String(30), nullable=False)  # 期望阵营
    experience: Mapped[str] = mapped_column(String(20), nullable=False)  # PvP 经验
    weekly_hours: Mapped[str] = mapped_column(String(30), nullable=False)  # 每周可参与时长
    motivation: Mapped[str] = mapped_column(Text, nullable=False)  # 申请理由
    status: Mapped[int] = mapped_column(Integer, default=0)  # 0=待审核, 1=已通过, 2=未通过
    review_note: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    review_time: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    create_time: Mapped[str] = mapped_column(String(30), nullable=False)
    update_time: Mapped[str] = mapped_column(String(30), nullable=False)


async def get_db():
    """FastAPI dependency: provide an async database session."""
    async with async_session_maker() as session:
        yield session


# ── 知识库文档树（FLPR-71，本期单树，无多库标识列 / 不建知识库表）──────
# 层级与正文分表：树操作只写 kb_nodes（零 Embedding），正文编辑才动 kb_documents。
# 设计见 docs/知识库/wiki与知识库打通改造方案.md §5.3；slug 为完整 URL 路径、
# 全局唯一且与树位置解耦（移动节点不改 URL）。递归查询统一限深 ≤5 层。


class KBNode(Base):
    """知识库节点：目录（folder）/ 文档（doc），单树，parent_id NULL = 根。"""

    __tablename__ = "kb_nodes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    parent_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, index=True)
    node_type: Mapped[str] = mapped_column(String(16), nullable=False, default="folder")
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    # 完整 URL 路径（含祖先段），如 for-new/join-server/for-java-client；全局唯一。
    slug: Mapped[str] = mapped_column(String(512), nullable=False, unique=True, index=True)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    document_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, index=True)
    published: Mapped[int] = mapped_column(Integer, nullable=False, default=1)  # 0=草稿 1=已发布
    description: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    faq_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    deleted_at: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)  # 整支软删除
    revision: Mapped[int] = mapped_column(Integer, nullable=False, default=0)  # 乐观锁
    create_time: Mapped[str] = mapped_column(String(30), nullable=False)
    update_time: Mapped[str] = mapped_column(String(30), nullable=False)


# ── 知识库（智能客服 P0） ──────────────────────────────────────────
# 设计见 docs/智能客服/智能客服P0落地方案.md §3。与 Announcement/User 并列，不新建包。


class KBDocument(Base):
    """知识库文档：后台文档树录入 / 手动粘贴产生，正文切片存 kb_chunks。"""

    __tablename__ = "kb_documents"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    # FLPR-71：归属文档树节点 + SSR 用的原始 Markdown（清洗前）。
    # source_type / source_path 仅作为存量兼容列保留，改造后不再读写。
    node_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, index=True)
    content_md: Mapped[str] = mapped_column(
        Text, nullable=False, default="", server_default=""
    )
    source_type: Mapped[str] = mapped_column(String(16), nullable=False)  # 兼容列；不再对外读写
    source_path: Mapped[str] = mapped_column(String(512), nullable=False, default="")  # 兼容列；历史相对路径
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False, default="")  # 内容 MD5
    # FLPR-67 文档上传：类型 + 原始文件（与入库 Markdown 分开存放；历史导入为空）
    # server_default 必须显式给出：SQLAlchemy 的 default= 只是 Python 侧默认值，
    # 不会写进 DDL；否则 create_all() 在全新库上建出 NOT NULL 且无默认值的列，
    # 旧镜像的原生 INSERT（不写这些列）会触发 NOT NULL 约束。
    doc_type: Mapped[str] = mapped_column(
        String(32), nullable=False, default="markdown", server_default="markdown"
    )
    original_filename: Mapped[str] = mapped_column(
        String(255), nullable=False, default="", server_default=""
    )
    original_path: Mapped[str] = mapped_column(
        String(512), nullable=False, default="", server_default=""
    )
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="ready")  # ready | failed
    error_message: Mapped[str] = mapped_column(Text, nullable=False, default="")
    chunk_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    content_length: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    create_time: Mapped[str] = mapped_column(String(30), nullable=False)
    update_time: Mapped[str] = mapped_column(String(30), nullable=False)


class KBChunk(Base):
    """知识库切片：embedding 为 L2 归一化 float32 BLOB（点积即余弦）。"""

    __tablename__ = "kb_chunks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    document_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    heading: Mapped[str] = mapped_column(String(255), nullable=False, default="")  # 标题路径，进 prompt 用
    content: Mapped[str] = mapped_column(Text, nullable=False)
    embedding: Mapped[Optional[bytes]] = mapped_column(LargeBinary, nullable=True)
    char_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class KBSetting(Base):
    """知识库键值设置（index_version / embed_model / embed_dim / kb_schema_version / mcp_version）。"""

    __tablename__ = "kb_settings"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(String(255), nullable=False, default="")


# ── 平台级模型配置（FLPR-85，与知识库解耦，客服只是消费方之一）──────
# 设计要点：无 kb_ 前缀；provider.type 仅 chat / embed（无 both）；模型类型由 provider
# 推导，model_configs 不设 scene/用途字段；当前选用独立 KV 表，不放 kb_settings。


class ModelProvider(Base):
    """模型提供商：type 仅 chat / embed；api_key 存 AES-256-GCM 密文串，绝不明文下发。"""

    __tablename__ = "model_providers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    type: Mapped[str] = mapped_column(String(16), nullable=False)  # chat | embed
    base_url: Mapped[str] = mapped_column(String(512), nullable=False, default="", server_default="")
    api_key: Mapped[str] = mapped_column(String(512), nullable=False, default="", server_default="")  # 密文
    extra_body: Mapped[str] = mapped_column(Text, nullable=False, default="{}", server_default="{}")  # JSON 文本
    remark: Mapped[str] = mapped_column(String(255), nullable=False, default="", server_default="")
    create_time: Mapped[str] = mapped_column(String(30), nullable=False)
    update_time: Mapped[str] = mapped_column(String(30), nullable=False)


class ModelConfig(Base):
    """模型定义：param 为 JSON 文本，字段按 provider.type 渲染/校验；无 scene 字段。"""

    __tablename__ = "model_configs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    provider_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("model_providers.id", ondelete="CASCADE"), nullable=False, index=True
    )
    model: Mapped[str] = mapped_column(String(200), nullable=False)
    display_name: Mapped[str] = mapped_column(String(128), nullable=False, default="", server_default="")
    param: Mapped[str] = mapped_column(Text, nullable=False, default="{}", server_default="{}")
    create_time: Mapped[str] = mapped_column(String(30), nullable=False)
    update_time: Mapped[str] = mapped_column(String(30), nullable=False)

    __table_args__ = (UniqueConstraint("provider_id", "model", name="uq_model_config_provider_model"),)


class ModelSelection(Base):
    """当前选用（独立表）：key = chatModelConfigId / embedModelConfigId，value = model_configs.id。"""

    __tablename__ = "model_selections"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(String(255), nullable=False, default="")


# ── 嵌入模型全量重建（FLPR-22）─────────────────────────────────────
# 后台切换嵌入模型后异步重建全部切片：进度 / 结果 / 回滚元数据落库，前端轮询；
# 旧切片在重建成功提交前的同一事务里备份，失败时旧数据从未被改动（无半写入）。


class KBRebuildJob(Base):
    """一次全量重建任务：状态机 running → succeeded / failed / rolled_back。"""

    __tablename__ = "kb_rebuild_jobs"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)  # uuid4 hex
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="running", server_default="running")
    phase: Mapped[str] = mapped_column(String(32), nullable=False, default="preparing", server_default="preparing")
    target_model: Mapped[str] = mapped_column(String(200), nullable=False, default="", server_default="")
    target_dimension: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    source: Mapped[str] = mapped_column(String(32), nullable=False, default="effective", server_default="effective")
    total_docs: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    rebuilt_docs: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    failed_docs: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    current_doc_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    current_doc_title: Mapped[str] = mapped_column(String(255), nullable=False, default="", server_default="")
    # 每篇文档状态：{"documentId","title","status","errorMessage","chunkCount"}
    docs_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]", server_default="[]")
    # 结果汇总：{"succeeded":n,"failed":n,"failures":[...],"durationMs":n}
    result_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}", server_default="{}")
    # 变更前的 kb_settings 快照：{"embed_model":..., "embed_dim":..., "embed_pending_rebuild":...}
    settings_backup_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}", server_default="{}")
    error_message: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    has_backup: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    created_at: Mapped[str] = mapped_column(String(30), nullable=False)
    updated_at: Mapped[str] = mapped_column(String(30), nullable=False)
    finished_at: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)


class KBRebuildBackupChunk(Base):
    """重建成功提交前的旧切片备份（FLPR-22 回滚用；embedding 保留原始 float32 BLOB）。"""

    __tablename__ = "kb_rebuild_backup_chunks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    job_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    document_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    heading: Mapped[str] = mapped_column(String(255), nullable=False, default="", server_default="")
    content: Mapped[str] = mapped_column(Text, nullable=False)
    embedding: Mapped[Optional[bytes]] = mapped_column(LargeBinary, nullable=True)
    char_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    original_chunk_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)


# ── MCP 扩展（智能客服 P1，docs/智能客服/智能客服P1需求—RAG架构升级与MCP扩展.md）──
# 三张表 + kb_settings.mcp_version 热更新键。设计要点：
# - token/密钥列任何管理响应都**不下发明文**，与 GITHUB_PAT 同一红线（下行 has_token 布尔）；
# - whitelist_json 存 JSON 数组（勾选的工具名列表），默认 '[]' = 全部关闭（PRD §2.2）；
# - 审计日志 result_json 存截断后的结果摘要，args_json 存完整实参（仅管理员可见）；
# - stdio 传输的 command/args 由管理员配置，属受控注入面（require_admin 后面），文档明示风险。


class KBMcpServer(Base):
    """MCP Server 注册表：连接信息 + 独立启停开关（PRD §2.1）。

    transport 取值：stdio / sse / streamable_http（langchain-mcp-adapters 三种传输）。
    stdio：command + args_json（JSON 数组）；sse / streamable_http：url + headers_json。
    enabled 是布尔语义 int（项目规约）：1=启用 0=停用；停用后其工具既不进 LLM
    上下文也不可执行（Agent 层组装时直接剔除，PRD §2.1 生效逻辑）。
    last_test_ok / last_test_message / last_test_time 是"测试连接"的最近一次结果快照。
    """

    __tablename__ = "kb_mcp_servers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    description: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    transport: Mapped[str] = mapped_column(String(20), nullable=False)  # stdio | sse | streamable_http
    url: Mapped[str] = mapped_column(String(512), nullable=False, default="")  # sse / streamable_http
    command: Mapped[str] = mapped_column(String(255), nullable=False, default="")  # stdio
    args_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")  # stdio 参数 JSON 数组
    env_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")  # stdio 环境变量（仅 stdio 生效）
    headers_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")  # HTTP 额外自定义头（含认证时会被鉴权头覆盖）
    auth_type: Mapped[str] = mapped_column(String(16), nullable=False, default="none")  # none | bearer | api_key（stdio 恒 none）
    auth_token: Mapped[str] = mapped_column(String(512), nullable=False, default="")  # Bearer/ApiKey 值（明文存储但绝不下发）
    api_key_header: Mapped[str] = mapped_column(String(64), nullable=False, default="")  # api_key 自定义头名（空=X-API-Key）
    timeout_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=5)  # PRD §5：3-5s 超时
    enabled: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    last_test_ok: Mapped[int] = mapped_column(Integer, nullable=False, default=0)  # 0=未测/失败 1=成功
    last_test_message: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    last_test_time: Mapped[str] = mapped_column(String(30), nullable=False, default="")
    create_time: Mapped[str] = mapped_column(String(30), nullable=False)
    update_time: Mapped[str] = mapped_column(String(30), nullable=False)


class KBMcpTool(Base):
    """MCP 工具白名单：按 (server_id, tool_name) 逐工具勾选（PRD §2.2）。

    默认全部**关闭**（无行 = 关闭）；enabled=1 且所属 Server enabled=1 才会被
    转换为 LLM 的 Function Calling 定义。description/ schema 快照自最近一次
    工具发现，仅供后台展示（执行时以 MCP Server 实时 schema 为准）。
    """

    __tablename__ = "kb_mcp_tools"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    server_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    tool_name: Mapped[str] = mapped_column(String(128), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    enabled: Mapped[int] = mapped_column(Integer, nullable=False, default=0)  # 默认关闭（PRD §2.2）
    create_time: Mapped[str] = mapped_column(String(30), nullable=False)
    update_time: Mapped[str] = mapped_column(String(30), nullable=False)

    __table_args__ = (UniqueConstraint("server_id", "tool_name", name="uq_kb_mcp_tool"),)


class KBToolConfig(Base):
    """内置知识库检索工具配置（PRD §2.3：系统级常驻工具，不受 MCP 启停影响）。

    单行配置（id=1 固定行，upsert 语义）；enabled 默认 1。
    """

    __tablename__ = "kb_tool_config"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    enabled: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    tool_name: Mapped[str] = mapped_column(String(64), nullable=False, default="search_knowledge_base")
    tool_description: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        default="检索服务器规则、玩法教程、指令、活动等静态知识。回答这类问题前必须先调用本工具。",
    )
    top_k: Mapped[int] = mapped_column(Integer, nullable=False, default=5)
    min_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.35)
    update_time: Mapped[str] = mapped_column(String(30), nullable=False)


class KBToolLog(Base):
    """工具调用审计日志（PRD §5 安全审计）：含内置 RAG 与 MCP 工具。

    prompt 截断 2000 字；args_json 是 LLM 决策的实际执行参数；result_json 是
    截断后的结果摘要（总长 8000 字上限，防日志膨胀）；duration_ms 用于核对
    PRD §5 的性能红线（知识库 1s / MCP 5s）。
    """

    __tablename__ = "kb_tool_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, index=True)
    username: Mapped[str] = mapped_column(String(100), nullable=False, default="")
    tool_name: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    tool_source: Mapped[str] = mapped_column(String(16), nullable=False, default="")  # builtin | mcp
    server_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    server_name: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    prompt: Mapped[str] = mapped_column(Text, nullable=False, default="")  # 触发本轮对话的用户 Prompt
    llm_decision: Mapped[str] = mapped_column(Text, nullable=False, default="")  # LLM 原始 tool_call 参数 JSON
    args_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")  # 实际执行参数
    result_json: Mapped[str] = mapped_column(Text, nullable=False, default="")  # 截断结果摘要
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="ok")  # ok | error | timeout
    error_message: Mapped[str] = mapped_column(Text, nullable=False, default="")
    duration_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    create_time: Mapped[str] = mapped_column(String(30), nullable=False, index=True)


class Staff(Base):
    """工作人员名片台账（员工名片模块 P0，见 docs/员工管理/员工名片模块需求规格.md §7.1）。

    status 仅两态：active / revoked（不引入第三态 expired）。
    过期判定权威是 valid_to（now > valid_to 即已过期），命中时由
    app.staff.expire_due() 把 active 回写为 revoked（revoked_reason='expired'）——
    status 只是快照，避免"定时任务漏跑 = 已过期却显示有效"（规格 §4.5）。

    revoked_reason 取值：离职 / 转岗 / 暂停 / 码异常（人工撤销，后台只能选）+
    'expired'（仅系统写入，后台下拉框不可见）。

    本表不得包含任何隐私字段（真实姓名 / 手机号 / 住址 / 身份证等），
    规格 §3.3 红线从数据层天然满足。
    """

    __tablename__ = "staff"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    staff_code: Mapped[str] = mapped_column(String(32), unique=True, nullable=False, index=True)  # 完整身份码（唯一，任何公开响应不下发）
    display_code: Mapped[str] = mapped_column(String(16), nullable=False, default="")  # 展示码（身份码后四位，页面只回这个）
    game_id: Mapped[str] = mapped_column(String(50), nullable=False)  # 游戏 ID
    nickname: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)  # 公开昵称（可空）
    role: Mapped[str] = mapped_column(String(30), nullable=False)  # 服主/技术员/财务/管理员/建筑/客服
    duty: Mapped[str] = mapped_column(Text, nullable=False, default="")  # 职责范围
    avatar_path: Mapped[str] = mapped_column(String(512), nullable=False, default="")  # 头像相对 URL（复用公告上传目录），默认空
    public_email: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)  # 工作邮箱（可空）
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="active")  # active | revoked
    card_version: Mapped[str] = mapped_column(String(16), nullable=False, default="V1")  # 名片版本
    valid_from: Mapped[str] = mapped_column(String(30), nullable=False)  # 生效时间（北京时间 ISO 字符串）
    valid_to: Mapped[str] = mapped_column(String(30), nullable=False)  # 到期时间（过期判定唯一权威）
    remark: Mapped[str] = mapped_column(String(255), nullable=False, default="")  # 内部备注（任何对外响应不下发）
    create_time: Mapped[str] = mapped_column(String(30), nullable=False)
    update_time: Mapped[str] = mapped_column(String(30), nullable=False)
    revoked_at: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)  # 撤销/失效时间
    revoked_reason: Mapped[str] = mapped_column(String(30), nullable=False, default="")  # 离职|转岗|暂停|码异常|expired


class ServerRecord(Base):
    """游戏服务器地址持久化（monitor.SERVERS 的权威存储，内存字典为读缓存）。

    id 沿用原有数字 id 语义；is_primary 布尔语义用 int（项目规约）。
    """

    __tablename__ = "servers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    address: Mapped[str] = mapped_column(String(255), nullable=False)
    port: Mapped[int] = mapped_column(Integer, nullable=False)
    is_primary: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    create_time: Mapped[str] = mapped_column(String(30), nullable=False)
    update_time: Mapped[str] = mapped_column(String(30), nullable=False)


class SiteSetting(Base):
    """站点设置键值表（系统管理-网站配置；首页个性化元素的可配置存储）。

    与 kb_settings 同款 KV 形态：key 唯一，value 存 JSON 字符串或纯文本。
    键集合由代码定义（app/site_config.py 的 FIELD_DEFS），后台整包读写、不做自由键。
    """

    __tablename__ = "site_settings"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(Text, nullable=False, default="")
    update_time: Mapped[str] = mapped_column(String(30), nullable=False)


# ── 邮箱验证 / 官方推送模块 ────────────────────────────────────────
class EmailCode(Base):
    """邮箱验证码：注册验证与验证码登录共用；一次性消费，5 分钟有效。"""

    __tablename__ = "email_codes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    email: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    code_hash: Mapped[str] = mapped_column(String(255), nullable=False)  # bcrypt 哈希，不明文落库
    purpose: Mapped[str] = mapped_column(String(20), nullable=False, default="register")  # register / login
    expires_at: Mapped[str] = mapped_column(String(30), nullable=False)  # 北京时间 ISO
    used: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)  # 校验失败次数，>5 作废
    ip: Mapped[str] = mapped_column(String(64), nullable=False, default="")  # 发送来源，限流用
    create_time: Mapped[str] = mapped_column(String(30), nullable=False)


class MailLog(Base):
    """官方邮件推送记录：后台按收件人发送，保留主题/正文/回执状态供追溯。"""

    __tablename__ = "mail_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    email: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    username: Mapped[str] = mapped_column(String(100), nullable=False, default="")
    subject: Mapped[str] = mapped_column(String(255), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False, default="")
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="success")  # success / failed
    error: Mapped[str] = mapped_column(Text, nullable=False, default="")
    admin_id: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    admin_name: Mapped[str] = mapped_column(String(100), nullable=False, default="")
    create_time: Mapped[str] = mapped_column(String(30), nullable=False)


# ── 站内信模块（docs/站内信/站内信功能PRD.md） ──────────────────────
# messages：消息主表；user_messages：用户消息状态表；tasks：通用任务表。


class Message(Base):
    """消息主表（站内信）。

    定向消息（reply / like / article_review / beta_review）创建时即插入 user_messages；
    广播消息（system_announcement / activity_announcement）用户点击后才插入。
    """

    __tablename__ = "messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    type: Mapped[str] = mapped_column(
        String(32), nullable=False, index=True
    )  # reply / like / system_announcement / activity_announcement / article_review / beta_review
    category: Mapped[Optional[str]] = mapped_column(
        String(32), nullable=True, index=True
    )  # system / activity / article_review / beta_review
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    content: Mapped[Optional[str]] = mapped_column(Text, nullable=True)  # Markdown 源码（可选）
    related_article_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, index=True)
    related_comment_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    related_user_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, index=True)
    from_user_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, index=True)
    reply_content: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    replied_comment_content: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    is_broadcast: Mapped[int] = mapped_column(Integer, nullable=False, default=0, index=True)
    is_deleted: Mapped[int] = mapped_column(Integer, nullable=False, default=0, index=True)
    status: Mapped[int] = mapped_column(Integer, nullable=False, default=1)  # 0=草稿, 1=已发布（仅广播消息有效）
    created_at: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    updated_at: Mapped[str] = mapped_column(String(30), nullable=False)


class UserMessage(Base):
    """用户消息状态表（收件箱 + 已读/删除状态）。"""

    __tablename__ = "user_messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    message_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    is_read: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_deleted: Mapped[int] = mapped_column(Integer, nullable=False, default=0, index=True)
    created_at: Mapped[str] = mapped_column(String(30), nullable=False)
    updated_at: Mapped[str] = mapped_column(String(30), nullable=False)

    __table_args__ = (UniqueConstraint("user_id", "message_id", name="uq_user_message"),)


# ── 社区（论坛）模块 ──────────────────────────────────────────────
# 实施依据：docs/论坛/论坛模块第一阶段PRD.md §4 + docs/论坛/论坛删除与回收站PRD.md。
# 布尔语义一律 int（项目规约 §9-5）；时间列一律 String(30) 北京时间 ISO 字符串。
#
# 冗余计数（like_count / view_count / comment_count / favorite_count / use_count）
# 的唯一维护口径见第一阶段 PRD §8-D6 / §8-D8——只挂在"文章是否处于 status=1"这一个
# 转移点上（作者删除/恢复进回收站同样走 _set_article_status()，不另开扣减口子）。
#
# 存量表补列共四处：users.status / users.nickname / users.mute_until / announcements.content_type
# / forum_articles 回收站三列（后者见 migrate_forum_article_recycle_columns）。


class ForumCategory(Base):
    """板块（首页标签栏一项）。

    is_system=1 的两条是「首页」与「推荐」：不可删、不可改 code/name，只可改颜色与排序；
    文章禁止投稿到系统板块（PRD §6.2.3）。
    """

    __tablename__ = "forum_categories"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(32), unique=True, nullable=False, index=True)  # URL 参数用
    name: Mapped[str] = mapped_column(String(50), nullable=False)  # 展示名
    color: Mapped[str] = mapped_column(String(16), nullable=False, default="#6366f1")  # 彩色小圆点 hex
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)  # 标签栏排序（升序）
    is_system: Mapped[int] = mapped_column(Integer, nullable=False, default=0)  # 1=系统板块
    is_hidden: Mapped[int] = mapped_column(Integer, nullable=False, default=0)  # 1=标签栏隐藏（直链仍可访问）
    create_time: Mapped[str] = mapped_column(String(30), nullable=False)
    update_time: Mapped[str] = mapped_column(String(30), nullable=False)


class ForumTag(Base):
    """标签（与板块正交，一帖 ≤5 个，发帖时回车可新建）。

    use_count 冗余计数 = 被多少篇 status=1 文章引用，热门排序用（维护口径见 PRD §8-D8）。
    source='user' 即"发帖时自动新建"，后台按此筛出待清理标签。
    """

    __tablename__ = "forum_tags"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(50), unique=True, nullable=False, index=True)
    use_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_hot: Mapped[int] = mapped_column(Integer, nullable=False, default=0)  # 1=后台手动置热
    source: Mapped[str] = mapped_column(String(16), nullable=False, default="user")  # system | user
    create_time: Mapped[str] = mapped_column(String(30), nullable=False)


class ForumArticle(Base):
    """文章（先审后发：投稿 status=0，管理员通过后 1）。

    状态机（PRD §4.3 + 论坛删除与回收站PRD.md §1.1）：
      0 待审核 → 1 已发布 / 2 已驳回；1 → 3 已下架（**仅管理员**）→ 1 恢复；
      0 / 1 / 2 ──(作者删除)──▶ 4 回收站；4 ──(作者或管理员恢复)──▶ status_before_delete；
      4 ──(作者彻底删除 / 管理员硬删 / 超期清理)──▶ 物理删除（级联，不可恢复）。
      任意可编辑状态（0/1/2/3 且 remove_by='author'）经作者编辑保存 → 0 待审核
      （resubmit_count +1，互动数据全部保留；**4 回收站必须先恢复才可编辑**）。
    remove_by 决定"谁把文章移出公开"，进而决定作者能否编辑重提：
      '' 未移除 / 'author' 作者自删（已进回收站 status=4） / 'admin' 管理员下架。
    **status=3 从此只有"管理员下架"这一个来源**，作者删除不再产生 3。

    回收站三列（docs/论坛/论坛删除与回收站PRD.md §1.2；幂次迁移见
    migrate_forum_article_recycle_columns）：
      deleted_at                 进回收站时间，**30 天保留期唯一权威**，'' = 不在回收站；
      status_before_delete       恢复目标（0/1/2）；
      publish_time_before_delete 删前发布时间，恢复时回填（防"删除→恢复"刷榜）。
    """

    __tablename__ = "forum_articles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    category_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)  # 必填普通板块
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)  # Markdown 源码，原样入库
    content_type: Mapped[str] = mapped_column(String(20), nullable=False, default="markdown")  # 第一阶段固定 markdown
    summary: Mapped[str] = mapped_column(String(255), nullable=False, default="")  # 后端从正文截取，不让用户填
    cover_url: Mapped[str] = mapped_column(String(512), nullable=False, default="")  # 封面相对 URL
    author_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    status: Mapped[int] = mapped_column(Integer, nullable=False, default=0)  # 0待审核 1已发布 2已驳回 3已下架(管理员) 4回收站
    review_note: Mapped[str] = mapped_column(String(255), nullable=False, default="")  # 驳回理由 / 下架原因
    is_top: Mapped[int] = mapped_column(Integer, nullable=False, default=0)  # 1=置顶
    is_featured: Mapped[int] = mapped_column(Integer, nullable=False, default=0)  # 1=精华
    view_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    like_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    favorite_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    comment_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)  # 顶层评论数 + 回复数
    publish_time: Mapped[str] = mapped_column(String(30), nullable=False, default="")  # 非 status=1 时为空串
    remove_by: Mapped[str] = mapped_column(String(16), nullable=False, default="")  # '' | author | admin
    resubmit_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)  # 编辑重提次数
    create_time: Mapped[str] = mapped_column(String(30), nullable=False)
    update_time: Mapped[str] = mapped_column(String(30), nullable=False)
    # ── 回收站（status=4 专用）──
    deleted_at: Mapped[str] = mapped_column(String(30), nullable=False, default="")  # 进回收站时间，空=不在回收站
    status_before_delete: Mapped[int] = mapped_column(Integer, nullable=False, default=0)  # 恢复目标 0/1/2
    publish_time_before_delete: Mapped[str] = mapped_column(
        String(30), nullable=False, default=""
    )  # 删前 publish_time，恢复时回填（防刷榜）


class ForumComment(Base):
    """评论（两级楼中楼：parent_id 只指向顶层评论；回复的回复仍挂同一顶层评论）。

    status 1=正常 2=已删除（软删，不出现在列表，comment_count 同步递减）。
    content 为纯文本——不接受 Markdown 与 HTML（PRD §8-D5），渲染时转义 + pre-wrap。
    """

    __tablename__ = "forum_comments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    article_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    author_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    parent_id: Mapped[int] = mapped_column(Integer, nullable=False, default=0)  # 0=顶层评论
    reply_to_user_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)  # 被回复者（仅用于显示"回复 @某人"）
    status: Mapped[int] = mapped_column(Integer, nullable=False, default=1)  # 1=正常, 2=已删除
    like_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    create_time: Mapped[str] = mapped_column(String(30), nullable=False)


class ForumArticleLike(Base):
    """文章点赞关系（切换语义：存在即删、不存在即插）。"""

    __tablename__ = "forum_article_likes"
    __table_args__ = (UniqueConstraint("article_id", "user_id", name="uq_forum_article_likes"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    article_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    user_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    create_time: Mapped[str] = mapped_column(String(30), nullable=False)


class ForumArticleFavorite(Base):
    """文章收藏关系（切换语义同点赞）。"""

    __tablename__ = "forum_article_favorites"
    __table_args__ = (
        UniqueConstraint("article_id", "user_id", name="uq_forum_article_favorites"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    article_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    user_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    create_time: Mapped[str] = mapped_column(String(30), nullable=False)


class ForumCommentLike(Base):
    """评论点赞关系（顶层评论与回复都可点赞）。

    评论被删除（含删顶层时的连带回复）时同步删除对应行，不留孤儿数据（PRD §8-D15 ④）。
    """

    __tablename__ = "forum_comment_likes"
    __table_args__ = (
        UniqueConstraint("comment_id", "user_id", name="uq_forum_comment_likes"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    comment_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    user_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    create_time: Mapped[str] = mapped_column(String(30), nullable=False)


class ForumArticleTag(Base):
    """文章—标签关联表（不用逗号串字段，否则标签合并/重命名/删除会写坏数据）。"""

    __tablename__ = "forum_article_tags"
    __table_args__ = (
        UniqueConstraint("article_id", "tag_id", name="uq_forum_article_tags"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    article_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    tag_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    create_time: Mapped[str] = mapped_column(String(30), nullable=False)


class ForumConfig(Base):
    """社区键值配置（结构仿 KBSetting）。

    读写走白名单（FORUM_CONFIG_KEYS），后台键预留 reward* 三项（PRD §0.3-E，第一阶段无 UI）。
    """

    __tablename__ = "forum_config"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(String(255), nullable=False, default="")


# ── 论坛等级 / 头衔 / 经验（FLPR-36，四张新表，不改动 users） ──────
# 分层：levels=阈值常量表；user_exp=每人当前 exp/level；titles=头衔授予与撤销留痕；
# exp_ledger=经验发放流水（dedup_key 唯一，是"取消再点回不重复加经验"的权威）。
class ForumUserLevel(Base):
    """等级阈值表（首版由 FORUM_LEVEL_SEED 幂等写入，不做后台配置 UI）。"""

    __tablename__ = "forum_user_levels"

    level: Mapped[int] = mapped_column(Integer, primary_key=True)  # 1..N
    name: Mapped[str] = mapped_column(String(50), nullable=False)  # 等级名称
    required_exp: Mapped[int] = mapped_column(Integer, nullable=False)  # 所需累计经验


class ForumUserExp(Base):
    """用户经验进度（与 users 表解耦；封存用户不删行，历史等级徽章仍可展示）。"""

    __tablename__ = "forum_user_exp"

    user_id: Mapped[int] = mapped_column(Integer, primary_key=True)  # = users.id
    exp: Mapped[int] = mapped_column(Integer, nullable=False, default=0)  # 累计经验，只增不减
    level: Mapped[int] = mapped_column(Integer, nullable=False, default=1)  # 由 exp + 阈值表推导
    update_time: Mapped[str] = mapped_column(String(30), nullable=False)


class ForumUserTitle(Base):
    """用户头衔授予记录（手动头衔留痕：撤销只写 revoked_at/revoked_by，不删行）。

    revoked_at='' 表示当前生效；source='system' 为系统自动授予，'manual' 为管理员手动操作。
    """

    __tablename__ = "forum_user_titles"
    __table_args__ = (
        UniqueConstraint("user_id", "title_code", "revoked_at", name="uq_forum_user_title_row"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    title_code: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    source: Mapped[str] = mapped_column(String(16), nullable=False, default="manual")  # system | manual
    granted_at: Mapped[str] = mapped_column(String(30), nullable=False)
    granted_by: Mapped[int] = mapped_column(Integer, nullable=False, default=0)  # 0=系统
    revoked_at: Mapped[str] = mapped_column(String(30), nullable=False, default="")  # ''=生效中
    revoked_by: Mapped[int] = mapped_column(Integer, nullable=False, default=0)  # 0=系统
    displayed: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1
    )  # 1=前台展示该头衔徽章，0=用户自助隐藏（与撤销与否无关）


_forum_title_displayed_migrated = False


def migrate_forum_title_displayed_column() -> None:
    """forum_user_titles 补 displayed 列（用户自助佩戴/展示头衔，2026-11-22）。

    默认 1：存量已授予头衔保持现有展示行为，绝不能因新功能上线而被隐藏。
    幂等：新库 create_all 已含该列，直接跳过；迁移失败不阻断启动。
    """
    global _forum_title_displayed_migrated
    if _forum_title_displayed_migrated:
        return
    try:
        import sqlite3

        con = sqlite3.connect(str(DB_FILE))
        try:
            col_names = [row[1] for row in con.execute("PRAGMA table_info('forum_user_titles')")]
            if "displayed" not in col_names:
                con.execute(
                    "ALTER TABLE forum_user_titles ADD COLUMN displayed INTEGER NOT NULL DEFAULT 1"
                )
                con.commit()
                logger.info("已为 forum_user_titles 表补充 displayed 列（默认展示）")
        finally:
            con.close()
    except Exception as e:
        logger.warning("forum_user_titles.displayed 迁移检查失败: %s", e)
    _forum_title_displayed_migrated = True


class ForumExpLedger(Base):
    """经验发放流水（去重权威）。

    dedup_key 唯一：('article_publish', article_id, create_time) /
    ('article_like', article_id, create_time, liker_id) /
    ('comment_like', comment_id, create_time, liker_id) /
    ('daily_login', date, user_id)（create_time 防 SQLite 复用 rowid 后误撞旧行）。
    点赞关系表取消时物理删行，若以"关系表新增行"为触发点，取消再点回会重复加经验；
    因此以本表 INSERT OR IGNORE 的 rowcount=1 为唯一发放触发点，彻底避免重复计。
    """

    __tablename__ = "forum_exp_ledger"
    __table_args__ = (UniqueConstraint("dedup_key", name="uq_forum_exp_ledger_dedup"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)  # 经验获得者
    amount: Mapped[int] = mapped_column(Integer, nullable=False)
    reason: Mapped[str] = mapped_column(String(24), nullable=False, index=True)
    ref_id: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    actor_id: Mapped[int] = mapped_column(Integer, nullable=False, default=0)  # 触发者（登录=0）
    dedup_key: Mapped[str] = mapped_column(String(80), nullable=False)
    create_time: Mapped[str] = mapped_column(String(30), nullable=False)


# ── 资源中心模块（docs/资源中心/资源中心一阶段MVP需求.md） ──────────
# 五张表：dict_items（类型/平台/游戏版本/侧别/渠道/标签字典）+ resources +
# resource_versions + version_assets + download_events。
# 布尔语义一律 int（项目规约 §9-5）；时间列一律 String(30) 北京时间 ISO 字符串；
# 下载计数口径是「下载跳转次数」（记录的是本站下载按钮跳转点击，不是 GitHub 实际下载量）。


class DictItem(Base):
    """资源中心字典表：资源类型 / 平台 / 游戏版本 / 侧别 / 发布渠道 / 标签。

    type 取值（RES_DICT_TYPES 同源）：resource_type / platform / game_version /
    side / release_channel / tag。后台可增改（MVP 无删除入口，enabled=0 即"删"）。
    """

    __tablename__ = "dict_items"
    __table_args__ = (UniqueConstraint("type", "key", name="uq_dict_type_key"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    type: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    key: Mapped[str] = mapped_column(String(64), nullable=False)  # 筛选 URL 参数值用
    label: Mapped[str] = mapped_column(String(64), nullable=False)  # 展示名
    sort: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    enabled: Mapped[int] = mapped_column(Integer, nullable=False, default=1)  # 1=启用 0=停用
    create_time: Mapped[str] = mapped_column(String(30), nullable=False)
    update_time: Mapped[str] = mapped_column(String(30), nullable=False)


class Resource(Base):
    """资源主表（模组/插件等）。status 四态 + deleted_at 软删除。

    side / status 为字符串枚举（与 versions 的 channel 一致对外下发）；
    平台 / 游戏版本 / 标签走关联表（resource_platforms / resource_game_versions /
    resource_tags），用于列表筛选——不用逗号串，否则筛选要全表扫描且无法去重统计。
    """

    __tablename__ = "resources"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    slug: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    resource_type: Mapped[str] = mapped_column(String(32), nullable=False, default="mod")  # dict resource_type.key
    summary: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    description_md: Mapped[str] = mapped_column(Text, nullable=False, default="")  # Markdown 详情，原样入库前端渲染
    icon_url: Mapped[str] = mapped_column(String(512), nullable=False, default="")
    cover_url: Mapped[str] = mapped_column(String(512), nullable=False, default="")
    side: Mapped[str] = mapped_column(String(16), nullable=False, default="both")  # client/server/both
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="draft", index=True)  # draft/published/hidden/archived
    featured: Mapped[int] = mapped_column(Integer, nullable=False, default=0)  # 1=推荐
    sort_weight: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    github_repo_url: Mapped[str] = mapped_column(String(512), nullable=False, default="")
    issues_url: Mapped[str] = mapped_column(String(512), nullable=False, default="")
    docs_url: Mapped[str] = mapped_column(String(512), nullable=False, default="")
    # 自定义外链（Modrinth / 爱发电等）：JSON 数组 [{"label","url"}]，序列化/校验
    # 口径见 resource_center.py 的 _normalize_custom_links；上限 10 条。
    custom_links: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    created_by: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)  # 后台操作人 username
    download_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)  # 冗余计数=download_events 行数（见 resource_center.py 维护口径）
    create_time: Mapped[str] = mapped_column(String(30), nullable=False)
    update_time: Mapped[str] = mapped_column(String(30), nullable=False)
    deleted_at: Mapped[str] = mapped_column(String(30), nullable=False, default="")  # 软删除时间，空=未删


class ResourcePlatform(Base):
    """资源—平台关联（列表筛选用，(resource_id, key) 联合唯一防重复）。"""

    __tablename__ = "resource_platforms"
    __table_args__ = (UniqueConstraint("resource_id", "platform_key", name="uq_resource_platform"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    resource_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    platform_key: Mapped[str] = mapped_column(String(64), nullable=False)
    create_time: Mapped[str] = mapped_column(String(30), nullable=False)


class ResourceGameVersion(Base):
    """资源—游戏版本关联（列表筛选用）。"""

    __tablename__ = "resource_game_versions"
    __table_args__ = (UniqueConstraint("resource_id", "game_version_key", name="uq_resource_game_version"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    resource_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    game_version_key: Mapped[str] = mapped_column(String(64), nullable=False)
    create_time: Mapped[str] = mapped_column(String(30), nullable=False)


class ResourceTag(Base):
    """资源—标签关联（标签 key 来自 dict_items type=tag）。"""

    __tablename__ = "resource_tags"
    __table_args__ = (UniqueConstraint("resource_id", "tag_key", name="uq_resource_tag"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    resource_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    tag_key: Mapped[str] = mapped_column(String(64), nullable=False)
    create_time: Mapped[str] = mapped_column(String(30), nullable=False)


class ResourceVersion(Base):
    """资源版本表。同一资源下 version 唯一；is_latest_stable 每资源最多一个
    （唯一权威维护口径在 resource_center.py 的 _set_latest_stable）。

    game_versions / platforms 存 JSON 数组（详情页展示用）；列表筛选走资源级关联表。
    """

    __tablename__ = "resource_versions"
    __table_args__ = (UniqueConstraint("resource_id", "version", name="uq_resource_version"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    resource_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    version: Mapped[str] = mapped_column(String(64), nullable=False)
    release_tag: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    channel: Mapped[str] = mapped_column(String(16), nullable=False, default="stable")  # stable/beta/alpha
    published_at: Mapped[str] = mapped_column(String(30), nullable=False, default="")  # 发布日期（北京时间 ISO）
    game_versions: Mapped[str] = mapped_column(Text, nullable=False, default="[]")  # JSON 数组，元素=dict game_version.key
    platforms: Mapped[str] = mapped_column(Text, nullable=False, default="[]")  # JSON 数组
    side: Mapped[str] = mapped_column(String(16), nullable=False, default="both")
    changelog_md: Mapped[str] = mapped_column(Text, nullable=False, default="")
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="visible", index=True)  # visible/hidden/archived
    is_latest_stable: Mapped[int] = mapped_column(Integer, nullable=False, default=0)  # 1=最新稳定版（每资源≤1）
    # 版本来源：manual=后台手动录入，github=GitHub Release 同步（批量新增或单版本覆盖过）。
    # 只标记来源，不改变任何写入权限——手动编辑入口对两类版本一致。
    source: Mapped[str] = mapped_column(String(16), nullable=False, default="manual")
    # 最近一次 GitHub 同步时间（北京时间 ISO，含批量/单版本；手动录入为空串）。
    github_synced_at: Mapped[str] = mapped_column(String(30), nullable=False, default="")
    create_time: Mapped[str] = mapped_column(String(30), nullable=False)
    update_time: Mapped[str] = mapped_column(String(30), nullable=False)
    deleted_at: Mapped[str] = mapped_column(String(30), nullable=False, default="")


class VersionAsset(Base):
    """版本下载资产：一个版本可挂多个文件。url 必须是 https://github.com/ 开头的
    Release 资产链接（写入时校验）；下载一律经 /download/asset/{id} 端点跳转，
    前台不得直接暴露 GitHub URL（防绕过计数与开放重定向由端点侧保证）。"""

    __tablename__ = "version_assets"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    version_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    url: Mapped[str] = mapped_column(String(1024), nullable=False)
    purpose: Mapped[str] = mapped_column(String(16), nullable=False, default="main")  # main/additional
    sort: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_primary: Mapped[int] = mapped_column(Integer, nullable=False, default=0)  # 1=主资产（每版本≤1，无则取 sort 第一个可见资产）
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="visible")  # visible/hidden
    # 来源：manual=后台手动录入，github=GitHub Release 同步（同步重写资产时先软删
    # 全部 github 来源行再重建，manual 行一律保留——防管理员手工补充的文件被冲掉）。
    source: Mapped[str] = mapped_column(String(16), nullable=False, default="manual")
    create_time: Mapped[str] = mapped_column(String(30), nullable=False)
    update_time: Mapped[str] = mapped_column(String(30), nullable=False)
    deleted_at: Mapped[str] = mapped_column(String(30), nullable=False, default="")


class DownloadEvent(Base):
    """下载跳转事件（一次有效跳转一行）。

    不存原始 IP（隐私口径见需求 §2）：ip_hash = sha256(ip + RESOURCE_IP_SALT)[:16]，
    只用于「同 IP+资产 24h 去重展示计数」与限流统计，不可反推。
    """

    __tablename__ = "download_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    resource_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    version_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    asset_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    created_at: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    ip_hash: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    user_agent: Mapped[str] = mapped_column(String(255), nullable=False, default="")  # 可选，截断存储
    referer: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    # 展示计数去重标记（TODO P1）：1=本事件已计入 resources.download_count 冗余计数，
    # 0=同 IP+资产 24h 窗口内的重复跳转（事件保留但不再累加展示计数）。
    counted: Mapped[int] = mapped_column(Integer, nullable=False, default=1)


# FTS5 可用性标志（init_db 时探测；个别发行版的 SQLite 未编译 FTS5 时降级为仅向量检索）
fts_available = True


async def seed_forum_user_levels(conn) -> None:
    """等级阈值常量表 seed（FLPR-36，幂等；阈值改常量后重启即覆盖，不动用户 exp）。"""
    for level, name, required_exp in FORUM_LEVEL_SEED:
        await conn.exec_driver_sql(
            "INSERT INTO forum_user_levels (level, name, required_exp) VALUES (?, ?, ?) "
            "ON CONFLICT(level) DO UPDATE SET name=excluded.name, required_exp=excluded.required_exp",
            (level, name, required_exp),
        )


async def init_db():
    """Create all tables on startup."""
    global fts_available
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        # WAL：多进程/并发写同一个库文件必须开，否则 database is locked。
        # journal_mode 是**库级**且持久化在库文件里，建表时设一次即可；
        # busy_timeout / synchronous 是**连接级**，已挂到 engine 的 "connect" 事件
        # （_set_sqlite_pragmas）——每请求独立连接后，在这里设只对这一条连接有效。
        (await conn.exec_driver_sql("PRAGMA journal_mode=WAL")).scalar()
        # FTS5 全文索引：trigram 分词（unicode61 不切分中文，中文检索会完全失效）。
        # 独立表（非 external content）：写入时显式指定 rowid = kb_chunks.id，
        # 删除时 DELETE ... WHERE rowid IN (...)，不需要触发器（决策记录 §4）。
        try:
            await conn.exec_driver_sql(
                "CREATE VIRTUAL TABLE IF NOT EXISTS kb_chunks_fts "
                "USING fts5(content, tokenize='trigram')"
            )
            fts_available = True
        except Exception as e:  # 编译期未带 FTS5 的 SQLite：不阻断启动，降级仅向量
            fts_available = False
            logger.error("SQLite 不支持 FTS5，知识库全文检索不可用（仅向量检索）: %s", e)
    # 论坛等级阈值常量表 seed（FLPR-36，幂等）。必须独立事务：PRAGMA journal_mode=WAL
    # 不能在事务内执行，上面的建表事务提交后再写。
    async with engine.begin() as conn:
        await seed_forum_user_levels(conn)
    # 存量库补列（新库 create_all 已含新列，迁移幂等直接跳过）
    migrate_user_extra_columns()
    migrate_user_avatar_column()
    migrate_user_mute_column()
    migrate_user_email_verified_column()
    migrate_forum_article_recycle_columns()
    migrate_forum_title_displayed_column()
    # 资源中心：预置字典种子（幂等，按 type+key 判存，不覆盖后台改过的值）
    await seed_resource_dict_items()
    # 资源中心：resources.custom_links 存量库补列（幂等）
    migrate_resource_custom_links_column()
    # 资源中心：download_events.counted 存量库补列（幂等，展示计数 24h 去重用）
    migrate_download_event_counted_column()
    # 资源中心：GitHub Release 双轨同步标记列（幂等，source / github_synced_at）
    migrate_resource_version_sync_columns()
    # 智能客服 P1：内置工具配置种子行（幂等，id=1 固定行）
    await seed_kb_tool_config()
    # 资源中心：版本 published_at 纯日期存量修复（幂等，排序沉底问题）
    await repair_resource_published_at()
    # 智能客服 P1：MCP Server 鉴权方式列（幂等；存量行为为自动回填）
    migrate_kb_mcp_auth_columns()
    # 智能客服：文档上传列（FLPR-67，幂等；存量行默认 markdown / 无原始文件）
    migrate_kb_document_upload_columns()
    # 知识库文档树（FLPR-71，幂等；存量行 node_id 留空由迁移脚本回填）
    migrate_kb_document_node_columns()
    # 商城：商品封面 / 详情多图列（幂等；存量行默认无图）
    migrate_shop_product_images_columns()
    # 站内信：announcements 表迁移到 messages 表（仅对存量库执行，新库跳过）
    await migrate_announcements_to_messages()


# ── 资源中心预置字典 ──────────────────────────────────────────────
# 与 forum.SEED_CATEGORIES 同思路：首次启动写入默认字典项，幂等跳过已存在的
# （按 type+key 判存），后台改过的 label/sort 不会被覆盖。side / release_channel
# 是固定枚举也一并入字典，后台与前台统一从 /api/resources/filters 取选项。
RES_DICT_DEFAULTS: list[tuple[str, str, str, int]] = [
    # (type, key, label, sort)
    ("resource_type", "mod", "模组", 0),
    ("resource_type", "plugin", "插件", 1),
    ("resource_type", "datapack", "数据包", 2),
    ("resource_type", "config", "配置", 3),
    ("resource_type", "other", "其他", 4),
    ("platform", "fabric", "Fabric", 0),
    ("platform", "forge", "Forge", 1),
    ("platform", "neoforge", "NeoForge", 2),
    ("platform", "paper", "Paper", 3),
    ("platform", "purpur", "Purpur", 4),
    ("platform", "spigot", "Spigot", 5),
    ("platform", "bukkit", "Bukkit", 6),
    ("platform", "velocity", "Velocity", 7),
    ("platform", "bungeecord", "BungeeCord", 8),
    ("game_version", "26.3", "26.3", 0),
    ("game_version", "26.2", "26.2", 1),
    ("game_version", "26.1", "26.1", 2),
    ("game_version", "1.21", "1.21", 3),
    ("game_version", "1.20", "1.20", 4),
    ("game_version", "1.19", "1.19", 5),
    ("game_version", "1.18", "1.18", 6),
    ("side", "client", "客户端", 0),
    ("side", "server", "服务端", 1),
    ("side", "both", "双端", 2),
    ("release_channel", "stable", "Stable", 0),
    ("release_channel", "beta", "Beta", 1),
    ("release_channel", "alpha", "Alpha", 2),
]

# 标签字典预留给后台自建（tag 无预置项，避免拍脑袋定标签体系）

_resource_dict_seeded = False


async def seed_resource_dict_items() -> None:
    """写入资源中心预置字典（幂等；失败不阻断启动，可后台手工补）。"""
    global _resource_dict_seeded
    if _resource_dict_seeded:
        return
    _resource_dict_seeded = True
    try:
        from datetime import datetime
        from zoneinfo import ZoneInfo

        now = datetime.now(ZoneInfo("Asia/Shanghai")).strftime("%Y-%m-%dT%H:%M:%S")
        async with async_session_maker() as session:
            r = await session.execute(select(DictItem.type, DictItem.key))
            existing = {(t, k) for t, k in r.all()}
            added = 0
            for dtype, key, label, sort in RES_DICT_DEFAULTS:
                if (dtype, key) in existing:
                    continue
                session.add(
                    DictItem(
                        type=dtype,
                        key=key,
                        label=label,
                        sort=sort,
                        enabled=1,
                        create_time=now,
                        update_time=now,
                    )
                )
                added += 1
            if added:
                await session.commit()
                logger.info("资源中心字典种子：已写入 %s 项", added)
    except Exception:
        logger.warning("资源中心字典种子写入失败", exc_info=True)
        _resource_dict_seeded = False


_resource_published_at_repaired = False


async def repair_resource_published_at() -> None:
    """存量修复（一次性，幂等）：把历史纯日期 'YYYY-MM-DD' 的
    resource_versions.published_at 补成 'YYYY-MM-DDT23:59:59'。

    不修的后果：详情页/后台按 published_at 字符串降序排序时，纯日期值
    ('2026-11-10') 字典序小于同时日带时间值 ('2026-11-10T19:22:44')，
    这些版本会永久沉底。补当日最末一秒（23:59:59）：只选日期 = 当天发布，
    语义上应视为同日最新（版本迭代的新版本排在同日旧版本之前）。
    新写入已由 resource_center._normalize_published_at 归一化，本函数只兜历史数据。
    失败不阻断启动。
    """
    global _resource_published_at_repaired
    if _resource_published_at_repaired:
        return
    _resource_published_at_repaired = True
    try:
        async with async_session_maker() as session:
            r = await session.execute(
                select(ResourceVersion).where(
                    ResourceVersion.published_at.regexp_match(
                        r"^\d{4}-\d{2}-\d{2}(T00:00:00)?$(?<!x)"
                    )
                )
            )
            rows = r.scalars().all()
            if not rows:
                return
            for v in rows:
                v.published_at = f"{v.published_at[:10]}T23:59:59"
            await session.commit()
            logger.info(
                "已修复 %d 条版本 published_at 纯日期为完整 ISO（补 T23:59:59）", len(rows)
            )
    except Exception:
        logger.warning("版本 published_at 存量修复失败", exc_info=True)
        _resource_published_at_repaired = False


_kb_tool_config_seeded = False


async def seed_kb_tool_config() -> None:
    """智能客服 P1：内置工具配置种子行（id=1，幂等；失败不阻断启动）。"""
    global _kb_tool_config_seeded
    if _kb_tool_config_seeded:
        return
    _kb_tool_config_seeded = True
    try:
        from datetime import datetime
        from zoneinfo import ZoneInfo

        now = datetime.now(ZoneInfo("Asia/Shanghai")).strftime("%Y-%m-%dT%H:%M:%S")
        async with async_session_maker() as session:
            row = await session.get(KBToolConfig, 1)
            if row is None:
                session.add(KBToolConfig(id=1, update_time=now))
                await session.commit()
                logger.info("智能客服内置工具配置种子行已写入（kb_tool_config id=1）")
    except Exception:
        logger.warning("智能客服内置工具配置种子写入失败", exc_info=True)
        _kb_tool_config_seeded = False


# ── 站内信存量数据迁移 ────────────────────────────────────────────────
_announcements_migrated = False


async def migrate_announcements_to_messages() -> None:
    """将存量 announcements 表数据迁移到 messages 表，随后删除旧表。

    幂等：迁移一次后不再执行。新库（无 announcements 表）直接跳过。
    """
    global _announcements_migrated
    if _announcements_migrated:
        return
    try:
        import sqlite3
        from datetime import datetime
        from zoneinfo import ZoneInfo

        _TZ = ZoneInfo("Asia/Shanghai")
        def _now_iso() -> str:
            return datetime.now(_TZ).strftime("%Y-%m-%dT%H:%M:%S")

        con = sqlite3.connect(str(DB_FILE))
        try:
            cur = con.cursor()
            # 检查 announcements 表是否存在
            cur.execute(
                "SELECT count(*) FROM sqlite_master WHERE type='table' AND name='announcements'"
            )
            if cur.fetchone()[0] == 0:
                _announcements_migrated = True
                return

            # 检查 messages 表是否已有数据（防止重复迁移）
            cur.execute("SELECT count(*) FROM messages")
            if cur.fetchone()[0] > 0:
                logger.info("站内信迁移跳过：messages 表已有数据")
                _announcements_migrated = True
                return

            # 查询所有公告
            cur.execute(
                "SELECT id, title, content, content_type, is_published, creator, "
                "       publish_time, create_time, update_time FROM announcements"
            )
            rows = cur.fetchall()
            if not rows:
                logger.info("站内信迁移：announcements 表无数据")
            else:
                now = _now_iso()
                for row in rows:
                    (
                        ann_id,
                        title,
                        content,
                        content_type,
                        is_published,
                        creator,
                        publish_time,
                        create_time,
                        update_time,
                    ) = row
                    # 尝试把 creator 字符串映射到 users.id
                    from_user_id = None
                    if creator:
                        user_row = cur.execute(
                            "SELECT id FROM users WHERE username = ? OR nickname = ?",
                            (creator, creator),
                        ).fetchone()
                        if user_row:
                            from_user_id = user_row[0]

                    cur.execute(
                        "INSERT INTO messages "
                        "(type, category, title, content, is_broadcast, is_deleted, status, "
                        " from_user_id, created_at, updated_at) "
                        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        (
                            "system_announcement",
                            "system",
                            title or "",
                            content or "",
                            1,
                            0,
                            1 if is_published else 0,
                            from_user_id,
                            create_time or now,
                            update_time or now,
                        ),
                    )
                con.commit()
                logger.info("站内信迁移完成：%s 条公告已写入 messages 表", len(rows))

            # 删除旧表
            cur.execute("DROP TABLE IF EXISTS announcements")
            con.commit()
            logger.info("站内信迁移：旧 announcements 表已删除")
            _announcements_migrated = True
        finally:
            con.close()
    except Exception as e:
        logger.warning("站内信迁移失败（不阻断启动）: %s", e)


# ── 官网商城（商城 MVP，docs/商城系统/商城MVP实现PRD.md §5） ──────────
# 六张新表全部由 create_all 建出（存量库无这些表，无需补列迁移）。
# 约定：bool 语义用 int；时间一律 String(30) 北京时间 naive ISO；
# 金额一律以「分」存整数（price_cents / amount_cents），对外 JSON 再按元展示两位小数，
# 全程不引入浮点比较（PR-07）。
# 一码一单、一单一码：shop_cdk_codes.code 唯一、order_id 唯一且可空。


class ShopProduct(Base):
    """商城商品（MVP：单商品单订单，不支持合并支付）。"""

    __tablename__ = "shop_products"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    category: Mapped[str] = mapped_column(String(50), nullable=False, default="", server_default="")
    description: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    # 封面与详情多图：URL 走通用上传接口 /api/announcement/upload/image 的相对路径；
    # images_json 存 JSON 数组文本（对外 JSON 为 camelCase 的 images 数组）
    cover_url: Mapped[str] = mapped_column(
        String(512), nullable=False, default="", server_default=""
    )
    images_json: Mapped[str] = mapped_column(
        Text, nullable=False, default="[]", server_default="[]"
    )
    price_cents: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")  # 金额（分）
    is_published: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")  # 0=下架 1=上架
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    created_at: Mapped[str] = mapped_column(String(30), nullable=False)
    updated_at: Mapped[str] = mapped_column(String(30), nullable=False)


class ShopOrder(Base):
    """商城订单：out_trade_no 全局唯一；状态机见 PRD §5。"""

    __tablename__ = "shop_orders"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    out_trade_no: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True)
    user_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    username: Mapped[str] = mapped_column(String(100), nullable=False, default="", server_default="")  # 下单时快照，后台展示用
    product_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    product_name: Mapped[str] = mapped_column(String(100), nullable=False, default="", server_default="")  # 价格/名称快照
    amount_cents: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")  # 下单时价格快照（分）
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="pending_payment", server_default="pending_payment"
    )  # pending_payment | paid_pending_assign | delivered | pending_restock | cancelled
    pay_type: Mapped[str] = mapped_column(String(32), nullable=False, default="", server_default="")
    trade_no: Mapped[str] = mapped_column(String(64), nullable=False, default="", server_default="")  # 平台订单号
    paid_at: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    cdk_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    created_at: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    updated_at: Mapped[str] = mapped_column(String(30), nullable=False)


class ShopCdkCode(Base):
    """CDK 码池：status 四态；expired 由分配/导入时按 expires_at 回写，不靠定时任务。"""

    __tablename__ = "shop_cdk_codes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(128), nullable=False, unique=True, index=True)
    product_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="available", server_default="available"
    )  # available | allocated | void | expired
    order_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, unique=True)
    expires_at: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)  # 北京时间 ISO，空=永不过期
    batch_no: Mapped[str] = mapped_column(String(64), nullable=False, default="", server_default="")
    remark: Mapped[str] = mapped_column(String(255), nullable=False, default="", server_default="")
    imported_by: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    imported_at: Mapped[str] = mapped_column(String(30), nullable=False, default="", server_default="")
    allocated_at: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)


class ShopPayNotifyLog(Base):
    """支付异步通知原始报文与处理结果（金审追溯；不含任何密钥）。"""

    __tablename__ = "shop_pay_notify_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    out_trade_no: Mapped[str] = mapped_column(String(64), nullable=False, default="", server_default="", index=True)
    raw_params: Mapped[str] = mapped_column(Text, nullable=False, default="{}", server_default="{}")  # JSON 文本
    sign_valid: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    result: Mapped[str] = mapped_column(String(24), nullable=False, default="fail", server_default="fail")  # success | fail
    message: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    created_at: Mapped[str] = mapped_column(String(30), nullable=False, index=True)


class ShopCdkImportLog(Base):
    """CDK 导入报告：成功/重复/非法分行统计，detail 存跳过原因摘要。"""

    __tablename__ = "shop_cdk_import_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    product_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    filename: Mapped[str] = mapped_column(String(255), nullable=False, default="", server_default="")
    operator_id: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    total_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    success_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    duplicate_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    invalid_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    detail: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    created_at: Mapped[str] = mapped_column(String(30), nullable=False, index=True)


class ShopAuditLog(Base):
    """商城后台操作审计（导入 / 作废 / 补发 / 商品上下架）。"""

    __tablename__ = "shop_audit_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    operator_id: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    operator_name: Mapped[str] = mapped_column(String(100), nullable=False, default="", server_default="")
    action: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    target_type: Mapped[str] = mapped_column(String(32), nullable=False, default="", server_default="")
    target_id: Mapped[str] = mapped_column(String(64), nullable=False, default="", server_default="")
    detail: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    created_at: Mapped[str] = mapped_column(String(30), nullable=False, index=True)