import { createRouter, createWebHistory } from 'vue-router'
import Home from '../views/Home.vue'

// FLPR-63：routes / routerOptions 导出给 vite-ssg 使用（ViteSSG 自行按 SSR/CSR
// 选择 memory/web history，因此 routerOptions 里不能带 history 字段）。
export const routes = [
  {
    path: '/',
    name: 'Home',
    component: Home
  },
  {
    path: '/faction-beta',
    name: 'FactionBeta',
    // 阵营对战玩法内测资格申请（需登录后填写）
    component: () => import('../views/FactionBetaApply.vue')
  },
  {
    path: '/staff/:code',
    name: 'StaffVerify',
    // 工作人员名片验证页（扫码直达，SPA 深层路由依赖 nginx try_files 兜底）
    component: () => import('../views/StaffVerify.vue'),
    props: true
  },
  {
    path: '/team',
    name: 'TeamOverview',
    // 管理组总览（公开的现任名录；/staff 前缀留给验证页，故用 /team）
    component: () => import('../views/TeamOverview.vue')
  },
  {
    path: '/forum',
    name: 'Forum',
    // 社区首页（双栏布局 + Banner + 板块标签 + 帖子列表 + 右侧三卡）
    component: () => import('../views/forum/CommunityHome.vue')
  },
  {
    path: '/forum/post/:id',
    name: 'ForumPost',
    // 文章详情（顶部「← 返回社区」+ 全局导航栏）
    component: () => import('../views/forum/PostDetail.vue'),
    props: true
  },
  {
    path: '/forum/user/:id',
    name: 'ForumUserProfile',
    // 用户公开主页（点作者名看 TA 是谁；未登录可浏览，只聚合已公开内容）
    component: () => import('../views/forum/UserProfile.vue'),
    props: true
  },
  {
    path: '/forum/comment/:id',
    name: 'ForumComment',
    // 单条评论详情（站内信回复/评论点赞直达；顶层评论 id 与回复 id 通用）
    component: () => import('../views/forum/CommentDetail.vue'),
    props: true
  },
  {
    path: '/forum/new',
    name: 'ForumNew',
    // 发布文章（需登录；未登录由页面内跳登录并带 redirect）
    component: () => import('../views/forum/PostEditor.vue')
  },
  {
    path: '/forum/edit/:id',
    name: 'ForumEdit',
    // 编辑文章：与 /forum/new 复用同一页面组件（PostEditor 按路由区分 create/edit）
    component: () => import('../views/forum/PostEditor.vue'),
    props: true
  },
  {
    path: '/forum/my',
    name: 'ForumMy',
    // 我的文章（作者视角：各状态 + 驳回理由 + 编辑重提入口）
    component: () => import('../views/forum/MyPosts.vue')
  },
  {
    path: '/forum/titles',
    name: 'ForumMyTitles',
    // 头衔管理（我的等级进度 + 头衔自助佩戴/隐藏）
    component: () => import('../views/forum/MyTitles.vue')
  },
  {
    path: '/forum/recycle',
    name: 'ForumRecycle',
    // 回收站（作者视角：status=4 列表 + 恢复 / 彻底删除）
    component: () => import('../views/forum/RecycleBin.vue')
  },
  {
    path: '/resources',
    name: 'Resources',
    // 资源中心列表页（搜索 / 筛选 / 排序写进 URL query，可分享可回退）
    component: () => import('../views/resources/ResourceList.vue'),
    // 筛选/排序/翻页只改 query，须保持当前滚动位置，不跳回页面顶部
    meta: { keepScrollOnQuery: true }
  },
  {
    path: '/resources/:slug',
    name: 'ResourceDetail',
    // 资源详情页（双栏布局：介绍与版本列表 + 右侧下载面板）
    component: () => import('../views/resources/ResourceDetail.vue'),
    props: true
  },
  {
    path: '/resources/:slug/version/:version',
    name: 'ResourceVersionDetail',
    // 版本详情页（Modrinth 布局：更新日志 + 下载文件 + 右侧版本元数据）
    component: () => import('../views/resources/ResourceVersionDetail.vue'),
    props: true
  },
  {
    path: '/shop',
    name: 'Shop',
    // 商城首页（商品列表 + 分类筛选）
    component: () => import('../views/shop/ShopHome.vue')
  },
  {
    path: '/shop/product/:id',
    name: 'ShopProduct',
    // 商品详情 + 下单支付（动态路由，客户端渲染）
    component: () => import('../views/shop/ShopProductDetail.vue'),
    props: true
  },
  {
    path: '/shop/orders',
    name: 'ShopOrders',
    // 我的订单（需登录）
    component: () => import('../views/shop/ShopOrders.vue')
  },
  {
    path: '/shop/orders/:outTradeNo',
    name: 'ShopOrderDetail',
    // 订单详情 / 支付返回页（需登录，仅本人）
    component: () => import('../views/shop/ShopOrderDetail.vue'),
    props: true
  },
  {
    path: '/login',
    name: 'Login',
    // 登录/注册共用 AuthView，通过 initialMode 区分
    component: () => import('../views/AuthView.vue'),
    props: { initialMode: 'login' }
  },
  {
    path: '/register',
    name: 'Register',
    component: () => import('../views/AuthView.vue'),
    props: { initialMode: 'register' }
  }
]

// FLPR-63：共享的路由选项（vite-ssg 与开发环境 createRouter 各取一份，
// 避免两处配置分叉）；history 由各自入口决定。
export const routerOptions = {
  routes,
  // 配置当前激活路由的类名
  linkActiveClass: 'active',
  linkExactActiveClass: 'exact-active',
  // 配置滚动行为
  scrollBehavior(to, from, savedPosition) {
    // 如果有保存的位置，使用它（如浏览器前进/后退按钮）
    if (savedPosition) {
      return savedPosition
    }
    // 同一路由内仅 query 变化（筛选/排序/翻页）时保持滚动位置，由页面自己决定锚点；
    // 否则（跨页面跳转）回到顶部
    if (to.path === from.path && to.meta.keepScrollOnQuery) {
      return false
    }
    // 否则滚动到页面顶部
    return { top: 0 }
  }
}

// 开发环境/旧入口直接用的 router 实例；vite-ssg 只消费上面的 routerOptions，
// 且 SSR 阶段没有 window，不能在模块顶层调用 createWebHistory()。
const router = typeof window !== 'undefined'
  ? createRouter({
      history: createWebHistory(),
      ...routerOptions
    })
  : null

export default router