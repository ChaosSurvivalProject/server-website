<template>
  <div id="app">
    <!-- 全站统一导航栏：任何路由都显示（含论坛的详情 / 发帖 / 编辑 / 我的文章） -->
    <ScrollProgress />
    <SiteBanner :config="bannerConfig" />
    <NavBar />
    <div>
      <!-- 路由视图，用于渲染不同页面 -->
      <router-view />
    </div>
    <!-- 页脚：内容由「系统管理-网站配置」footer.* 提供（Home.vue 加载站点配置后经
         site-footer-config 事件推送过来）；配置未加载/加载失败时用内置默认值兜底，
         enabled=false 时整个页脚隐藏 -->
    <footer v-if="footerConfig.enabled">
      <div class="container">
        <div class="footer-row">
          <div class="footer-nav-col footer-sponsor">
            <span class="footer-nav-title">{{ footerConfig.sponsorTitle }}</span>
            <p v-if="footerConfig.sponsorLink">
              <a :href="footerConfig.sponsorLink" target="_blank" rel="noopener">
                <img v-if="footerLogoImage" loading="lazy" decoding="async" :src="footerLogoImage" alt="赞助商" class="footer-logo">
              </a>
            </p>
            <p v-for="(line, i) in footerConfig.sponsorDesc" :key="`sd${i}`">{{ line }}</p>
          </div>
          <div
            v-for="(col, ci) in footerColumns"
            :key="`fc${ci}`"
            class="footer-nav-col"
          >
            <span class="footer-nav-title">{{ col.title }}</span>
            <div class="footer-nav-links">
              <a
                v-for="(link, li) in col.links"
                :key="`fl${ci}-${li}`"
                :href="link.url"
                :target="link.url.startsWith('/') ? undefined : '_blank'"
                :rel="link.url.startsWith('/') ? undefined : 'noopener'"
                class="footer-nav-link"
              >{{ link.text }}</a>
            </div>
          </div>
        </div>
        <div class="footer-info">
          <p v-for="(line, i) in footerConfig.copyright" :key="`cp${i}`">
            <span v-if="i === 0" style="font-weight: bold">©</span>
            {{ line.replace(/^\|\s+/, '') }}
          </p>
        </div>
      </div>
    </footer>
    <!-- 返回顶部按钮 -->
    <BackToTop />
    <!-- 圣诞节特效层（飘雪画布 / 悬浮祝福牌）：总开关由后台网站配置 festival.* 控制，
         关闭时组件内部不渲染任何 DOM；配色皮肤见 assets/styles/christmas.css -->
    <ChristmasEffects />
    <!-- 智能客服悬浮组件（VITE_CHAT_WIDGET_ENABLED 控制前端开关，后端 /kb/info enabled 为二级开关） -->
    <ChatWidget v-if="chatWidgetEnabled" />
    <!-- 社区轻提示容器（站内信 / 关注 / 打赏等占位功能统一用它提示"功能开发中"） -->
    <ForumToast />
  </div>
</template>

<script>
import NavBar from "./components/NavBar.vue";
import ScrollProgress from "./components/ScrollProgress.vue";
import SiteBanner from "./components/SiteBanner.vue";
import BackToTop from "./components/BackToTop.vue";
import ChatWidget from "./components/ChatWidget.vue";
import ChristmasEffects from "./components/ChristmasEffects.vue";
import ForumToast from "./components/forum/ForumToast.vue";
import sponsorLogo from "./assets/images/download/logo-white.png";
import { authAPI, siteConfigAPI } from "./api/api.js";
import { getToken, setAuth } from "./utils/auth.js";
import { initTheme } from "./utils/theme.js";
import { applySiteBranding } from "./utils/siteBranding.js";
import { applyFestivalConfig } from "./utils/festival.js";
import { useSeoHead } from "./utils/seoHead.js";
import McConfig from "./config/mc-config.js";

// 页脚内置默认值：与后端 site_config.DEFAULTS / Home.vue HOME_DEFAULT_CONFIG 同一口径，
// 站点配置未加载（如直接刷新非首页路由、接口失败）时兜底，页面不开天窗。
const FOOTER_DEFAULT_CONFIG = {
  enabled: true,
  sponsorTitle: "本项目由快跑云集团扶持",
  sponsorLogo: "",
  sponsorDesc: ["快跑云集团 · 基础AIDC服务商", "定义下一代AIDC算力基线"],
  sponsorLink: "https://www.fastrun.com.cn/",
  columns: [
    { title: "服务器信息", text: "首页", url: "/" },
    { title: "服务器信息", text: "服务器公告", url: "/announcements" },
    { title: "社区", text: "进入社区", url: "/forum" },
    { title: "社区", text: "发布文章", url: "/forum/new" },
    { title: "活动信息", text: "当前赛季", url: "/wiki/for-new/quick-start/" },
    { title: "联系我们", text: "联系服主", url: "mailto:3896301937@qq.com" },
    { title: "联系我们", text: "加入我们", url: "https://jq.qq.com/?_wv=1027194278" },
  ],
  copyright: [
    "2025-2026 星穹旅驿 Minecraft 服务器",
    "| 本服务器与Mojang及Microsoft无关",
    "联系我们: 3896301937@qq.com",
    "加入QQ群: 942235691",
  ],
};

export default {
  name: "App",
  components: {
    ScrollProgress,
    SiteBanner,
    NavBar,
    BackToTop,
    ChatWidget,
    ChristmasEffects,
    ForumToast,
  },
  data() {
    return {
      // 页脚配置：先落默认值，Home.vue 拉到站点配置后经事件推送覆盖
      footerConfig: JSON.parse(JSON.stringify(FOOTER_DEFAULT_CONFIG)),
      // 顶部全宽公告横幅：先落默认赛季文案，接口返回后覆盖；可手动关闭
      bannerConfig: {
        enabled: true,
        text: "S1「长夜与残阳」赛季进行中 · 黎明誓约 / 暮夜同盟 常规招募开放",
        linkText: "查看进服指南",
        linkUrl: "/wiki/for-new/quick-start/"
      },
    };
  },
  computed: {
    /**
     * 链接栏目按栏目名分组（保持出现顺序），供页脚 v-for 渲染
     */
    footerColumns() {
      const cols = [];
      const index = {};
      for (const item of this.footerConfig.columns || []) {
        if (!index[item.title]) {
          index[item.title] = { title: item.title, links: [] };
          cols.push(index[item.title]);
        }
        index[item.title].links.push({ text: item.text, url: item.url });
      }
      return cols;
    },
    /**
     * 赞助商 Logo：配置了 URL 用配置，否则用打包内默认图
     */
    footerLogoImage() {
      return this.footerConfig.sponsorLogo || sponsorLogo;
    },
  },
  setup() {
    // 按路由注入 head（title / description / canonical / OG），预渲染时随 HTML 落盘
    useSeoHead()
    // Options API 下模板绑定的静态资源/配置必须经 setup 显式返回
    return { sponsorLogo, chatWidgetEnabled: McConfig.chatWidget.enabled };
  },
  mounted() {
    // 首屏颜色已由 index.html 提前应用，水合后再让主题菜单读取本地偏好。
    initTheme();
    // 页脚配置监听：Home.vue 拉到站点配置后推送（事件方式解耦，非首页路由刷新时用默认值）
    this._footerHandler = (e) => {
      if (e.detail) this.footerConfig = e.detail;
    };
    window.addEventListener("site-footer-config", this._footerHandler);
    // 站点标识（网站标题/名称/logo）：根组件统一拉取公开配置，覆盖全局
    // siteBranding（NavBar / AuthView 绑定响应）；失败保持内置默认值，不打扰用户
    siteConfigAPI
      .getConfig()
      .then((data) => {
        // 顶部横幅：沿用后台开关，但强制使用当前赛季文案，避免后台旧的「内测申请」过期文案回潮
        if (data && data.banner) {
          this.bannerConfig = {
            ...this.bannerConfig,
            ...data.banner,
            enabled: true,
            text: "S1「长夜与残阳」赛季进行中 · 黎明誓约 / 暮夜同盟 常规招募开放",
            linkText: "查看进服指南",
            linkUrl: "/wiki/for-new/quick-start/"
          };
        }
        applySiteBranding(data && data.site);
        // 节日主题（圣诞节）开关：总开关/飘雪/祝福语一次应用，全站生效
        applyFestivalConfig(data && data.festival);
      })
      .catch(() => {});
    // 恢复登录态：本地存有 token 时向后端校验并刷新用户信息，
    // token 已失效则由 axios 拦截器统一清除并跳转登录页
    if (getToken()) {
      authAPI
        .getMe()
        .then((data) => {
          setAuth(getToken(), {
            id: data.id,
            username: data.username,
            nickname: data.nickname,
            role: data.role,
            avatar: data.avatar || ""
          });
        })
        .catch(() => {
          // 校验失败无需额外处理（拦截器已清理登录态）
        });
    }
  },
  beforeUnmount() {
    window.removeEventListener("site-footer-config", this._footerHandler);
  },
};
</script>

<style>
/* 全局样式：语义令牌统一在 src/style.css 定义（含浅/深两套 + 主题色派生），
   这里只保留页面级布局规则，避免重复声明 :root 变量导致覆盖主题令牌。 */
:root {
  --pixel-size: 4px;
}

* {
  box-sizing: border-box;
  margin: 0;
  padding: 0;
}

.container {
  max-width: 1200px;
  margin: 0 auto;
  padding: 20px;
}

.container-main {
   min-height: 77vh;
}

/* 像素化边框效果 */
.pixel-border {
  border: 4px solid var(--border-color);
  box-shadow: 4px 4px 0 0 var(--border-color);
  background-color: var(--surface);
  padding: 20px;
  margin-bottom: 20px;
}

/* 主要内容区域 */
.hero {
  text-align: center;
  padding: 40px 20px;
  background-color: color-mix(in srgb, var(--brand) 82%, transparent);
  color: var(--text-on-brand);
  margin-bottom: 30px;
}

.hero h1 {
  font-size: 36px;
  margin-bottom: 20px;
  text-shadow: 3px 3px 0 var(--border-color);
}

.hero p {
  font-size: 16px;
  margin-bottom: 10px;
}

.btn {
  display: inline-block;
  background-color: var(--brand-secondary);
  color: var(--text-on-brand);
  padding: 12px 24px;
  text-decoration: none;
  border: 3px solid var(--border-color);
  font-size: 14px;
  cursor: pointer;
  touch-action: manipulation;
}

.btn-disabled {
  background-color: gray;
}

.btn-disabled:hover {
  background-color: gray !important;
}

.btn-qq {
  display: inline-block;
  background-color: #0099ff;
  border: 3px solid var(--border-color);
  padding: 12px 24px;
  text-decoration: none;
  color: white;
  font-size: 14px;
  cursor: pointer;
  touch-action: manipulation;
}

.btn-qq:hover {
  background-color: #00a6ff;
}
[data-theme='dark'] .btn-qq {
  background-color: #0288d1;
  color: #0f1319;
}
[data-theme='dark'] .btn-qq:hover {
  background-color: #03a9f4;
}

.btn:hover {
  background-color: var(--brand-hover);
}

/* 内容卡片 */
.content-section {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(300px, 1fr));
  gap: 20px;
  margin-bottom: 30px;
}

/* 服务器详情样式 */
.server-details-grid {
  display: grid;
  grid-template-columns: repeat(2, 1fr);
  gap: 15px;
  margin-top: 15px;
  justify-items: center;
}

.detail-item {
  padding: 10px;
  border: 2px solid var(--border-soft);
  width: 100%;
  text-align: center;
}

.detail-label {
  font-weight: bold;
  color: var(--primary-color);
  margin-bottom: 5px;
}

.detail-value {
  font-size: 14px;
}

.ping-indicator {
  display: inline-block;
  width: 12px;
  height: 12px;
  border-radius: 50%;
  margin-right: 5px;
}

.ping-good {
  background-color: #4caf50;
}

.ping-medium {
  background-color: #ffc107;
}

.ping-poor {
  background-color: #f44336;
}

/* 页脚 */
footer {
  background-color: #333;
  color: white;
  text-align: center;
  padding: 20px 0;
  font-size: 14px;
  border-top: 4px solid var(--border-color);
}

.footer-row {
  display: flex;
  gap: 32px;
}

.footer-nav-col {
  flex: 1;
  display: flex;
  flex-direction: column;
  gap: 4px;
  align-items: flex-start;
}

.footer-nav-title {
  color: #aaa;
  font-size: 12px;
  font-weight: bold;
  text-transform: uppercase;
  letter-spacing: 1px;
  margin-bottom: 2px;
}

.footer-nav-link {
  color: #ccc;
  text-decoration: none;
  font-size: 14px;
  transition: color 0.3s ease;
}

.footer-nav-link:hover {
  color: white;
}

.footer-info {
  text-align: center;
  margin-top: 16px;
}

.footer-logo {
  height: 48px;
  vertical-align: middle;
  margin: 4px 0;
}

/* 响应式设计 */
@media (max-width: 768px) {
  .hero h1 {
    font-size: 20px;
    line-height: 1.4;
  }

  .hero p {
    font-size: 14px;
  }

  .content-section {
    grid-template-columns: 1fr;
  }

  .server-details-grid {
    grid-template-columns: 1fr;
  }

  .btn {
    padding: 10px 20px;
    font-size: 12px;
    min-width: 120px;
    text-align: center;
  }

  .btn-qq {
    padding: 10px 20px;
    font-size: 12px;
    min-width: 120px;
    text-align: center;
  }

  .container {
    padding: 10px;
  }
}

/* 小屏幕手机的特殊适配 */
@media (max-width: 480px) {
  .hero h1 {
    font-size: 18px;
  }
}

/* 确保网页正常滚动 */
html {
  scroll-behavior: smooth;
}

/* 复制按钮和群号容器样式 */
.group-number-container {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  margin-top: 5px;
}



/* QQ群二维码悬浮效果 */
.qq-group-container {
  position: relative;
  display: inline-block;
}

.qq-qrcode {
  position: absolute;
  top: 100%;
  left: 50%;
  transform: translateX(-50%);
  margin-top: 10px;
  background: var(--surface);
  padding: 10px;
  border: 1px solid var(--border-soft);
  border-radius: 8px;
  box-shadow: 0 4px 12px rgba(0, 0, 0, 0.15);
  z-index: 1000;
  opacity: 0;
  visibility: hidden;
  transition: opacity 0.3s ease, visibility 0.3s ease;
  text-align: center;
}

.qq-qrcode img {
  display: block;
  margin-bottom: 8px;
}

.qq-qrcode p {
  margin: 0;
  font-size: 14px;
  color: var(--text-2);
}

.qq-qrcode::before {
  content: "";
  position: absolute;
  bottom: 100%;
  left: 50%;
  transform: translateX(-50%);
  border: 8px solid transparent;
  border-bottom-color: var(--surface);
}

.qq-group-container:hover .qq-qrcode {
  opacity: 1;
  visibility: visible;
}

.btn-qq {
  margin-left: 10px;
}

/* 移动端优化滚动体验 */
* {
  -webkit-overflow-scrolling: touch;
}
</style>

<style>
/* ═══════════════════════════════════════════════════════════════════
   页脚视觉打磨 · 2026-12-22
   深空渐变 + 细分隔线 + 更克制的文字层级；节日主题下由 christmas.css
   以更高特异性接管底色，这里只负责排版与质感。
   ═══════════════════════════════════════════════════════════════════ */
footer {
  position: relative;
  padding: 56px 0 26px;
  background-color: #0c1424;
  background-image:
    radial-gradient(ellipse 60% 100% at 50% 0%, color-mix(in srgb, var(--brand) 18%, transparent), transparent 70%),
    linear-gradient(180deg, #0c1424, #070b14);
  border-top: 1px solid color-mix(in srgb, var(--brand) 35%, transparent);
  color: #cbd5e1;
}

.footer-row { gap: 40px; flex-wrap: wrap; }
.footer-nav-col { min-width: 140px; }
.footer-nav-links { display: contents; }
.footer-sponsor p { max-width: 100%; }
.footer-nav-title {
  color: #f8fafc;
  font-size: 12px;
  letter-spacing: 1.5px;
  text-transform: uppercase;
  margin-bottom: 6px;
}
.footer-nav-link { color: #94a3b8; font-size: 13px; line-height: 1.9; }
.footer-nav-link:hover { color: var(--brand-tint-2, #6ee7b7); }
.footer-info {
  margin-top: 32px;
  padding-top: 20px;
  border-top: 1px solid rgba(255, 255, 255, 0.08);
  color: #64748b;
  font-size: 12px;
  line-height: 1.9;
}
.footer-logo {
  height: 32px;
  width: auto;
  max-width: 100%;
  object-fit: contain;
  opacity: 0.88;
  transition: opacity 0.25s ease, transform 0.25s ease;
}
a:hover .footer-logo {
  opacity: 1;
  transform: translateY(-1px);
}

@media (max-width: 768px) {
  footer {
    padding: 28px 0 calc(28px + env(safe-area-inset-bottom));
    overflow-wrap: anywhere;
  }
  footer > .container { max-width: 600px; padding: 0 5%; }
  .footer-row { display: grid; grid-template-columns: minmax(0, 1fr); gap: 0; }
  .footer-nav-col { min-width: 0; align-items: center; }
  .footer-nav-title { margin: 0; letter-spacing: .04em; }

  /* 赞助商标志不参与链接分栏，长说明按整行宽度换行。 */
  .footer-sponsor { gap: 2px; padding-bottom: 22px; font-size: 13px; }
  .footer-sponsor a { display: flex; align-items: center; justify-content: center; min-width: 44px; min-height: 44px; }
  .footer-logo { height: 28px; }

  /* 每组独占一行；额外链接在组内换行，不会跑到下一组标题下面。 */
  .footer-nav-col:not(.footer-sponsor) {
    display: grid;
    grid-template-columns: 1fr 2fr;
    column-gap: 8px;
    padding: 4px 0;
    border-top: 1px solid var(--astral-line);
    text-align: left;
  }
  .footer-nav-links {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    column-gap: 8px;
  }
  .footer-nav-links .footer-nav-link {
    display: flex;
    align-items: center;
    min-height: 44px;
    font-size: 14px;
    line-height: 1.5;
    color: inherit;
  }
  .footer-nav-link:active { text-decoration: underline; text-underline-offset: 4px; }
  .footer-info {
    margin-top: 0;
    padding-top: 18px;
    border-color: var(--astral-line);
    color: color-mix(in srgb, currentColor 75%, transparent);
  }
}
</style>
