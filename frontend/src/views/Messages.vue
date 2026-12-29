<template>
  <Transition name="messages">
    <div v-if="visible" class="messages-popup" @click.self="close">
      <Transition name="msg-detail">
        <div v-if="detailVisible" class="msg-detail-overlay" @click.self="detailVisible = false">
          <div class="msg-detail-card">
            <div class="msg-detail-header">
              <div class="msg-detail-icon">
                <i :class="getIcon({ type: detailMsg.type })"></i>
              </div>
              <div class="msg-detail-meta">
                <div class="msg-detail-title">{{ detailMsg.title }}</div>
                <div class="msg-detail-tags">
                  <span class="msg-detail-tag" :class="'tag-' + detailMsg.type">
                    {{ typeLabel({ type: detailMsg.type }) }}
                  </span>
                  <span class="msg-detail-time">{{ formatDate(detailMsg.createdAt) }}</span>
                </div>
              </div>
              <button class="close-btn" @click="detailVisible = false">×</button>
            </div>

            <div class="msg-detail-body">
              <div class="msg-detail-body-title">{{ detailMsg.title }}</div>
              <div v-if="renderMarkdownContent" class="msg-detail-body-content" v-html="renderedContent"></div>
              <div v-else class="msg-detail-body-content">{{ detailMsg.content }}</div>
            </div>

            <div class="msg-detail-footer">
              <button class="msg-detail-close-btn" @click="detailVisible = false">关闭</button>
            </div>
          </div>
        </div>
      </Transition>

      <div class="messages-card">
        <div class="messages-header">
          <div class="messages-heading">
            <div class="messages-heading-icon">
              <i class="fa-regular fa-comment-dots"></i>
            </div>
            <div class="messages-heading-text">
              <h2 class="messages-title">消息中心</h2>
              <p class="messages-subtitle">{{ unreadSubtitle }}</p>
            </div>
          </div>
          <button class="close-btn" @click="close">×</button>
        </div>

        <div class="tabs">
          <button
            v-for="tab in tabs"
            :key="tab.key"
            :class="['tab-btn', { active: activeTab === tab.key }]"
            @click="switchTab(tab.key)"
          >
            {{ tab.label }}<span v-if="tab.unread > 0" class="tab-unread">（{{ tab.unread }}）</span>
          </button>
        </div>

        <div class="sub-tabs">
          <button
            v-for="sub in readTabs"
            :key="sub.key"
            :class="['sub-tab-btn', { active: readFilter === sub.key }]"
            @click="readFilter = sub.key"
          >
            {{ sub.label }}
          </button>
        </div>

        <div class="message-list">
          <div v-if="loading" class="loading">加载中…</div>
          <div v-else-if="filteredItems.length === 0" class="empty">
            <div class="empty-icon"><i class="fa-regular fa-bell-slash"></i></div>
            <div>暂无消息</div>
          </div>
          <div
            v-for="msg in filteredItems"
            :key="msg.id"
            :class="['message-item', { unread: !msg.isRead, deleted: msg.isUserDeleted }]"
            @click="handleClick(msg)"
          >
            <div class="msg-icon">
              <i :class="getIcon(msg)"></i>
            </div>
            <div class="msg-body">
              <div class="msg-title">
                <span class="msg-type-tag" :class="'tag-' + msg.type">{{ typeLabel(msg) }}</span>
                <span class="msg-title-text">{{ msg.title }}</span>
              </div>
              <div class="msg-content">{{ msg.content || msg.replyContent || '' }}</div>
              <div v-if="msg.type === 'reply' && msg.repliedCommentContent" class="msg-quote">
                {{ msg.repliedCommentContent }}
              </div>
              <div class="msg-meta">{{ formatDate(msg.createdAt) }}</div>
            </div>
            <button
              v-if="canDelete(msg)"
              class="msg-delete"
              title="删除"
              @click.stop="handleDelete(msg)"
            >
              <i class="fa-solid fa-trash-can"></i>
            </button>
          </div>
        </div>

        <div class="pagination" v-if="totalPages > 1">
          <button :disabled="page <= 1" @click="page--; load()">上一页</button>
          <span>{{ page }} / {{ totalPages }}</span>
          <button :disabled="page >= totalPages" @click="page++; load()">下一页</button>
        </div>

        <div v-if="hasUnread" class="footer">
          <button class="btn-primary btn-block" @click="handleMarkAllRead">全部已读</button>
        </div>
      </div>
    </div>
  </Transition>
</template>

<script>
import { reactive, computed, ref, watch } from "vue";
import { messagesAPI } from "../api/api.js";
import { authState } from "../utils/auth.js";
import { goLogin } from "../utils/forumToast.js";
import { parseIso } from "../utils/forumFormat.js";

const TYPE_LABELS = {
  reply: "回复我的",
  like: "收到点赞",
  system_announcement: "系统公告",
  activity_announcement: "活动公告",
  article_review: "文章审核通知",
  beta_review: "阵营内测审核通知",
};

export default {
  name: "MessagesPopup",
  props: {
    visible: {
      type: Boolean,
      default: false,
    },
    /** NavBar 的 SSE 推送未读数：弹层副标题与铃铛角标同源，避免弹层重复建连 */
    streamUnread: {
      type: Number,
      default: null,
    },
    /** NavBar 收到 SSE refresh 后的递增信号：弹层打开时重拉当前 Tab 列表 */
    refreshSignal: {
      type: Number,
      default: 0,
    },
  },
  emits: ["update:visible", "read-change"],
  setup(props, { emit }) {
    const activeTab = ref("reply");
    const readFilter = ref("all");
    const loading = ref(false);
    const items = ref([]);
    const page = ref(1);
    const pageSize = ref(10);
    const total = ref(0);
    const totalPages = ref(0);
    const unreadCount = ref(0);

    const tabStates = reactive({
      reply: 0,
      like: 0,
      system: 0,
    });

    const tabs = computed(() => [
      { key: "reply", label: "回复我的", unread: tabStates.reply },
      { key: "like", label: "收到点赞", unread: tabStates.like },
      { key: "system", label: "系统通知", unread: tabStates.system },
    ]);

    const readTabs = [
      { key: "all", label: "全部" },
      { key: "unread", label: "未读" },
      { key: "read", label: "已读" },
    ];

    const filteredItems = computed(() => {
      if (readFilter.value === "unread") return items.value.filter((item) => !item.isRead);
      if (readFilter.value === "read") return items.value.filter((item) => item.isRead);
      return items.value;
    });

    const hasUnread = computed(() => filteredItems.value.some((item) => !item.isRead));

    // 弹窗头部副标题：全局未读数（与导航栏角标同源，loadUnreadCount 刷新）
    const unreadSubtitle = computed(() =>
      unreadCount.value > 0
        ? `当前有 ${unreadCount.value} 条未读消息`
        : "当前无未读消息"
    );

    const detailVisible = ref(false);
    const detailMsg = reactive({
      type: "",
      category: "",
      title: "",
      content: "",
      createdAt: "",
    });
    const renderMarkdownContent = ref(null);
    const renderedContent = computed(() => renderMarkdownContent.value?.(detailMsg.content));

    function typeLabel(msg) {
      return TYPE_LABELS[msg.type] || msg.type;
    }

    function getIcon(msg) {
      const map = {
        reply: "fa-regular fa-comment",
        like: "fa-regular fa-heart",
        system_announcement: "fa-solid fa-bullhorn",
        activity_announcement: "fa-solid fa-calendar-alt",
        article_review: "fa-solid fa-file-lines",
        beta_review: "fa-solid fa-flag",
      };
      return map[msg.type] || "fa-regular fa-bell";
    }

    function formatDate(iso) {
      if (!iso) return "";
      const d = parseIso(iso);
      if (!d) return iso;
      const pad = (n) => String(n).padStart(2, "0");
      return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
    }

    function canDelete(msg) {
      return !msg.isBroadcast && !msg.isUserDeleted;
    }

    function countUnread(list = []) {
      return list.filter((item) => !item.isRead).length;
    }

    async function load() {
      if (!authState.token) {
        window.location.href = `/login?redirect=${encodeURIComponent(window.location.href)}`;
        return;
      }
      loading.value = true;
      try {
        let res;
        if (activeTab.value === "reply") {
          res = await messagesAPI.getReplies(page.value, pageSize.value);
        } else if (activeTab.value === "like") {
          res = await messagesAPI.getLikes(page.value, pageSize.value);
        } else {
          res = await messagesAPI.getSystem(page.value, pageSize.value);
        }
        items.value = res.items || [];
        total.value = res.total || 0;
        totalPages.value = res.totalPages || 0;
        tabStates[activeTab.value] = countUnread(items.value);
      } catch (e) {
        // ignore
      } finally {
        loading.value = false;
      }
    }

    async function loadUnreadCount() {
      if (!authState.token) return;
      try {
        const res = await messagesAPI.getUnreadCount({ silent: true });
        const count = res.count || 0;
        // SSE 在线时以推送值为准，避免并发拉取的旧响应把角标/副标题打回旧值
        if (typeof props.streamUnread !== "number") unreadCount.value = count;
        emit("read-change", count);
      } catch (e) {
        // ignore
      }
    }

    async function loadAllTabUnread() {
      if (!authState.token) return;
      try {
        const [replyRes, likeRes, systemRes] = await Promise.all([
          messagesAPI.getReplies(1, 100),
          messagesAPI.getLikes(1, 100),
          messagesAPI.getSystem(1, 100),
        ]);
        tabStates.reply = countUnread(replyRes.items || []);
        tabStates.like = countUnread(likeRes.items || []);
        tabStates.system = countUnread(systemRes.items || []);
      } catch (e) {
        // ignore
      }
    }

    function switchTab(key) {
      activeTab.value = key;
      readFilter.value = "all";
      page.value = 1;
      load();
    }

    function close() {
      emit("update:visible", false);
    }

    function handleClick(msg) {
      if (msg.isUserDeleted) return;
      if (msg.isBroadcast || msg.type === "article_review" || msg.type === "beta_review") {
        messagesAPI.markRead(msg.id).catch(() => {});
        loadUnreadCount();
        detailMsg.type = msg.type || "";
        detailMsg.category = msg.category || "";
        detailMsg.title = msg.title || "";
        detailMsg.content = msg.content || "";
        detailMsg.createdAt = msg.createdAt || "";
        detailVisible.value = true;
        if (!renderMarkdownContent.value) {
          import("../utils/markdown.js")
            .then((md) => { renderMarkdownContent.value = md.renderMarkdownContent; })
            .catch((err) => console.warn("消息格式化模块加载失败，已显示纯文本", err));
        }
        return;
      }
      // reply / 评论点赞：直达单条评论详情页，不依赖文章页评论区的分页与 DOM 定位
      // （FLPR-30；文章点赞 relatedCommentId 为空，仍回文章页）
      if (
        (msg.type === "reply" || msg.type === "like") &&
        msg.relatedCommentId
      ) {
        window.location.href = `/forum/comment/${msg.relatedCommentId}`;
      } else if (msg.type === "article_review" && msg.relatedArticleId) {
        window.location.href = `/forum/post/${msg.relatedArticleId}`;
      } else if (msg.type === "beta_review") {
        window.location.href = "/faction-beta";
      } else if (
        (msg.type === "reply" || msg.type === "like") &&
        msg.relatedArticleId
      ) {
        // 兜底：历史消息缺 relatedCommentId 时仍能回到文章页
        window.location.href = `/forum/post/${msg.relatedArticleId}`;
      }
      messagesAPI.markRead(msg.id).catch(() => {});
      loadUnreadCount();
    }

    function handleDelete(msg) {
      if (!confirm("确定删除该条消息吗？")) return;
      messagesAPI
        .deleteMessage(msg.id)
        .then(() => {
          load();
          loadUnreadCount();
        })
        .catch(() => {});
    }

    async function handleMarkAllRead() {
      try {
        const msgType =
          activeTab.value === "system"
            ? "system"
            : activeTab.value === "reply"
              ? "reply"
              : activeTab.value === "like"
                ? "like"
                : null;
        await messagesAPI.markAllRead(msgType);
        load();
        loadUnreadCount();
      } catch (e) {
        // ignore
      }
    }

    watch(
      () => props.visible,
      (val) => {
        if (val) {
          loadUnreadCount();
          loadAllTabUnread();
          load();
          document.body.style.overflow = "hidden";
        } else {
          document.body.style.overflow = "";
        }
      }
    );

    watch(detailVisible, (val) => {
      if (!val) {
        load();
      }
    });

    // SSE 未读数 → 弹层副标题（与 NavBar 角标同源，重连后以服务端为准）
    watch(
      () => props.streamUnread,
      (val) => {
        if (typeof val === "number") unreadCount.value = val;
      }
    );

    // SSE refresh → 弹层打开时重拉当前 Tab（关闭时不发请求）
    watch(
      () => props.refreshSignal,
      (val) => {
        if (val > 0 && props.visible) load();
      }
    );

    return {
      activeTab,
      tabs,
      readFilter,
      readTabs,
      items,
      filteredItems,
      loading,
      page,
      pageSize,
      total,
      totalPages,
      hasUnread,
      unreadCount,
      unreadSubtitle,
      typeLabel,
      getIcon,
      formatDate,
      canDelete,
      switchTab,
      close,
      handleClick,
      handleDelete,
      handleMarkAllRead,
      detailVisible,
      detailMsg,
      renderMarkdownContent,
      renderedContent,
    };
  },
};
</script>

<style scoped>
.messages-popup {
  position: fixed;
  inset: 0;
  background: rgba(0, 0, 0, 0.45);
  display: flex;
  justify-content: center;
  align-items: center;
  z-index: 10001; /* 高于回顶及客服悬浮球 */
}
.messages-card {
  width: 640px;
  max-width: 94vw;
  max-height: 82vh;
  background: var(--surface);
  border-radius: 8px;
  box-shadow: 0 8px 24px rgba(0, 0, 0, 0.18);
  display: flex;
  flex-direction: column;
}
.messages-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 14px 18px;
  border-bottom: 1px solid var(--border-soft);
}
.messages-header h2 {
  margin: 0;
  font-size: 18px;
}
.messages-heading {
  display: flex;
  align-items: stretch;
  gap: 12px;
  min-width: 0;
}
.messages-heading-icon {
  width: 48px;
  min-height: 48px;
  border-radius: 12px;
  border: 1px solid var(--brand-tint-2);
  background: var(--brand-tint);
  color: var(--brand);
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 20px;
  flex-shrink: 0;
}
.messages-heading-text {
  display: flex;
  flex-direction: column;
  justify-content: center;
  gap: 2px;
  min-width: 0;
}
.messages-subtitle {
  margin: 0;
  font-size: 12px;
  line-height: 1.4;
  color: var(--text-3);
}
.close-btn {
  background: none;
  border: none;
  font-size: 24px;
  cursor: pointer;
  color: var(--text-2);
  line-height: 1;
}
.close-btn:hover {
  color: var(--text);
}
.tabs {
  display: flex;
  gap: 8px;
  padding: 10px 18px 0;
  border-bottom: 1px solid var(--border-soft);
}
.tab-btn {
  background: none;
  border: none;
  padding: 8px 12px;
  cursor: pointer;
  font-size: 14px;
  color: var(--text-2);
  position: relative;
}
.tab-btn.active {
  color: var(--brand);
  font-weight: bold;
}
.tab-unread {
  margin-left: 2px;
  color: var(--danger);
  font-size: 13px;
  font-weight: 500;
}
.sub-tabs {
  display: flex;
  gap: 6px;
  padding: 8px 18px 0;
}
.sub-tab-btn {
  background: none;
  border: none;
  padding: 4px 10px;
  cursor: pointer;
  font-size: 12px;
  color: var(--text-3);
  border-radius: 4px;
}
.sub-tab-btn.active {
  color: var(--brand);
  background: var(--brand-tint);
  font-weight: 500;
}
.message-list {
  flex: 1;
  overflow-y: auto;
  padding: 8px 0;
}
.message-item {
  display: flex;
  align-items: flex-start;
  gap: 12px;
  padding: 10px 18px;
  cursor: pointer;
  transition: background 0.2s;
}
.message-item:hover {
  background: var(--surface-hover);
}
.message-item.unread {
  background: var(--brand-tint);
}
.message-item.deleted {
  opacity: 0.5;
  pointer-events: none;
}
.msg-icon {
  width: 32px;
  height: 32px;
  display: flex;
  align-items: center;
  justify-content: center;
  border-radius: 50%;
  background: var(--brand-tint);
  color: var(--brand);
  font-size: 14px;
  flex-shrink: 0;
}
.msg-body {
  flex: 1;
  min-width: 0;
}
.msg-title {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 2px;
}
.msg-type-tag {
  font-size: 12px;
  padding: 2px 6px;
  border-radius: 4px;
  background: var(--surface-3);
  color: var(--text-2);
  flex-shrink: 0;
}
.tag-reply {
  background: var(--info-soft);
  color: var(--info);
}
.tag-like {
  background: var(--danger-soft);
  color: var(--danger-text);
}
.tag-system_announcement,
.tag-activity_announcement {
  background: var(--warn-soft);
  color: var(--warn);
}
.tag-article_review,
.tag-beta_review {
  background: var(--surface-3);
  color: var(--text-2);
}
.msg-title-text {
  font-weight: 500;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.msg-content {
  font-size: 13px;
  color: var(--text-2);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  margin-bottom: 2px;
}
.msg-meta {
  font-size: 12px;
  color: var(--text-3);
}
.msg-quote {
  font-size: 12px;
  color: var(--text-2);
  background: var(--surface);
  padding: 4px 8px;
  border-left: 3px solid var(--border-soft);
  margin-top: 4px;
  border-radius: 0 4px 4px 0;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.msg-delete {
  background: none;
  border: none;
  color: var(--text-3);
  cursor: pointer;
  padding: 4px;
  font-size: 14px;
}
.msg-delete:hover {
  color: var(--danger);
}
.loading,
.empty {
  text-align: center;
  padding: 32px;
  color: var(--text-3);
}
.empty-icon {
  font-size: 38px;
  color: var(--text-3);
  margin-bottom: 8px;
}
.pagination {
  display: flex;
  justify-content: center;
  align-items: center;
  gap: 12px;
  padding: 10px 18px;
}
.pagination button {
  padding: 6px 12px;
  border: 1px solid var(--border-soft);
  background: var(--surface);
  border-radius: 4px;
  cursor: pointer;
}
.pagination button:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}
.footer {
  padding: 10px 18px 14px;
  border-top: 1px solid var(--border-soft);
}
.btn-block {
  width: 100%;
  padding: 10px;
  border: none;
  border-radius: 4px;
  background: var(--brand);
  color: var(--text-on-brand);
  font-size: 14px;
  cursor: pointer;
}
.btn-block:hover {
  background: var(--brand-hover);
}

.msg-detail-overlay {
  position: fixed;
  inset: 0;
  background: rgba(0, 0, 0, 0.45);
  display: flex;
  justify-content: center;
  align-items: center;
  z-index: 1300;
}
.msg-detail-card {
  width: 520px;
  max-width: 94vw;
  max-height: 78vh;
  background: var(--surface);
  border-radius: 10px;
  box-shadow: 0 8px 24px rgba(0, 0, 0, 0.18);
  display: flex;
  flex-direction: column;
  overflow: hidden;
}
.msg-detail-header {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 14px 18px;
  border-bottom: 1px solid var(--border-soft);
}
.msg-detail-icon {
  width: 36px;
  height: 36px;
  border-radius: 50%;
  background: #1e3a8a;
  color: white;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 16px;
  flex-shrink: 0;
}
.msg-detail-meta {
  flex: 1;
  min-width: 0;
}
.msg-detail-title {
  font-size: 15px;
  font-weight: 600;
  color: var(--text);
  line-height: 1.4;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.msg-detail-tags {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-top: 4px;
}
.msg-detail-tag {
  display: inline-block;
  padding: 1px 8px;
  border-radius: 4px;
  background: var(--warn-soft);
  color: var(--warn);
  font-size: 12px;
  line-height: 1.6;
}
.msg-detail-time {
  font-size: 12px;
  color: var(--text-3);
}
.close-btn {
  background: none;
  border: none;
  font-size: 20px;
  cursor: pointer;
  color: var(--text-3);
  line-height: 1;
  padding: 4px;
}
.close-btn:hover {
  color: var(--text-2);
}
.msg-detail-body {
  padding: 18px;
  overflow-y: auto;
  line-height: 1.7;
  color: var(--text-2);
}
.msg-detail-body-title {
  font-size: 16px;
  font-weight: 700;
  color: var(--text);
  margin-bottom: 10px;
  line-height: 1.4;
}
.msg-detail-body-content {
  overflow-wrap: anywhere;
  font-size: 14px;
  color: var(--text-2);
}
.msg-detail-body-content :deep(p) {
  margin: 0 0 10px;
}
.msg-detail-body-content :deep(pre) {
  background: var(--code-bg);
  padding: 10px;
  border-radius: 6px;
  overflow-x: auto;
}
.msg-detail-body-content :deep(code) {
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
  font-size: 13px;
}
.msg-detail-body-content :deep(ul),
.msg-detail-body-content :deep(ol) {
  padding-left: 20px;
  margin: 0 0 10px;
}
.msg-detail-body-content :deep(blockquote) {
  margin: 0 0 10px;
  padding: 8px 12px;
  border-left: 4px solid var(--border-soft);
  color: var(--text-2);
  background: var(--surface);
}
.msg-detail-body-content :deep(a) {
  color: var(--info);
  text-decoration: none;
}
.msg-detail-body-content :deep(a:hover) {
  text-decoration: underline;
}
.msg-detail-body-content :deep(img) {
  max-width: 100%;
  height: auto;
  border-radius: 4px;
}
.msg-detail-footer {
  display: flex;
  justify-content: flex-end;
  padding: 10px 18px 14px;
}
.msg-detail-close-btn {
  background: none;
  border: none;
  color: var(--text-2);
  font-size: 14px;
  cursor: pointer;
  padding: 6px 10px;
  border-radius: 4px;
}
.msg-detail-close-btn:hover {
  color: var(--text);
  background: var(--surface-2);
}

/* 主弹窗过渡 */
.messages-enter-active,
.messages-leave-active {
  transition: opacity 0.3s ease;
}
.messages-enter-from,
.messages-leave-to {
  opacity: 0;
}

.messages-enter-active .messages-card,
.messages-leave-active .messages-card {
  transition: transform 0.3s ease, opacity 0.3s ease;
}
.messages-enter-from .messages-card {
  transform: translateY(24px);
  opacity: 0;
}
.messages-leave-to .messages-card {
  transform: translateY(12px);
  opacity: 0;
}

/* 详情弹窗过渡 */
.msg-detail-enter-active,
.msg-detail-leave-active {
  transition: opacity 0.25s ease;
}
.msg-detail-enter-from,
.msg-detail-leave-to {
  opacity: 0;
}

.msg-detail-enter-active .msg-detail-card,
.msg-detail-leave-active .msg-detail-card {
  transition: transform 0.25s ease, opacity 0.25s ease;
}
.msg-detail-enter-from .msg-detail-card {
  transform: translateY(20px) scale(0.98);
  opacity: 0;
}
.msg-detail-leave-to .msg-detail-card {
  transform: translateY(10px) scale(0.98);
  opacity: 0;
}
</style>
