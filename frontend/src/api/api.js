import axiosInstance from './axiosInstance';
import McConfig from '../config/mc-config.js';
import { getToken } from '../utils/auth.js';

// 认证API（登录 / 注册 / 滑块验证码 / 当前用户）
export const authAPI = {
  /**
   * 获取注册用滑块拼图验证码
   * @returns {Promise} - data: {captchaId, backgroundImage, pieceImage, sliderY}
   *   backgroundImage/pieceImage 为 PNG base64 data URI，sliderY 为拼图块纵向位置(px)
   */
  getCaptcha: () => {
    return axiosInstance.get('/api/auth/captcha');
  },

  /**
   * 校验滑块位置（成功后 captchaId 标记为已验证，注册时消费；失败即作废需重新获取）
   * silent: 校验失败属常规交互，不弹全局错误框，由滑块组件在滑轨内标红提示
   * @param {{captchaId: string, x: number}} payload - x 为拼图块横向位置(px，相对底图左侧)
   * @returns {Promise} - data: {verified: true}
   */
  verifyCaptcha: (payload) => {
    return axiosInstance.post('/api/auth/captcha/verify', payload, { silent: true });
  },

  /**
   * 发送邮箱验证码（注册 / 验证码登录共用，4 位数字 5 分钟有效）
   * @param {{email: string, purpose: 'register'|'login'}} payload
   * @returns {Promise} - data: {sent, expiresIn, devCode?} devCode 仅开发模式返回
   */
  sendEmailCode: (payload) => {
    return axiosInstance.post('/api/email/send-code', payload);
  },

  /**
   * 注册（邮箱作为初始用户名；需邮箱验证码 + 滑块双重校验）
   * @param {{email: string, password: string, confirmPassword: string, captchaId: string, emailCode: string}} payload
   * @returns {Promise} - data: {username, role}
   */
  register: (payload) => {
    return axiosInstance.post('/api/auth/register', payload);
  },

  /**
   * 帐号密码登录
   * @param {{username: string, password: string}} payload
   * @returns {Promise} - data: {token, id, username, nickname, role, avatar}
   */
  login: (payload) => {
    return axiosInstance.post('/api/auth/login', payload);
  },

  /**
   * 邮箱验证码登录（无需密码）
   * @param {{email: string, emailCode: string}} payload
   * @returns {Promise} - data: 同 login
   */
  loginByCode: (payload) => {
    return axiosInstance.post('/api/auth/login/code', payload);
  },

  /**
   * 获取当前登录用户信息（校验 token、恢复会话）
   * @returns {Promise} - data: {id, username, nickname, email, role, avatar}
   */
  getMe: () => {
    return axiosInstance.get('/api/auth/me');
  },

  /**
   * 上传头像（仅 jpg/png/webp、≤2MB；后端中心裁剪 256×256 并清理旧文件，FLPR-31）
   *
   * ⚠️ 与 forumAPI.uploadImage 同理，必须显式声明 multipart/form-data，
   * 否则 axiosInstance 的默认 JSON 头会把 FormData 序列化成 JSON → 422。
   *
   * @param {File} file
   * @returns {Promise} - data: {url} 新头像相对 URL
   */
  uploadAvatar: (file) => {
    const fd = new FormData();
    fd.append('file', file);
    return axiosInstance.post('/api/auth/avatar', fd, {
      timeout: 30000,
      headers: { 'Content-Type': 'multipart/form-data' }
    });
  }
};

// 服务器配置API（游戏服务器地址由后端 /monitor/servers 统一维护）
export const serverConfigAPI = {
  /**
   * 获取游戏服务器地址列表
   * @returns {Promise} - data: {servers: [{id, name, address, port, display}], primary}
   */
  getServers: () => {
    return axiosInstance.get('/api/monitor/servers', { silent: true });
  }
};

// 首页和根组件挂载时共用同一请求；完成后释放，后续访问仍能取到最新配置。
let pendingSiteConfig;
export const siteConfigAPI = {
  /**
   * 公开：首页渲染读取
   * @returns {Promise} - data: {site: {title, name, logo}, banner: {enabled, text, linkText, linkUrl}, hero: {...}, video: {...}, faction: {...}, forum: {carouselImages}, footer: {...}}
   */
  getConfig: () => {
    if (!pendingSiteConfig) {
      pendingSiteConfig = axiosInstance.get('/api/site-config', { silent: true })
        .finally(() => { pendingSiteConfig = null; });
    }
    return pendingSiteConfig;
  }
};

// 服务器监控相关API
export const serverMonitorAPI = {
  /**
   * 获取服务器状态信息
   * @param {number} serverId - 服务器ID
   * @param {string} startTime - 开始时间 (YYYY-MM-DD HH:mm:ss)
   * @param {string} endTime - 结束时间 (YYYY-MM-DD HH:mm:ss)
   * @param {number} [timePeriod=1] - 返回指标数据时间间隔，单位小时,默认1h
   * @returns {Promise} - 返回Promise对象
   */
  getServerInfo: (serverId, startTime, endTime, timePeriod = 1) => {
    return axiosInstance.get(`/api/monitor/server-info/${serverId}`, {
      // 监控失败在状态区内提示，轮询时不反复弹全局错误框。
      silent: true,
      params: {
        start_time: startTime,
        end_time: endTime,
        time_period: timePeriod
      }
    });
  }
};

// 阵营对战玩法内测资格申请API（需登录；管理端接口在 admin-frontend 维护）
export const factionBetaAPI = {
  /**
   * 提交内测申请（每账号一份，被拒后可重新提交覆盖）
   * @param {{mcId: string, email: string, faction: string, experience: string, weeklyHours: string, motivation: string}} payload
   * @returns {Promise} - data: 申请详情（含 status）
   */
  apply: (payload) => {
    return axiosInstance.post('/api/faction-beta/apply', payload);
  },

  /**
   * 查询当前登录用户的申请
   * @returns {Promise} - data: {application: 申请详情 | null}
   */
  getMyApplication: () => {
    return axiosInstance.get('/api/faction-beta/my');
  }
};

// 客服 API（智能客服 P0）
// 注意：/kb/chat 是 SSE 流式接口，浏览器端 axios 不支持读取 POST 响应的增量 body，
// 因此这里用 fetch + ReadableStream 实现（baseURL 仍取自 McConfig，与其他接口保持一致）。
// 该接口与 /api/messages/stream 是全项目仅有的两个不返回 {code, message, data} 包络的接口，
// 帧协议见 docs/智能客服/智能客服P0落地方案.md §4.3
export const chatAPI = {
  /** 客服元信息：data: {enabled, title, greeting, faq, model} */
  getInfo: () => axiosInstance.get('/api/kb/info'),

  /**
   * 流式问答。逐帧回调 onEvent(frame)，帧形如：
   *   {sources: [{id?, title, sourceType?, score?}]}  来源（P1 Agent 模式下可能只有 title 且循环结束后才发）
   *   {tool: {name, label, state}}                    工具调用链路（P1 §4.1：state ∈ running|ok|error，
   *                                                   label 是语义化动作名，服务端保证绝不含参数/命令）
   *   {reasoning: "..."} / {delta: "..."}             交错出现
   *   {fallback: true} / {error: "..."}               可选
   * 收尾以流结束（服务端保证发 [DONE]，此处作为普通帧结束处理）为准。
   * @param {{message: string, history?: Array, signal?: AbortSignal, onEvent: Function}} options
   */
  streamChat: async ({ message, history = [], signal, onEvent }) => {
    const url = `${McConfig.baseApiURL}/api/kb/chat`;
    // /kb/chat 仅登录用户可用：fetch 不走 axiosInstance，需自行按请求拦截器同口径携带 JWT
    const headers = { 'Content-Type': 'application/json' };
    const token = getToken();
    if (token) headers.Authorization = `Bearer ${token}`;
    const res = await fetch(url, {
      method: 'POST',
      headers,
      body: JSON.stringify({ message, history }),
      signal,
    });
    if (!res.ok) {
      // 流开始前的错误走标准 HTTP：FastAPI detail / 包络 message（项目统一错误口径）
      let msg = `请求失败：${res.status}`;
      try {
        const j = await res.json();
        if (Array.isArray(j.detail)) msg = j.detail[0]?.msg || msg; // Pydantic 校验错误
        else msg = j.detail || j.message || msg;
      } catch {}
      const err = new Error(msg);
      err.status = res.status; // 调用方可按状态码处理（如 401 → 会话过期引导重新登录）
      throw err;
    }
    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buf = '';
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      buf += decoder.decode(value, { stream: true });
      const frames = buf.split('\n\n');
      buf = frames.pop() || '';                    // 末段可能不完整，留到下一轮
      for (const frame of frames) {
        for (const line of frame.split('\n')) {
          if (!line.startsWith('data:')) continue;  // 忽略 ": ping" 保活注释
          const payload = line.slice(5).trim();
          if (!payload || payload === '[DONE]') continue;
          try { onEvent(JSON.parse(payload)); } catch { /* 单帧解析失败不中断整条流 */ }
        }
      }
    }
  },
};

// 员工名片 API（验证页 /staff/:code 与总览页 /team 的公开只读接口）
// 响应为白名单模型：不含 remark、不含完整 staffCode（只有展示码后四位 displayCode）；
// "格式非法 / 不存在 / 超长输入"统一返回 state='not_found'（同一响应体，规格 §6.4）
export const staffAPI = {
  /**
   * 验证页数据（四态）
   * @param {string} code - 完整身份码（路由参数；后端只做 strip，不做大小写归一）
   * @returns {Promise} - data:
   *   valid    → {state:'valid', displayCode, gameId, nickname, role, duty, avatarPath, publicEmail, cardVersion, updateTime, validFrom, validTo}
   *   revoked  → {state:'revoked', reason: '离职'|'转岗'|'暂停'|'码异常'}（白名单：不含旧联系方式）
   *   expired  → {state:'expired'}
   *   not_found→ {state:'not_found'}
   */
  getVerify: (code) => {
    return axiosInstance.get(`/api/staff/public/${encodeURIComponent(code)}`, { silent: true });
  },

  /**
   * 管理组总览（现任且在有效期内）
   * @returns {Promise} - data: {items: [{gameId, nickname, role, duty, avatarPath}], total}
   */
  getTeam: () => {
    return axiosInstance.get('/api/staff/public/team', { silent: true });
  }
};

// 社区（论坛）API —— 契约参照 backend/app/forum.py（模块只声明 prefix="/forum"，
// /api 由 main.py 全局挂载；本项目前端不改 axios baseURL，路径里手写 /api）。
// 管理端接口在 admin-frontend/src/api/forum.ts 同步维护。
export const forumAPI = {
  /* ── 公开（匿名可调） ── */

  /**
   * 板块列表（过滤 is_hidden，含系统板块，带文章数）
   * @returns {Promise} - data: [{id, code, name, color, sortOrder, isSystem, isHidden, articleCount}]
   */
  getCategories: () => axiosInstance.get('/api/forum/categories'),

  /**
   * 热门标签（is_hot 优先 + use_count 倒序）
   * @param {number} [limit=20]
   * @returns {Promise} - data: [{id, name, useCount}]
   */
  getHotTags: (limit = 20) => axiosInstance.get('/api/forum/tags/hot', { params: { limit } }),

  /** 社区统计 {articleCount, viewCount, tagCount}（实时聚合） */
  getStats: () => axiosInstance.get('/api/forum/stats'),

  /**
   * 前台配置（只含 Banner 三项 + defaultSort + searchPlaceholder；打赏预留键不下发）
   * @returns {Promise} - data: {bannerTitle, bannerSubtitle, bannerImage, defaultSort, searchPlaceholder}
   */
  getConfig: () => axiosInstance.get('/api/forum/config'),

  /**
   * 公开文章列表（只含已发布；置顶帖在任意排序档中都恒排最前）
   * @param {{page?: number, pageSize?: number, category?: string, sort?: string, q?: string, tag?: string, authorId?: number}} params
   *   category: 缺省或 'home' = 全部；'recommend' = 置顶∪加精聚合
   *   sort: latest | views | comments
   *   authorId: 按作者筛选（个人主页「TA 的帖子」；只含已发布帖子）
   * @returns {Promise} - data: {items, page, pageSize, totalPages, total, hasNext, hasPrev}
   */
  getArticles: (params = {}) => axiosInstance.get('/api/forum/articles', { params }),

  /**
   * 文章详情（含 Markdown 源码、作者卡、当前用户 liked/favorited 态）
   * 注意：浏览量**不在**这里计数，前端挂载后要另调 addView。
   * 未公开文章对非作者非管理员返回 404。
   * @param {number} articleId
   * @returns {Promise} - data: 列表项字段 + {content, contentType, liked, favorited, reviewNote, thumbUrl}
   */
  getArticle: (articleId) => axiosInstance.get(`/api/forum/articles/${articleId}`),

  /**
   * 评论列表（顶层评论分页；每条顶层评论内嵌**第一页 10 条**回复）。
   * 顶层节点额外带 replyTotal / replyPage / replyHasMore，供「查看10条更多评论」
   * 「查看剩余N条评论」文案与按页追加（FLPR-40）。
   * @param {number} articleId
   * @param {{page?: number, pageSize?: number}} [params]
   * @returns {Promise} - data: {items: [评论树], page, pageSize, total, ...}
   */
  getComments: (articleId, params = {}) =>
    axiosInstance.get(`/api/forum/articles/${articleId}/comments`, { params }),

  /**
   * 某条顶层评论下的回复分页（FLPR-40）。默认 pageSize=10，正序。
   * @param {number} articleId
   * @param {number} commentId - 顶层评论 id（rootId）
   * @param {{page?: number, pageSize?: number, commentId?: number}} [params]
   *   commentId 可选：传目标回复 id 时后端返回**其所在页**（用于高亮/回复前置加载）
   * @returns {Promise} - data: {items: [回复节点], page, pageSize, total, totalPages, hasNext}
   */
  getCommentReplies: (articleId, commentId, params = {}) =>
    axiosInstance.get(`/api/forum/articles/${articleId}/comments/${commentId}/replies`, { params }),

  /**
   * 单条评论详情（站内信直达评论详情页使用；顶层评论 id 与回复 id 都可传入）。
   * 匿名可读；评论已删除 / 所属文章不可见时后端 404（silent 交由页面展示明确空态）。
   * @param {number} commentId
   * @returns {Promise} - data: {
   *   comment: 主评论节点,
   *   rootComment: 所属顶层评论节点（主评论本身是回复时才有，否则 null）,
   *   replies: [该顶层评论下的第一页 10 条回复（正序）],
   *   replyTotal: number, replyPage: number, replyHasMore: boolean,
   *   article: {id, title, status, publishTime, author}
   * }
   *   节点字段与 getComments 一致：{id, articleId, content, parentId, replyToUserId,
   *   replyToName, likeCount, liked, status, author, createTime}
   */
  getCommentDetail: (commentId) =>
    axiosInstance.get(`/api/forum/comments/${commentId}`, { silent: true }),

  /** 作者其他已发布文章（最多 5 条，不含当前文章） */
  getAuthorPosts: (articleId) =>
    axiosInstance.get(`/api/forum/articles/${articleId}/author-posts`),

  /**
   * 浏览量 +1（需登录；重复刷新重复计数为已接受行为，去重属第二阶段）
   * @param {number} articleId
   */
  addView: (articleId) => axiosInstance.post(`/api/forum/articles/${articleId}/view`),

  /* ── 登录用户 ── */

  /**
   * 发布文章（先审后发，返回的 status 恒为 0 待审核）
   * @param {{categoryId: number, title: string, content: string, coverUrl?: string, tags?: string[]}} payload
   * @returns {Promise} - data: {id, status}
   */
  createArticle: (payload) => axiosInstance.post('/api/forum/articles', payload),

  /**
   * 编辑回填（**仅作者本人**；越权/不存在一律 404；管理员下架的帖子返回 400）
   * @param {number} articleId
   */
  getArticleForEdit: (articleId) =>
    axiosInstance.get(`/api/forum/articles/${articleId}/edit`),

  /**
   * 作者编辑重提（**仅作者本人**）：状态一律回到 0 待审核，须管理员重新审核。
   * 浏览 / 点赞 / 收藏 / 评论全部保留。
   * @param {number} articleId
   * @param {{categoryId: number, title: string, content: string, coverUrl?: string, tags?: string[]}} payload
   */
  updateArticle: (articleId, payload) =>
    axiosInstance.put(`/api/forum/articles/${articleId}`, payload),

  /**
   * 作者自删（软删：status=4 回收站，数据保留可恢复）
   * @param {number} articleId
   */
  deleteArticle: (articleId) => axiosInstance.delete(`/api/forum/articles/${articleId}`),

  /**
   * 作者从回收站恢复文章（回到删除前状态，不重审）
   * @param {number} articleId
   */
  restoreArticle: (articleId) => axiosInstance.post(`/api/forum/articles/${articleId}/restore`),

  /**
   * 作者在回收站内彻底删除文章（物理删，不可恢复）
   * @param {number} articleId
   */
  purgeArticle: (articleId) => axiosInstance.delete(`/api/forum/articles/${articleId}/purge`),

  /**
   * 作者自删评论（物理删，连带清掉回复与评论点赞）
   * @param {number} commentId
   * @returns {Promise} - data: {commentCount}
   */
  deleteComment: (commentId) => axiosInstance.delete(`/api/forum/comments/${commentId}`),

  /**
   * 我的文章（各状态；含 reviewNote / removeBy / resubmitCount）
   * @param {{page?: number, pageSize?: number, status?: number}} [params]
   */
  getMyArticles: (params = {}) => axiosInstance.get('/api/forum/my/articles', { params }),

  /** 侧边栏用户卡 {postCount, likeCount, followerCount}（followerCount 第一阶段恒 0） */
  getMyStats: () => axiosInstance.get('/api/forum/my/stats'),

  /**
   * 我的头衔管理页：等级进度 + 全部授予记录（含撤销历史，生效在前）。
   * @returns {Promise} - data: {exp:{exp,level,levelName,updateTime}, titles:[...]}
   */
  getMyTitles: () => axiosInstance.get('/api/forum/my/titles'),

  /**
   * 自助佩戴 / 隐藏自己拥有的头衔（只改 displayed，不碰授予留痕）。
   * @param {string} titleCode
   * @param {number} displayed - 1 展示 / 0 隐藏
   */
  setTitleDisplay: (titleCode, displayed) =>
    axiosInstance.put(`/api/forum/my/titles/${titleCode}/display`, { displayed }),

  /**
   * 指定用户的公开论坛数据（作者卡 / 个人主页头部用；匿名可调，不下发任何私有字段）。
   * 与 getMyStats 同一后端实现，口径保证一致；返回多一项 createTime（注册时间）。
   * 用户不存在或已注销时后端 404，silent 交给页面展示「该用户不存在或已注销」空态。
   * @param {number} userId
   */
  getUserStats: (userId) =>
    axiosInstance.get(`/api/forum/users/${userId}/stats`, { silent: true }),

  /**
   * 指定用户的公开评论（个人主页「TA 的评论」，匿名可调，按时间倒序分页）。
   * 只含已发布文章下的正常评论（顶层 + 回复）；每条为
   * {articleId, articleTitle, commentId, content, createTime}，content 是纯文本摘要。
   * @param {number} userId
   * @param {{page?: number, pageSize?: number}} [params]
   * @returns {Promise} - data: {items, page, pageSize, totalPages, total, hasNext, hasPrev}
   */
  getUserComments: (userId, params = {}) =>
    axiosInstance.get(`/api/forum/users/${userId}/comments`, { params, silent: true }),

  /**
   * 文章点赞切换（幂等）
   * @returns {Promise} - data: {liked, likeCount}
   */
  toggleLike: (articleId) => axiosInstance.post(`/api/forum/articles/${articleId}/like`),

  /**
   * 文章收藏切换（幂等）
   * @returns {Promise} - data: {favorited, favoriteCount}
   */
  toggleFavorite: (articleId) => axiosInstance.post(`/api/forum/articles/${articleId}/favorite`),

  /**
   * 发表评论 / 发表回复
   * @param {number} articleId
   * @param {{content: string, parentId?: number, replyToUserId?: number}} payload
   *   省略 parentId = 顶层评论；传 parentId = 回复（只指向顶层评论）
   * @returns {Promise} - data: 新评论（含 author / likeCount / liked=false）
   */
  createComment: (articleId, payload) =>
    axiosInstance.post(`/api/forum/articles/${articleId}/comments`, payload),

  /**
   * 评论点赞切换（顶层评论与回复通用）
   * @returns {Promise} - data: {liked, likeCount}
   */
  toggleCommentLike: (commentId) => axiosInstance.post(`/api/forum/comments/${commentId}/like`),

  /**
   * 上传图片（封面 / 正文内嵌图共用；落盘 uploads/forum/YYYYMM/）
   *
   * ⚠️ **必须显式声明 multipart/form-data**（AGENTS.md §3 铁律）：
   * axiosInstance 的实例级默认头是 `Content-Type: application/json`，而 axios 的
   * transformRequest 看到"JSON 内容类型 + FormData"会把 FormData **序列化成 JSON**，
   * 后端拿不到 `file` 字段 → `422 Field required`。
   * 显式给 multipart 后 axios 交给浏览器自行补 boundary（与后台
   * admin-frontend/src/api/forum.ts 的 uploadImage 同一套写法）。
   *
   * @param {File} file
   * @returns {Promise} - data: {url}
   */
  uploadImage: (file) => {
    const fd = new FormData();
    fd.append('file', file);
    return axiosInstance.post('/api/forum/upload/image', fd, {
      timeout: 30000,
      headers: { 'Content-Type': 'multipart/form-data' }
    });
  }
};

// 站内信 API（PRD §7.1）
export const messagesAPI = {
  /** 未读计数（含定向未读 + 广播未点击）；config.silent 用于降级轮询时抑制全局报错弹窗 */
  getUnreadCount: (config = {}) => axiosInstance.get('/api/messages/unread-count', config),

  /**
   * 站内信实时推送（SSE）：GET /api/messages/stream。
   * 与 /api/kb/chat 并列的全项目第二个包络例外（不返回 {code,message,data}）。
   * 浏览器 EventSource 不能自定义请求头，故 token 走 query 参数（后端专用鉴权依赖）；
   * 建连首帧必带服务端未读数，重连后以服务端为准。
   * @param {{onUnread: Function, onRefresh: Function, onOpen?: Function, onClosed?: Function, onError?: Function}} handlers
   * @returns {EventSource} 调用方负责在合适时机 close()
   */
  createMessageStream: ({ onUnread, onRefresh, onOpen, onClosed, onError }) => {
    const token = getToken();
    if (!token) throw new Error('未登录');
    const url = `${McConfig.baseApiURL}/api/messages/stream?token=${encodeURIComponent(token)}`;
    const source = new EventSource(url);
    const parse = (e, fallback) => {
      try { return JSON.parse(e.data); } catch { return fallback; }
    };
    source.onopen = () => onOpen?.();
    source.addEventListener('unread', (e) => {
      const data = parse(e, {});
      if (typeof data.count === 'number') onUnread?.(data.count);
    });
    source.addEventListener('refresh', () => onRefresh?.());
    source.addEventListener('closed', (e) => {
      // 连接数超上限被挤掉：立即停掉本连接，避免 EventSource 自动重连抖动
      const data = parse(e, {});
      source.close();
      onClosed?.(data.reason);
    });
    source.onerror = () => {
      // 不在这里无条件重连：EventSource 原生自动重连由浏览器进行，
      // 调用方按连续失败次数决定何时 close() 并降级轮询，杜绝无限重试风暴
      onError?.();
    };
    return source;
  },

  /** 回复我的列表 */
  getReplies: (page = 1, pageSize = 10) =>
    axiosInstance.get('/api/messages/replies', { params: { page, pageSize } }),

  /** 收到点赞列表（文章/评论被点赞后定向通知作者） */
  getLikes: (page = 1, pageSize = 10) =>
    axiosInstance.get('/api/messages/likes', { params: { page, pageSize } }),

  /** 系统通知列表（广播公告 + 定向审核通知） */
  getSystem: (page = 1, pageSize = 10) =>
    axiosInstance.get('/api/messages/system', { params: { page, pageSize } }),

  /** 标记单条已读 */
  markRead: (messageId) =>
    axiosInstance.post(`/api/messages/${messageId}/read`),

  /** 批量标记已读 */
  markAllRead: (msgType) =>
    axiosInstance.post('/api/messages/read-all', null, { params: msgType ? { msg_type: msgType } : {} }),

  /** 删除定向消息 */
  deleteMessage: (messageId) =>
    axiosInstance.delete(`/api/messages/${messageId}`),
};

// 资源中心 API（前台只读 + 下载跳转计数口径说明）
// 契约参照 backend/app/resource_center.py（模块只声明 prefix="/resources"，
// /api 由 main.py 全局挂载；下载端点 /download/asset/{id} 不挂 /api，是地址栏直达的 302 跳转）。
// 管理端接口在 admin-frontend/src/api/resourceCenter.ts 同步维护。
export const resourcesAPI = {
  /**
   * 资源列表（只含已发布）
   * @param {{q?: string, type?: string, platform?: string|Array, game_version?: string|Array,
   *   side?: string, channel?: string, tag?: string|Array, sort?: string,
   *   page?: number, pageSize?: number}} params
   *   sort: updated_desc | name_asc | downloads_desc
   * @returns {Promise} - data: {items, page, pageSize, totalPages, total, hasNext, hasPrev}
   *   items: [{id, slug, name, resourceType, summary, iconUrl, coverUrl, side, featured,
   *            downloadCount, platforms[], gameVersions[], tags[], updateTime}]
   */
  getResources: (params = {}) => axiosInstance.get('/api/resources', { params }),

  /**
   * 筛选项字典（enabled 项按 type 分组；筛选栏与后台下拉共用一个来源）
   * @returns {Promise} - data: {resource_type: [{key,label}], platform: [], game_version: [],
   *   side: [], release_channel: [], tag: []}
   */
  getFilters: () => axiosInstance.get('/api/resources/filters', { silent: true }),

  /**
   * 资源详情（只含已发布；未公开/已删 404）
   * @param {string} slug
   * @returns {Promise} - data: 列表字段 + {descriptionMd, githubRepoUrl, issuesUrl, docsUrl,
   *   customLinks: [{label, url}]（自定义外链，信息栏展示）,
   *   versions: [{id, version, releaseTag, channel, publishedAt, gameVersions[], platforms[],
   *              side, isLatestStable, changelogMd, assets: [{id, filename, purpose, isPrimary}]}],
   *   downloadCount, downloadCountNote}
   *   ⚠️ 下载入口一律指向 `/download/asset/{assetId}`（本站跳转端点），
   *   不得直接用资产 url 发 <a href>——计数与白名单都在端点上。
   */
  getResource: (slug) => axiosInstance.get(`/api/resources/${encodeURIComponent(slug)}`, { silent: true })
};

// 官网商城 API（前台；契约参照 backend/app/shop.py）
// axiosInstance 已解包 {code,message,data} 包络，这里拿到的都是裸 data，组件不再判 code。
// 支付跳转由前端用后端返回的 payForm 组隐藏表单提交，不走 axios。
export const shopAPI = {
  /**
   * 上架商品列表（公开）
   * @returns {Promise} - data: [{id, name, category, description, price, priceCents,
   *   isPublished, sortOrder, createTime, updateTime, availableCount, inStock, lowStock}]
   */
  getProducts: () => axiosInstance.get('/api/shop/products'),

  /**
   * 商品详情（公开；未上架/不存在 404）
   * @param {number|string} id
   * @returns {Promise} - data: 同列表项
   */
  getProduct: (id) => axiosInstance.get(`/api/shop/products/${id}`),

  /**
   * 创建订单（需登录；401 由 axiosInstance 全局处理）
   * @param {{productId: number, payType?: string}} payload
   * @returns {Promise} - data: {order: Order, payForm: {action, method:'POST', fields: Record<string,string>}}
   */
  createOrder: ({ productId, payType }) =>
    axiosInstance.post('/api/shop/orders', { productId, payType }),

  /**
   * 我的订单列表（需登录）
   * @returns {Promise} - data: [Order]
   */
  getOrders: () => axiosInstance.get('/api/shop/orders'),

  /**
   * 订单详情（需登录，仅本人；非本人 404）
   * @param {string} outTradeNo
   * @returns {Promise} - data: Order（cdkCode 仅 delivered 时存在）
   */
  getOrder: (outTradeNo) =>
    axiosInstance.get(`/api/shop/orders/${encodeURIComponent(outTradeNo)}`),

  /**
   * 待支付订单重新发起支付（需登录且仅本人）
   * @param {string} outTradeNo
   * @returns {Promise} - data: {order: Order, payForm: {action, method, fields}}
   */
  repayOrder: (outTradeNo) =>
    axiosInstance.post(`/api/shop/orders/${encodeURIComponent(outTradeNo)}/repay`),
};

// 导出所有API
export default {
  auth: authAPI,
  serverConfig: serverConfigAPI,
  serverMonitor: serverMonitorAPI,
  factionBeta: factionBetaAPI,
  staff: staffAPI,
  chat: chatAPI,
  forum: forumAPI,
  messages: messagesAPI,
  resources: resourcesAPI,
  shop: shopAPI,
};