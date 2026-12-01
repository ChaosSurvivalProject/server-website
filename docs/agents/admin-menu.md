# 后台管理菜单规约（admin-frontend）

> 本文是 [AGENTS.md](../../AGENTS.md) 对应规约小节的完整原文（2026-11-07 文档重构时下沉，内容未改动）；硬性禁区速览见 AGENTS.md 对应小节。文中 `代码样式` 的路径均相对仓库根目录。

- 侧边菜单**一级即功能模块**，路由静态写在 `admin-frontend/src/router/modules/home.ts`（默认导出**数组**）：`/` 只作 Layout 外壳（`showLink: false` + `children: []`，不占菜单），其余顶级记录是模块——`/content` 内容运营、`/community` 社区管理、`/staff` 员工管理、`/resource` 资源中心、`/kb` 智能客服、`/ai` AI设置、`/system` 系统管理，页面（含 `showLink: false` 的编辑页）挂各自 `children` 下。**新增页面挂到对应模块里，不要新增一级菜单**；只有新增功能模块才加顶级记录，模块顺序由顶级 `meta.rank` 决定（`ascending()` 只排同级、不递归子级，模块内页面顺序 = 数组顺序）。当前模块 rank：内容运营 1 → 社区管理 2 → 员工管理 3 → 资源中心 4 → 智能客服 5 → AI设置 6 → 系统管理 7。
- `/ai` AI设置模块（2026-11-30 调整）下依次为**模型配置**（`views/ai/models.vue`：模型提供商 + 模型列表两个 tab，对应原 `/kb/settings`「对话模型」tab 里的模型提供商 / 模型定义，只管平台「有哪些模型可用」）、**MCP配置**（原 `/kb/mcp`）、**Agent工具**（原 `/kb/tools`「智能体工具」，页面 `views/ai/tools.vue`）。旧路径 `/kb/mcp`、`/kb/tools` 保留 `showLink: false` 的重定向记录（指向对应 `/ai/*`），避免历史书签 / 已打开页签落到空白页。
- **客服设置仍保留在 `/kb` 智能客服模块**（`views/kb/settings.vue`，未迁走）：改为**对话模型 / 嵌入模型**两个 tab，只管「智能客服用哪个模型」的选用 + 嵌入模型引导式全量重建（预检/备份/进度/回滚）；模型资源本身在「AI设置 - 模型配置」维护。知识库页跳嵌入重建用 `/kb/settings?tab=embed`。两条职责边界不要混：模型配置=资源池，客服设置=选用。
- pure-admin 的 `formatTwoStageRoutes()` 会把三级及以上路由**拍平成二级**，模块记录因此没有组件：**每个模块必须写 `redirect` 指向本模块第一个页面**，否则手输 `#/content` 命中无组件记录 → 渲染空白；模块下只有 1 个页面时要在该页 `meta.showParent = true`，否则 `SidebarItem` 会把模块拍成单个菜单项、模块名丢失（智能客服就是这种情况）。
- 改完菜单别只看代码：这几个函数会重排/改写路由，验证方式是「导入真实 `home.ts` → 跑 `ascending` / `formatFlatteningRoutes` / `formatTwoStageRoutes` → `createRouter` 后逐个 `router.resolve(路径)`」，确认每个页面 `matched` 仍是 `[ /, 页面 ]` 且页面记录带组件（拍平后模块记录不参与匹配，页面靠绝对路径直达）。
