# PR 自动代码评审（Hermes + GitHub App）

本仓库接入了一个 GitHub App（`floyd-astrBot`，属主组织 `ChaosSurvivalProject`）驱动的自动代码评审：
每次开 PR 或往 PR 推新提交，Hermes 会在服务器上跑一次只读评审，并把结论以评论形式发回 PR。

## 触发条件

| 项 | 值 |
| --- | --- |
| 事件 | `pull_request` 的 `opened`、`synchronize` |
| 仓库 | 仅 `ChaosSurvivalProject/server-website` |
| 跳过 | 草稿（draft）PR 不评审 |
| 去抖 | 同一 PR 20 秒内的连续事件合并为一次评审 |

GitHub 事件 → `http://103.236.77.248:33600/webhooks/github-pr` → 本机 Hermes webhook 平台
（`X-Hub-Signature-256` HMAC 校验，密钥只存在于服务器 `~/.hermes/config.yaml` 与本 App 的 webhook 配置中）。

## 评审做什么

评审 agent 以只读方式工作，只用 `gh pr view` / `gh pr diff` / `gh api GET`，不会 push、不会 merge、
不会自己发评论（评论由投递层统一发出）。判定顺序：

1. 正确性（逻辑、边界、并发、迁移可重入）
2. 安全（密钥外泄、鉴权缺失、注入、越权）
3. 数据与契约风险（schema 变更、响应结构变更、状态机绕行）
4. 错误处理与可观测性
5. 测试
6. 本仓库 `AGENTS.md` / `docs/agents/*.md` 里的硬性规约
7. 性能

风格类建议最多三条，且只在影响可读性时提出。

## 评论格式

评论固定为四段：`必须修改` / `建议修改` / `可以保留` / `备注`，每条问题都带 `` `path:line` `` 定位。
结论只分「通过 / 建议修改 / 必须修改」，不替代人工评审，也不会自动 approve。

## 运维要点

- 评审 skill 在服务器 `~/.hermes/skills/software-development/github-pr-review/SKILL.md`，改评审口径改这里。
- 路由与提示词在 `~/.hermes/config.yaml` 的 `platforms.webhook.extra.routes.github-pr`。
- App 安装令牌由 `~/.hermes/bin/gh-app-token` 用 App 私钥现签现取（缓存 1 小时，提前 5 分钟续签），
  `gh` 通过 `/usr/local/bin/gh` 包装器自动注入，不落任何长期 PAT。
- 换密钥：改 config.yaml 里 route 的 `secret`，再用 App 私钥 `PATCH /app/hook/config` 同步，最后重启
  `hermes-gateway.service`。
- 排障先看 `~/.hermes/logs/gateway.log` 里的 `[webhook]` 行，再看 App 设置页的 Recent Deliveries。
