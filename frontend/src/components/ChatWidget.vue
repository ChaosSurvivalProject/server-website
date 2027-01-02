<template>
  <div v-if="backendEnabled" class="chat-widget">
    <!-- 手机上只把入口放进吸顶导航，面板仍在导航的滤镜和层叠上下文之外。 -->
    <Teleport v-if="isMobile" to="#mobile-chat-entry">
      <button type="button" class="chat-nav-button" aria-label="打开智能客服" aria-haspopup="dialog" @click="show">
        <i class="fa-solid fa-headset" aria-hidden="true"></i>
      </button>
    </Teleport>
    <button
      v-else
      class="chat-fab"
      type="button"
      :aria-label="open ? '关闭智能客服' : '打开智能客服'"
      @click="toggle"
    >
      <svg v-if="!open" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
        <path d="M21 11.5a8.38 8.38 0 0 1-.9 3.8 8.5 8.5 0 0 1-7.6 4.7 8.38 8.38 0 0 1-3.8-.9L3 21l1.9-5.7a8.38 8.38 0 0 1-.9-3.8 8.5 8.5 0 0 1 4.7-7.6 8.38 8.38 0 0 1 3.8-.9h.5a8.48 8.48 0 0 1 8 8v.5z" />
      </svg>
      <svg v-else width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
        <line x1="18" y1="6" x2="6" y2="18" /><line x1="6" y1="6" x2="18" y2="18" />
      </svg>
    </button>

    <!-- 客服面板 -->
    <section
      v-if="open"
      class="chat-panel"
      :class="{ 'chat-panel--fullscreen': fullscreen }"
      role="dialog"
      aria-label="智能客服"
    >
      <header class="chat-header">
        <div class="chat-header-text">
          <strong>{{ title }}</strong>
          <span class="chat-header-note">AI 生成内容，仅供参考</span>
        </div>
        <div class="chat-header-actions">
          <button
            class="chat-fs"
            type="button"
            :aria-label="fullscreen ? '退出全屏' : '全屏'"
            :title="fullscreen ? '退出全屏（Esc）' : '全屏'"
            @click="toggleFullscreen"
          >
            <!-- maximize：四角向外 = 全屏；minimize：四角向内 = 退出全屏 -->
            <svg v-if="!fullscreen" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
              <path d="M8 3H5a2 2 0 0 0-2 2v3m18 0V5a2 2 0 0 0-2-2h-3m0 18h3a2 2 0 0 0 2-2v-3M3 16v3a2 2 0 0 0 2 2h3" />
            </svg>
            <svg v-else width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
              <path d="M8 3v3a2 2 0 0 1-2 2H3m18 0h-3a2 2 0 0 1-2-2V3m0 18v-3a2 2 0 0 1 2-2h3M3 16h3a2 2 0 0 1 2 2v3" />
            </svg>
          </button>
          <button class="chat-close" type="button" aria-label="关闭" @click="close">
            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
              <line x1="18" y1="6" x2="6" y2="18" /><line x1="6" y1="6" x2="18" y2="18" />
            </svg>
          </button>
        </div>
      </header>

      <div ref="bodyEl" class="chat-body">
        <template v-for="(msg, mi) in messages" :key="mi">
          <!-- 用户消息 -->
          <div v-if="msg.role === 'user'" class="chat-msg chat-msg--user">
            <div class="chat-bubble chat-bubble--user">{{ msg.content }}</div>
          </div>

          <!-- AI 消息 -->
          <div v-else class="chat-msg chat-msg--ai">
            <!-- 思维链步骤流（P1 §4.1）：思考 → 执行 → 观察 时序呈现 -->
            <div v-if="msg.steps && msg.steps.length" class="chat-steps">
              <div
                v-for="(st, si) in msg.steps"
                :key="si"
                class="chat-step"
                :class="`chat-step--${st.kind}`"
              >
                <!-- 思考步骤：流式中展开、结束后折叠 -->
                <details v-if="st.kind === 'think'" class="chat-step-think" :open="msg.streaming && st.state === 'running' && si === msg.steps.length - 1">
                  <summary>
                    <span class="chat-step-badge">{{ stepBadge(st.kind) }}</span>
                    {{ st.state === 'running' ? '思考中…' : '思考' }}
                  </summary>
                  <pre>{{ st.text }}</pre>
                </details>

                <!-- 执行步骤：转圈 → 完成态 -->
                <template v-else-if="st.kind === 'act'">
                  <div class="chat-step-line">
                    <span v-if="st.state === 'running'" class="chat-tool-spin" aria-hidden="true"></span>
                    <span v-else class="chat-tool-ico">{{ st.state === 'ok' ? '✅' : '❌' }}</span>
                    <span class="chat-step-label">{{ st.state === 'running' ? st.label : doneText(st) }}</span>
                  </div>
                  <!-- 观察（工具结果摘要）紧跟在其执行的下面 -->
                  <div v-if="st.observe" class="chat-step-observe">{{ st.observe }}</div>
                </template>

                <!-- 过程叙述块（工具调用之间的非思考说明文字）：可见段落，
                     在时间线中按块呈现（参考主流 Agent UI 的分块叙述），
                     由前端在"工具开始执行"边界把气泡中已累积的叙述提升而来 -->
                <div v-else-if="st.kind === 'narrative'" class="chat-step-narrative">
                  <div class="chat-step-narrative-text">{{ st.text }}</div>
                </div>
              </div>
            </div>

            <div v-if="msg.sources && msg.sources.length" class="chat-sources">
              <span class="chat-sources-label">来源</span>
              <span
                v-for="s in msg.sources.slice(0, 3)"
                :key="s.id"
                class="chat-source-tag"
                :title="s.title"
              >{{ s.title }}</span>
            </div>

            <div class="chat-bubble chat-bubble--ai">
              <!-- 块级流式渲染：历史块同 key 复用，动画不重放（非 scoped 样式，见下方） -->
              <div class="chat-content" @click="handleContentClick">
                <span v-if="!splitMarkdownBlocks" class="chat-plain">{{ msg.raw }}</span>
                <div
                  v-for="(b, i) in msg.blocks"
                  :key="i"
                  class="chat-block"
                  v-html="b.html"
                ></div>
                <span v-if="msg.streaming" class="chat-caret" aria-hidden="true"></span>
              </div>

              <div v-if="msg.streaming && !msg.raw && !hasThinkStep(msg)" class="chat-typing" aria-label="正在输入">
                <span></span><span></span><span></span>
              </div>

              <div v-if="msg.error" class="chat-error">{{ msg.error }}</div>

              <div v-if="msg.fallback" class="chat-fallback">
                <a class="chat-fallback-btn" :href="qqLink" target="_blank" rel="noopener">
                  进 QQ 群咨询
                </a>
              </div>
            </div>
          </div>
        </template>
      </div>

      <!-- 首屏示例问题（未登录不展示：点了也发不出） -->
      <div v-if="loggedIn && !messages.length && faq.length" class="chat-faq">
        <button
          v-for="q in faq"
          :key="q"
          type="button"
          class="chat-faq-item"
          @click="askQuick(q)"
        >{{ q }}</button>
      </div>

      <!-- 未登录：登录引导替换输入区（仅登录用户可与客服对话，后端 /kb/chat 同步校验） -->
      <div v-if="!loggedIn" class="chat-login-gate">
        <p class="chat-login-text">登录后即可与 {{ title }} 对话</p>
        <router-link
          class="chat-login-btn"
          :to="{ path: '/login', query: { redirect: $route.fullPath } }"
          @click="close"
        >立即登录</router-link>
      </div>

      <form v-else class="chat-input" @submit.prevent="send">
        <textarea
          v-model="draft"
          rows="1"
          :placeholder="streaming ? '回答中…' : '输入你的问题…'"
          :disabled="streaming"
          @keydown="onKeydown"
        ></textarea>
        <button v-if="!streaming" type="submit" class="chat-send" :disabled="!draft.trim()">发送</button>
        <button v-else type="button" class="chat-send chat-send--stop" @click="stop">停止</button>
      </form>
    </section>
  </div>
</template>

<script>
// 悬浮智能客服（智能客服 P0，方案 §6）：
// - 流式打字机：80ms 节流 + 块级 keyed 渲染（splitMarkdownBlocks），历史块不重放动画
// - 思考过程折叠 / 来源标签 / QQ 群引导（fallback 帧）
// - 停止 = AbortController.abort()，已收内容保留
// - 全屏切换：头部按钮（桌面端常规面板 ↔ 全屏；移动端本就全屏故隐藏该按钮），Esc 退出
// 注意：v-html 注入节点缺 data-v 属性，涉及样式一律放下方非 scoped <style> 块；
// 代码块复制按钮走模板 @click 事件委托（mounted 里 addEventListener 挂不上，踩过）。
import { chatAPI } from "../api/api.js";
import { copyText } from "../utils/clipboard.js";
import { authState, clearAuth } from "../utils/auth.js";
import McConfig from "../config/mc-config.js";

const MAX_MESSAGES = 30;       // 消息列表上限，避免长会话 DOM 膨胀
const FLUSH_INTERVAL = 80;     // 流式渲染节流（少写 DOM，而非省 CPU）
const HISTORY_LIMIT = 6;       // 与后端 KB_MAX_HISTORY 默认值一致

/**
 * 未闭合 Markdown 补全（只影响文本尾部 → 只有最后一块会变，历史块永不回写）。
 * 补围栏 / 行内反引号 / 加粗 / 链接括号四种，跳变只可能发生在最后一块。
 */
function completeIncompleteMarkdown(raw) {
  let text = raw || "";
  const fences = (text.match(/```/g) || []).length;
  if (fences % 2 === 1) text += "\n```";            // 未闭合围栏 → 补闭合
  const outside = text.replace(/```[\s\S]*?(```|$)/g, "");
  if ((outside.match(/`/g) || []).length % 2 === 1) text += "`";   // 未闭合行内代码
  if ((outside.match(/\*\*/g) || []).length % 2 === 1) text += "**"; // 未闭合加粗
  if (/\[[^\]]*\]\([^)\s]*$/.test(text)) text += ")";               // 未闭合链接
  return text;
}

export default {
  name: "ChatWidget",
  data() {
    return {
      open: false,
      splitMarkdownBlocks: null,
      backendEnabled: true,   // /kb/info enabled=false 时不渲染（mounted 里决定）
      title: McConfig.chatWidget.title || "星驿助手",
      greeting: McConfig.chatWidget.greeting,
      faq: McConfig.chatWidget.faq,
      qqLink: McConfig.qqGroup.inviteLinkUrl || "#",
      messages: [],           // {role:'user',content} | {role:'assistant',raw,blocks,steps,sources,fallback,error,streaming,isGreeting}
                              // steps: 时序步骤流 [{kind:'think'|'act', text?, label?, name?, state?, observe?}]
      draft: "",
      streaming: false,
      fullscreen: false,      // 面板全屏（桌面端可切换；移动端始终全屏）
      isMobile: false,        // 移动端（≤768px）：面板恒全屏，需锁背景滚动
    };
  },
  async mounted() {
    // 移动端断点跟随（横竖屏切换 / 窗口缩放时同步），决定是否需要锁背景滚动
    this._mq = window.matchMedia("(max-width: 768px)");
    this.isMobile = this._mq.matches;
    this._onMqChange = (e) => { this.isMobile = e.matches; };
    if (this._mq.addEventListener) this._mq.addEventListener("change", this._onMqChange);
    else this._mq.addListener?.(this._onMqChange);

    // 后端总开关校验：enabled=false 时不渲染悬浮球（VITE 侧开关在 App.vue 控制）
    try {
      const info = await chatAPI.getInfo();
      this.backendEnabled = info?.enabled !== false;
      if (info?.title) this.title = info.title;
      if (info?.greeting) this.greeting = info.greeting;
      // 后端 faq 字段预留：非空时优先后端配置
      if (Array.isArray(info?.faq) && info.faq.length) this.faq = info.faq;
    } catch {
      // 探测失败（如后端未部署）：按本地配置渲染，点开后再报具体错误
    }
    // v-if 同时卸载导航入口和面板，不直接移除根节点。
    if (!this.backendEnabled) this.cleanup();
  },
  beforeUnmount() {
    this.cleanup();
  },
  watch: {
    // 全屏时监听 Esc 退出；非全屏/卸载时移除，避免悬挂监听
    fullscreen(on) {
      if (on) window.addEventListener("keydown", this._escHandler);
      else window.removeEventListener("keydown", this._escHandler);
    },
    // 移动端面板（恒全屏）或桌面全屏打开时锁住背景滚动，避免"聊天面板里滑动、背景跟着动"
    shouldLockScroll(on) {
      if (on) this.lockPageScroll();
      else this.unlockPageScroll();
    },
  },
  computed: {
    /** 登录态（authState 全局 reactive：登录/退出/401 清除即时联动输入区显隐） */
    loggedIn() {
      return !!authState.token;
    },
    /** 面板是否处于"覆盖全屏"状态：移动端恒 true，桌面端看 fullscreen */
    shouldLockScroll() {
      return this.open && (this.isMobile || this.fullscreen);
    },
  },
  methods: {
    cleanup() {
      // 组件卸载必须 abort + 清定时器 + 摘全局监听 + 解锁背景滚动
      this._controller?.abort?.();
      this._controller = null;
      if (this._flushTimer) {
        clearTimeout(this._flushTimer);
        this._flushTimer = null;
      }
      window.removeEventListener("keydown", this._escHandler);
      if (this._mq) {
        if (this._mq.removeEventListener) this._mq.removeEventListener("change", this._onMqChange);
        else this._mq.removeListener?.(this._onMqChange);
      }
      this.unlockPageScroll();
    },
    /**
     * 锁背景滚动：移动端/全屏面板是"伪模态"，body 用 position:fixed 兜底
     * （iOS Safari 单靠 overflow:hidden 仍可能滚动），并记录 scrollY 关闭后还原。
     * 用 class + CSS 变量而非直接改 cssText，避免和 Modal.vue 等其它锁滚动方互相覆盖。
     */
    lockPageScroll() {
      if (this._scrollLocked) return;
      this._scrollLockY = window.pageYOffset || document.documentElement.scrollTop || 0;
      document.body.style.setProperty("--chat-scroll-lock-top", `-${this._scrollLockY}px`);
      document.body.classList.add("chat-scroll-locked");
      this._scrollLocked = true;
    },
    unlockPageScroll() {
      if (!this._scrollLocked) return;
      document.body.classList.remove("chat-scroll-locked");
      document.body.style.removeProperty("--chat-scroll-lock-top");
      this._scrollLocked = false;
      window.scrollTo(0, this._scrollLockY || 0);
    },
    toggleFullscreen() {
      this.fullscreen = !this.fullscreen;
    },
    /** Esc 退出全屏（watch fullscreen 里挂到 window，方法引用稳定可配对移除） */
    _escHandler(e) {
      if (e.key === "Escape") this.fullscreen = false;
    },
    toggle() {
      this.open ? this.close() : this.show();
    },
    show() {
      this.open = true;
      if (!this.messages.length && this.greeting) {
        // 欢迎语作为一条 AI 消息渲染（不进 history：isGreeting 标记）
        this.messages.push({
          role: "assistant",
          raw: this.greeting,
          blocks: this.splitMarkdownBlocks?.(this.greeting) || [],
          steps: [],
          sources: [],
          fallback: false,
          error: "",
          streaming: false,
          isGreeting: true,
        });
      }
      this.scrollToBottom();
      this.loadMarkdown();
    },
    async loadMarkdown() {
      if (this.splitMarkdownBlocks || this._loadingMarkdown) return;
      this._loadingMarkdown = true;
      try {
        const { splitMarkdownBlocks } = await import("../utils/markdown.js");
        this.splitMarkdownBlocks = splitMarkdownBlocks;
        // 面板立即可用。以当前消息为准，包含下载期间已收到的流式内容。
        for (const msg of this.messages) {
          if (msg.role === "assistant") msg.blocks = splitMarkdownBlocks(msg.raw);
        }
        this.scrollToBottom();
      } catch (err) {
        // 下载失败时继续用插值显示纯文本，不能把原文直接交给 v-html。
        console.warn("客服格式化模块加载失败，已显示纯文本", err);
      } finally {
        this._loadingMarkdown = false;
      }
    },
    close() {
      this.open = false;
      if (this.streaming) this.stop();
    },
    scrollToBottom() {
      this.$nextTick(() => {
        const el = this.$refs.bodyEl;
        if (el) el.scrollTop = el.scrollHeight;
      });
    },
    onKeydown(e) {
      // Enter 发送，Shift+Enter 换行
      if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
        e.preventDefault();
        this.send();
      }
    },
    askQuick(q) {
      if (this.streaming || !this.loggedIn) return;
      this.draft = q;
      this.send();
    },
    /** 多轮历史由客户端携带（服务端无状态）；欢迎语与错误消息不进 history */
    buildHistory() {
      const history = [];
      for (const m of this.messages) {
        if (m.isGreeting) continue;
        if (m.role === "user" && m.content) history.push({ role: "user", content: m.content });
        else if (m.role === "assistant" && m.raw) history.push({ role: "assistant", content: m.raw });
      }
      return history.slice(-HISTORY_LIMIT);
    },
    async send() {
      const text = this.draft.trim();
      // 未登录不允许对话（UI 已替换为登录引导，此处兜底）
      if (!text || this.streaming || !this.loggedIn) return;
      const history = this.buildHistory();

      const userMsg = { role: "user", content: text };
      this.messages.push(userMsg, {
        role: "assistant",
        raw: "",
        blocks: [],
        steps: [],           // 思维链步骤流：思考→执行→观察 时序
        sources: [],
        fallback: false,
        error: "",
        streaming: true,
      });
      if (this.messages.length > MAX_MESSAGES) {
        this.messages.splice(0, this.messages.length - MAX_MESSAGES);
      }
      // 关键：必须从响应式数组取回「代理」再保存使用。Vue3 中直接改原始对象不触发依赖，
      // 流式过程将完全不渲染，直到 finishStream 改 this.streaming 才一次性蹦出全部文本（踩过）。
      const aiMsg = this.messages[this.messages.length - 1];
      this.draft = "";
      this.streaming = true;
      this._aiMsg = aiMsg;
      this._rawAnswer = "";
      this._controller = new AbortController();
      this.scrollToBottom();

      try {
        await chatAPI.streamChat({
          message: text,
          history,
          signal: this._controller.signal,
          onEvent: (frame) => this.onEvent(aiMsg, frame),
        });
      } catch (e) {
        if (e?.name === "AbortError") {
          // 用户主动停止：保留已收到的内容
        } else if (e?.status === 401) {
          // 会话过期：清除本地登录态（输入区随之切换为登录引导）；
          // 不整页跳 /login，避免冲掉已有会话内容（与 axios 拦截器的整页跳转口径不同，此处体验优先）
          clearAuth();
          aiMsg.error = "登录状态已失效，请重新登录后再试";
        } else {
          aiMsg.error = e?.message || "请求失败，请稍后再试";
        }
      } finally {
        this.finishStream(aiMsg);
      }
    },
    stop() {
      this._controller?.abort?.();
    },
    onEvent(aiMsg, frame) {
      if (!frame || typeof frame !== "object") return;
      if (frame.sources) {
        aiMsg.sources = frame.sources;
        this.scrollToBottom();
      } else if (frame.step && frame.step.kind) {
        // 步骤边界帧（后端状态机：think→act→observe）：
        // think 开新思考步骤；act 开执行步骤；observe 不建步骤（并进最近 act）。
        // 非思考正文不在这里建块——由 tool.running 时"提升气泡文本"产生（见下）。
        const kind = frame.step.kind;
        // 新步骤开始：把仍在流式中的思考步骤收尾
        const runningThink = [...aiMsg.steps].reverse().find((s) => s.kind === "think" && s.state === "running");
        if (runningThink) runningThink.state = "done";
        if (kind === "think") {
          aiMsg.steps.push({ kind: "think", text: "", state: "running" });
        } else if (kind === "act") {
          // 进入工具执行前：把气泡中已累积的"非思考叙述"提升为独立可见块
          // （后端先发 step:act 再发 tool:running，必须在此处提升，叙述块才会
          //  排在执行步骤之前、顺序正确）。这样最终答案仍留在气泡，工具间的
          //  说明文字进时间线块，无需后端按相位猜 narrative。
          const pending = (this._rawAnswer || "").trim();
          if (pending) {
            aiMsg.steps.push({ kind: "narrative", text: this._rawAnswer.trim(), state: "done" });
            this._rawAnswer = "";
            aiMsg.raw = "";
            aiMsg.blocks = [];
          }
          // 执行步骤的 label 由紧随的 tool 帧填充；先占位
          aiMsg.steps.push({ kind: "act", label: "", name: "", state: "running", observe: "" });
        }
        this.scrollToBottom();
      } else if (frame.tool && frame.tool.name) {
        // 工具帧：归位到最近的 act 步骤（running 填 label，ok/error 翻转状态）。
        // 只有语义化 label，服务端保证绝无参数/命令
        const t = frame.tool;
        const state = t.state === "ok" || t.state === "error" ? t.state : "running";
        let act = [...aiMsg.steps].reverse().find((s) => s.kind === "act" && (!s.name || s.name === t.name));
        if (!act) {
          act = { kind: "act", label: t.label || t.name, name: t.name, state: "running", observe: "" };
          aiMsg.steps.push(act);
        }
        if (state === "running") {
          act.name = t.name;
          act.label = t.label || "🔧执行" + t.name;
          act.state = "running";
        } else {
          act.state = state;
          // 观察（并进该执行步骤下方）：只给结果语义，不给参数/原文
          act.observe =
            state === "ok"
              ? t.name === "search_knowledge_base"
                ? "已获取知识库相关内容"
                : "已获取工具返回结果"
              : "查询失败，已转入备用回复";
        }
        this.scrollToBottom();
      } else if (typeof frame.reasoning === "string" && frame.reasoning) {
        // 思考 token：并进当前 think 步骤（后端已按 Agent 轮次切好边界）
        let think = [...aiMsg.steps].reverse().find((s) => s.kind === "think");
        if (!think) {
          think = { kind: "think", text: "", state: "running" };
          aiMsg.steps.push(think);
        }
        think.text += frame.reasoning;
        this.scheduleFlush();
      } else if (typeof frame.delta === "string" && frame.delta) {
        this._rawAnswer += frame.delta;
        this.scheduleFlush();
      } else if (frame.fallback) {
        aiMsg.fallback = true;
      } else if (frame.error) {
        // 流中途错误：气泡内追加错误提示，保留已有文本
        aiMsg.error = frame.error;
      }
    },
    /** 步骤徽标：思考 💭 / 执行 🔧 / 叙述 💬（narrative 在模板中固定用 💬） */
    stepBadge(kind) {
      return kind === "think" ? "💭" : "🔧";
    },
    /** 是否已有思考步骤（决定"输入中三点"是否显示——思考中不重复显示三点） */
    hasThinkStep(msg) {
      return msg.steps.some((s) => s.kind === "think");
    },
    /** 执行完成态文案（"🔧执行tavily_search" → "✅ tavily_search 执行完成"） */
    doneText(st) {
      const name = st.name || st.label || "工具";
      if (st.state === "error") return `${name} 执行失败，已转入备用回复`;
      return `${name} 执行完成`;
    },
    /** 80ms 节流合并 token：到点才重算块级 HTML */
    scheduleFlush() {
      if (this._flushTimer) return;
      this._flushTimer = setTimeout(() => {
        this._flushTimer = null;
        this.flushBlocks();
      }, FLUSH_INTERVAL);
    },
    flushBlocks(final = false) {
      const aiMsg = this._aiMsg;
      if (!aiMsg) return;
      const completed = completeIncompleteMarkdown(this._rawAnswer);
      aiMsg.raw = completed;
      aiMsg.blocks = this.splitMarkdownBlocks?.(completed) || [];
      if (final) {
        aiMsg.streaming = false;
      }
      this.scrollToBottom();
    },
    finishStream(aiMsg) {
      // 流结束立即强制刷新一次，丢弃节流定时器
      if (this._flushTimer) {
        clearTimeout(this._flushTimer);
        this._flushTimer = null;
      }
      this._aiMsg = null;
      aiMsg.streaming = false;
      // 收尾：把仍在流式中的思考步骤标记完成；气泡里剩余的文本就是最终答案
      aiMsg.steps.forEach((s) => {
        if (s.state === "running") s.state = "done";
      });
      if (this._rawAnswer) {
        aiMsg.raw = completeIncompleteMarkdown(this._rawAnswer);
        aiMsg.blocks = this.splitMarkdownBlocks?.(aiMsg.raw) || [];
      }
      this._rawAnswer = "";
      this._controller = null;
      this.streaming = false;
      this.scrollToBottom();
    },
    /** 代码块复制按钮（模板 @click 事件委托）：与 AnnouncementDetail 同一套交互 */
    handleContentClick(event) {
      const btn = event.target.closest?.(".announcement-code-copy");
      if (!btn) return;
      const block = btn.closest(".announcement-code-block");
      const code = block?.querySelector("pre code");
      if (!code) return;
      clearTimeout(this._copyBtnTimer);
      if (btn.classList.contains("copied")) {
        btn.classList.remove("copied");
        void btn.offsetWidth; // 强制回流，重放成功动画
      }
      copyText(code.textContent || "")
        .then(() => {
          btn.classList.add("copied");
          this._copyBtnTimer = setTimeout(() => btn.classList.remove("copied"), 1500);
        })
        .catch((err) => console.error("复制代码失败:", err));
    },
  },
};
</script>

<style scoped>
.chat-widget {
  position: fixed;
  right: 29px; /* 与 BackToTop 对中：按钮 right:30px/宽50px → 中心线距右 55px；球宽 52px → 29px */
  bottom: 120px; /* 按钮顶 80px + 40px 上下间距 */
  z-index: 10000; /* 高于 BackToTop(9999)：客服面板打开时覆盖回到顶部按钮（含全屏/移动端） */
  font-family: inherit;
}

/* 悬浮球 */
.chat-fab {
  width: 52px;
  height: 52px;
  border: none;
  border-radius: 50%;
  background: var(--primary-color, #4caf50);
  color: var(--text-on-brand);
  display: flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  box-shadow: 0 6px 20px color-mix(in srgb, var(--brand) 40%, transparent);
  transition: transform 0.2s ease, box-shadow 0.2s ease;
}
.chat-fab:hover {
  transform: translateY(-2px);
  box-shadow: 0 8px 24px color-mix(in srgb, var(--brand) 50%, transparent);
}

/* 面板：固定压在右下角，直接覆盖 BackToTop（30~88px）与悬浮球，关闭走头部 ✕；
   移动端 / 全屏态由下方媒体查询与 .chat-panel--fullscreen 覆盖为 inset:0 */
.chat-panel {
  position: fixed;
  right: 24px;
  bottom: 24px;
  width: 380px;
  max-width: calc(100vw - 32px);
  height: 560px;
  max-height: calc(100vh - 48px);
  display: flex;
  flex-direction: column;
  background: var(--surface);
  border-radius: 14px;
  box-shadow: 0 12px 40px rgba(0, 0, 0, 0.18);
  overflow: hidden;
}

.chat-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 12px 16px;
  background: var(--primary-color, #4caf50);
  color: var(--text-on-brand);
  flex-shrink: 0;
}
.chat-header-text {
  display: flex;
  flex-direction: column;
  gap: 2px;
}
.chat-header-text strong {
  font-size: 15px;
}
.chat-header-note {
  font-size: 11px;
  opacity: 0.85;
}
.chat-header-actions {
  display: flex;
  align-items: center;
  gap: 6px;
}
/* 全屏切换与关闭按钮同一套外观 */
.chat-fs,
.chat-close {
  border: none;
  background: color-mix(in srgb, var(--text-on-brand) 18%, transparent);
  color: var(--text-on-brand);
  width: 28px;
  height: 28px;
  border-radius: 6px;
  display: flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
}
.chat-fs:hover,
.chat-close:hover {
  background: color-mix(in srgb, var(--text-on-brand) 30%, transparent);
}

/* 全屏态：铺满视口（桌面端由头部按钮切换；移动端媒体查询本就同款样式） */
.chat-panel--fullscreen {
  position: fixed;
  inset: 0;
  width: 100%;
  max-width: none;
  height: 100%;
  max-height: none;
  border-radius: 0;
}

/* 消息区 */
.chat-body {
  flex: 1;
  overflow-y: auto;
  /* 阻止滑到聊天区顶/底后把滚动链传给背后的页面（移动端"背景跟着滚"的另一半原因） */
  overscroll-behavior: contain;
  -webkit-overflow-scrolling: touch;
  padding: 14px;
  display: flex;
  flex-direction: column;
  gap: 12px;
  background: var(--surface-2);
}
.chat-msg {
  display: flex;
}
.chat-msg--user {
  justify-content: flex-end;
}
.chat-msg--ai {
  justify-content: flex-start;
  flex-direction: column;
  gap: 6px;
}
.chat-bubble {
  max-width: 88%;
  padding: 9px 12px;
  border-radius: 12px;
  font-size: 14px;
  line-height: 1.65;
  word-break: break-word;
}
.chat-bubble--user {
  background: var(--primary-color, #4caf50);
  color: var(--text-on-brand);
  border-bottom-right-radius: 4px;
}
.chat-plain {
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}
.chat-bubble--ai {
  background: var(--surface);
  color: var(--text);
  border: 1px solid var(--border-soft);
  border-bottom-left-radius: 4px;
  max-width: 100%;
}


/* 思维链步骤流（P1 §4.1）：思考 → 执行 → 观察 时序呈现，左侧竖线串起步骤 */
.chat-steps {
  max-width: 100%;
  display: flex;
  flex-direction: column;
  gap: 6px;
  font-size: 12px;
  color: var(--text-2);
  background: var(--surface-3);
  border: 1px dashed var(--border-soft);
  border-radius: 8px;
  padding: 8px 10px;
  position: relative;
}
.chat-step {
  position: relative;
  padding-left: 16px;
}
/* 时序竖线：串联思考→执行→观察 */
.chat-step::before {
  content: "";
  position: absolute;
  left: 4px;
  top: 4px;
  bottom: -6px;
  width: 1px;
  background: var(--border-strong);
}
.chat-step:last-child::before {
  bottom: auto;
  height: 12px;
}
/* 步骤节点圆点 */
.chat-step::after {
  content: "";
  position: absolute;
  left: 1px;
  top: 7px;
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: var(--text-3);
  border: 1px solid var(--surface-3);
}
.chat-step--think::after { background: #a78bfa; }
.chat-step--narrative::after { background: var(--success); }
.chat-step--act::after { background: var(--primary-color, #4caf50); }

.chat-step-think {
  display: block;
}
.chat-step-think summary {
  cursor: pointer;
  user-select: none;
  list-style: none;
  display: flex;
  align-items: center;
  gap: 4px;
}
.chat-step-think summary::-webkit-details-marker { display: none; }
.chat-step-think pre {
  margin: 6px 0 2px;
  white-space: pre-wrap;
  word-break: break-word;
  font-family: inherit;
  font-size: 12px;
  line-height: 1.6;
}

/* 过程叙述块（工具调用之间的非思考说明文字）：可见段落，绿色系节点区分
   （思考紫 / 叙述浅绿 / 执行主色）；正文用浅底卡片弱化，突出最终答案气泡。 */
.chat-step-narrative {
  display: block;
}
.chat-step-narrative-text {
  margin: 2px 0 4px;
  padding: 6px 10px;
  border-radius: 6px;
  background: color-mix(in srgb, var(--success) 8%, transparent);
  border-left: 2px solid color-mix(in srgb, var(--success) 55%, transparent);
  white-space: pre-wrap;
  word-break: break-word;
  font-size: 12px;
  line-height: 1.6;
  color: var(--el-text-color-regular, #4b5563);
}
.chat-step-line {
  display: flex;
  align-items: center;
  gap: 6px;
  line-height: 1.5;
}
.chat-step-label {
  word-break: break-all;
}
.chat-step-observe {
  margin-top: 3px;
  padding-left: 20px;
  color: var(--text-3);
  line-height: 1.5;
}
.chat-step-observe::before {
  content: "👁";
  margin-right: 4px;
  font-size: 11px;
}
.chat-tool-ico {
  flex-shrink: 0;
  width: 14px;
  text-align: center;
}
.chat-tool-spin {
  flex-shrink: 0;
  width: 12px;
  height: 12px;
  border: 2px solid var(--border-strong);
  border-top-color: var(--primary-color, #4caf50);
  border-radius: 50%;
  animation: chat-tool-rotate 0.8s linear infinite;
}
@keyframes chat-tool-rotate {
  to { transform: rotate(360deg); }
}

/* 来源标签 */
.chat-sources {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  font-size: 12px;
}
.chat-sources-label {
  color: var(--text-3);
}
.chat-source-tag {
  max-width: 160px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  padding: 2px 8px;
  background: var(--surface);
  border: 1px solid var(--border-soft);
  border-radius: 999px;
  color: var(--text-2);
}

/* 输入中三点 */
.chat-typing {
  display: inline-flex;
  gap: 4px;
  padding: 4px 2px;
}
.chat-typing span {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--text-3);
  animation: chat-typing-bounce 1.2s infinite ease-in-out;
}
.chat-typing span:nth-child(2) { animation-delay: 0.15s; }
.chat-typing span:nth-child(3) { animation-delay: 0.3s; }
@keyframes chat-typing-bounce {
  0%, 60%, 100% { transform: translateY(0); opacity: 0.5; }
  30% { transform: translateY(-4px); opacity: 1; }
}

/* 错误条与 QQ 引导 */
.chat-error {
  margin-top: 8px;
  padding: 8px 10px;
  font-size: 13px;
  color: var(--warn-text);
  background: var(--warn-soft);
  border: 1px solid var(--warn);
  border-radius: 8px;
}
.chat-fallback {
  margin-top: 10px;
}
.chat-fallback-btn {
  display: inline-block;
  padding: 7px 14px;
  font-size: 13px;
  color: var(--text-on-brand);
  background: var(--primary-color, #4caf50);
  border-radius: 8px;
  text-decoration: none;
}
.chat-fallback-btn:hover {
  background: var(--brand-hover);
  color: var(--text-on-brand);
}

/* 首屏示例问题 */
.chat-faq {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  padding: 10px 14px;
  border-top: 1px solid var(--border-soft);
  background: var(--surface);
  flex-shrink: 0;
}
.chat-faq-item {
  padding: 5px 10px;
  font-size: 12px;
  color: var(--text);
  background: var(--surface-2);
  border: 1px solid var(--border-soft);
  border-radius: 999px;
  cursor: pointer;
}
.chat-faq-item:hover {
  border-color: var(--primary-color, #4caf50);
  color: var(--primary-color, #4caf50);
}

/* 未登录登录引导（替换输入区） */
.chat-login-gate {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 10px;
  padding: 16px 12px 18px;
  background: var(--surface);
  border-top: 1px solid var(--border-soft);
  flex-shrink: 0;
}
.chat-login-text {
  font-size: 13px;
  color: var(--text-2);
}
.chat-login-btn {
  padding: 8px 24px;
  font-size: 14px;
  color: var(--text-on-brand);
  background: var(--primary-color, #4caf50);
  border-radius: 10px;
  text-decoration: none;
}
.chat-login-btn:hover {
  background: var(--brand-hover);
  color: var(--text-on-brand);
}

/* 输入区 */
.chat-input {
  display: flex;
  align-items: flex-end;
  gap: 8px;
  padding: 10px 12px;
  background: var(--surface);
  border-top: 1px solid var(--border-soft);
  flex-shrink: 0;
}
.chat-input textarea {
  flex: 1;
  resize: none;
  border: 1px solid var(--border-soft);
  border-radius: 10px;
  padding: 8px 10px;
  font-size: 14px;
  font-family: inherit;
  line-height: 1.5;
  max-height: 96px;
  outline: none;
}
.chat-input textarea:focus {
  border-color: var(--primary-color, #4caf50);
}
.chat-send {
  border: none;
  border-radius: 10px;
  padding: 9px 14px;
  font-size: 14px;
  color: var(--text-on-brand);
  background: var(--primary-color, #4caf50);
  cursor: pointer;
  flex-shrink: 0;
}
.chat-send:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}
.chat-send--stop {
  background: var(--text-2);
}

/* 移动端全屏（避免半屏遮挡）；本就恒为全屏，全屏切换按钮无意义，隐藏 */
@media (max-width: 768px) {
  .chat-nav-button {
    display: grid;
    place-items: center;
    width: 44px;
    height: 44px;
    border: 0;
    border-radius: 10px;
    background: none;
    color: var(--text-on-brand);
    font-size: 18px;
    cursor: pointer;
  }
  .chat-nav-button:active { background: var(--astral-line); }
  /* 水合前不闪现桌面悬浮球。 */
  .chat-fab, .chat-fs { display: none; }
  .chat-panel {
    position: fixed;
    inset: 0;
    width: 100%;
    max-width: none;
    height: 100%;
    max-height: none;
    border-radius: 0;
  }
}
</style>

<!-- 非 scoped：v-html 注入节点（chat-block 内容、代码块 header/复制按钮）缺 data-v 属性，
     样式必须在这里声明。代码块样式自 AnnouncementDetail.vue 拷贝（渲染器输出同名类），加 .chat-content 前缀限定作用域。 -->
<style>
/* 客服面板（移动端/全屏）打开时锁背景滚动：body 用 position:fixed 兜底 iOS。
   --chat-scroll-lock-top 由 JS 写入当前 -scrollY，关闭/卸载时还原并 scrollTo。 */
body.chat-scroll-locked {
  position: fixed;
  top: var(--chat-scroll-lock-top, 0px);
  left: 0;
  right: 0;
  width: 100%;
  height: 100vh;
  overflow: hidden;
}

/* 块级流式渲染入场动画：历史块同 key 复用元素不会重放，仅新增块淡入 */
.chat-widget .chat-block {
  animation: chat-block-in 0.25s ease both;
}
@keyframes chat-block-in {
  from {
    opacity: 0;
    transform: translateY(3px);
  }
  to {
    opacity: 1;
    transform: none;
  }
}

/* AI 气泡内 Markdown 排版（对齐 AnnouncementDetail 的 announcement-content 手感） */
.chat-widget .chat-block p {
  margin: 0 0 8px;
}
.chat-widget .chat-block p:last-child {
  margin-bottom: 0;
}
.chat-widget .chat-block h1,
.chat-widget .chat-block h2,
.chat-widget .chat-block h3,
.chat-widget .chat-block h4 {
  margin: 10px 0 6px;
  font-size: 15px;
}
.chat-widget .chat-block ul,
.chat-widget .chat-block ol {
  margin: 0 0 8px;
  padding-left: 20px;
}
.chat-widget .chat-block li {
  margin-bottom: 4px;
}
.chat-widget .chat-block a {
  color: var(--info);
  text-decoration: none;
}
.chat-widget .chat-block blockquote {
  margin: 8px 0;
  padding: 6px 10px;
  border-left: 3px solid var(--border-strong);
  background: var(--surface-2);
  color: var(--text-2);
}
.chat-widget .chat-block table {
  border-collapse: collapse;
  margin: 8px 0;
  display: block;
  overflow-x: auto;
  max-width: 100%;
}
.chat-widget .chat-block th,
.chat-widget .chat-block td {
  border: 1px solid var(--border-soft);
  padding: 5px 8px;
  font-size: 13px;
  text-align: left;
}
.chat-widget .chat-block th {
  background: var(--surface-2);
}
.chat-widget .chat-block code {
  background: var(--code-inline-bg);
  padding: 1px 5px;
  border-radius: 4px;
  font-family: "SFMono-Regular", Consolas, "Liberation Mono", Menlo, monospace;
  font-size: 0.9em;
}
.chat-widget .chat-block hr {
  border: none;
  border-top: 1px solid var(--border-soft);
  margin: 10px 0;
}
.chat-widget .chat-block img {
  max-width: 100%;
}

/* 打字光标：放在块容器之后（模板节点），不被末尾块 innerHTML 替换冲掉 */
.chat-widget .chat-caret {
  display: inline-block;
  width: 7px;
  height: 15px;
  margin-top: 2px;
  vertical-align: text-bottom;
  background: var(--primary-color, #4caf50);
  border-radius: 1px;
  animation: chat-caret-blink 0.9s steps(1) infinite;
}
@keyframes chat-caret-blink {
  0%, 55% { opacity: 1; }
  56%, 100% { opacity: 0; }
}

/* 代码块包装（类名与 AnnouncementDetail.vue 一致，样式拷贝自该文件并加作用域前缀） */
.chat-widget .chat-content .announcement-code-block {
  margin: 8px 0;
  border: 1px solid var(--border-soft);
  border-radius: 6px;
  overflow: hidden;
  background-color: var(--code-bg);
}
.chat-widget .chat-content .announcement-code-block .announcement-code-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  background-color: var(--code-bg);
  border-bottom: 1px solid var(--border-soft);
  padding: 5px 10px;
}
.chat-widget .chat-content .announcement-code-block .announcement-code-lang {
  font-size: 11px;
  font-weight: 600;
  color: var(--text-2);
  letter-spacing: 0.4px;
  text-transform: uppercase;
}
.chat-widget .chat-content .announcement-code-block .announcement-code-copy {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 24px;
  height: 24px;
  color: var(--text-2);
  background-color: var(--surface-hover);
  border: none;
  border-radius: 4px;
  cursor: pointer;
  transition: background-color 0.2s ease, color 0.2s ease;
}
.chat-widget .chat-content .announcement-code-block .announcement-code-copy svg {
  width: 13px;
  height: 13px;
}
.chat-widget .chat-content .announcement-code-block .announcement-code-copy:hover {
  background-color: color-mix(in srgb, var(--text) 10%, transparent);
  color: var(--text);
}
.chat-widget .chat-content .announcement-code-block .announcement-code-copy .icon-check {
  display: none;
}
.chat-widget .chat-content .announcement-code-block .announcement-code-copy.copied {
  color: var(--brand);
  background-color: color-mix(in srgb, var(--brand) 15%, transparent);
  animation: chat-copy-pulse 0.45s ease;
}
.chat-widget .chat-content .announcement-code-block .announcement-code-copy.copied .icon-copy {
  display: none;
}
.chat-widget .chat-content .announcement-code-block .announcement-code-copy.copied .icon-check {
  display: block;
  animation: chat-copy-pop 0.3s ease;
}
@keyframes chat-copy-pulse {
  0% { transform: scale(1); }
  50% { transform: scale(1.15); }
  100% { transform: scale(1); }
}
@keyframes chat-copy-pop {
  0% { transform: scale(0.4); opacity: 0; }
  70% { transform: scale(1.2); opacity: 1; }
  100% { transform: scale(1); }
}
.chat-widget .chat-content .announcement-code-block pre {
  margin: 0;
  border-radius: 0;
  border: none;
  background: transparent;
  overflow-x: auto;
}
.chat-widget .chat-content .announcement-code-block pre code {
  background-color: transparent;
  padding: 8px 10px;
  font-size: 13px;
  line-height: 1.6;
}
</style>
