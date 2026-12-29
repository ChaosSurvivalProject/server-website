// FLPR-63：用 ViteSSG 替换 createApp(App).mount('#app')。
// 与 VitePress 不同，这里是主站 SPA 的「按路由预渲染」：公开页面在构建期输出
// 带正文的真实 HTML，登录 / 注册 / 发帖 / 扫码名片等仍走浏览器端渲染。
import { ViteSSG } from 'vite-ssg'
import App from './App.vue'
import { routerOptions } from './router'
// Font Awesome 6 图标库（npm 本地打包，无运行时外链）
import '@fortawesome/fontawesome-free/css/all.min.css'
// Markdown 渲染产物的全局样式（highlight.js 主题 + 代码块包装），公告与社区共用
import './assets/styles/markdown.css';
// 社区（论坛）模块的设计令牌与 Markdown 正文排版（全局，组件私有样式仍各自 scoped）
import './assets/styles/forum.css'
// 圣诞节主题皮肤：仅 <html data-festival="christmas"> 时生效（开关见后台网站配置）
import './assets/styles/christmas.css'
// 头像加载失败统一回退内置默认图（FLPR-31），各组件只需在 img 上挂 @error="onAvatarError"
import { onAvatarError } from './utils/avatar.js'
// 滚动入场动画指令（v-reveal）：元素进入视口时触发，SSR 安全
import { revealDirective, magneticDirective } from './utils/scrollReveal.js'

// head（title / description / canonical / OG）由 App.vue 里的 useSeoHead() 按路由注入，
// 构建期随静态 HTML 一起落盘；原先的 shareMeta.js 客户端补标签已并入该模块。

export const createApp = ViteSSG(
  App,
  routerOptions,
  ({ app }) => {
    // 全局注入头像兜底方法（与各组件本地 defaultAvatar 导入解耦）
    app.mixin({ methods: { onAvatarError } })
    app.directive('reveal', revealDirective)
    app.directive('magnetic', magneticDirective)
  },
  {
    // 只复用首页自己的预渲染 DOM。动态路由的 SPA 兜底也会返回首页 HTML，不能拿它水合。
    hydration: typeof window !== 'undefined' && window.location.pathname === '/' &&
      !!document.querySelector('#app[data-server-rendered] .home-container'),
  }
)
