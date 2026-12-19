# Minecraft 服务器官网商城 MVP 实现 PRD

| 项目     | 内容                                                         |
| -------- | ------------------------------------------------------------ |
| 文档名称 | 官网商城 MVP 实现 PRD（快跑云支付 V2 + CDK 发放）            |
| 版本     | V1.0                                                         |
| 编制日期 | 2026-12-19                                                   |
| 依据文档 | [商城接入与 CDK 发放需求调研文档](./商城接入与cdk发放需求调研文档.md) |
| 适用范围 | 官网前台商城、后端支付与 CDK 分配、后台管理、游戏内 CDK 插件约定 |
| 文档状态 | 待评审                                                       |

---

## 1. 目标与边界

### 1.1 目标

实现最小可用闭环：**玩家登录官网 → 选商品下单 → 跳转快跑云 V2 支付 → 异步通知验签 → 自动分配一枚 CDK → 玩家在订单页查看 CDK → 游戏内插件核销**。

### 1.2 MVP 包含

- 商品展示（分类/列表/详情，最小字段）
- 下单与订单详情（仅本人可见）
- 快跑云支付 V2 页面跳转支付（`/api/pay/submit`）发起
- 快跑云异步通知接收、验签、幂等处理、自动分配 CDK
- 后台：商品管理、CDK 导入（CSV/文本）、订单查询、待补货手动补发
- 游戏内 CDK 插件导入文件格式约定（插件本身不在本 PRD 开发范围）

### 1.3 MVP 不包含（后续迭代）

- 退款、关闭订单、订单查询补偿接口（快跑云文档已提供，可二期接入）
- 离线核销对账、“已兑换”状态同步
- 优惠券、积分、限购复杂规则、购物车多商品合并支付
- 游戏内插件开发（另行选型/开发）
- 商城与游戏服务器数据库直连、远程执行命令

---

## 2. 支付接口文档（快跑云 V2）

> 对接必须使用 **V2 接口**（RSA 签名），禁止使用 V1（MD5 签名、`submit.php`/`mapi.php`）。

| 文档           | 地址                                                    |
| -------------- | ------------------------------------------------------- |
| 接口说明及规范 | https://pay.fastrun.com.cn/doc/index.html               |
| 签名规则       | https://pay.fastrun.com.cn/doc/sign_note.html           |
| 页面跳转支付   | https://pay.fastrun.com.cn/doc/pay_submit.html          |
| 支付结果通知   | https://pay.fastrun.com.cn/doc/pay_notify.html          |
| 订单查询       | https://pay.fastrun.com.cn/doc/pay_query.html           |
| 支付方式列表   | https://pay.fastrun.com.cn/doc/paytype.html             |
| SDK 下载       | https://pay.fastrun.com.cn/doc/sdk.html                 |

### 2.1 V2 关键要点（从文档提取）

- 提交数据格式 `application/x-www-form-urlencoded`，返回 `JSON`，编码 `UTF-8`。
- 签名算法：`SHA256WithRSA`；请求用**商户私钥**签名，返回与异步通知用**平台公钥**验签。
- 待签名串：取所有**非空**参数，剔除 `sign`、`sign_type`，按参数名 ASCII 升序，拼成 `k=v&k=v`。
- 所有 V2 请求与通知均带 `timestamp`（10 位秒级时间戳），签名/验签包含该字段。
- 页面跳转支付：`POST https://pay.fastrun.com.cn/api/pay/submit`（推荐 POST，form 表单提交），必填 `pid`、`type`、`out_trade_no`、`notify_url`、`return_url`、`name`、`money`、`timestamp`、`sign`、`sign_type=RSA`。
- 异步通知为 **GET** 请求，携带 `pid`、`trade_no`、`out_trade_no`、`api_trade_no`、`type`、`trade_status`、`addtime`、`endtime`、`name`、`money`、`param`、`buyer`、`timestamp`、`sign`、`sign_type` 等；`trade_status` 必须等于 `TRADE_SUCCESS`；平台可能新增扩展字段，验签必须基于实际收到的全部非空参数。
- 处理成功后响应体返回 `success`（纯文本）。
- `return_url` 页面跳转通知仅用于展示，不作为发货依据。

---

## 3. 业务流程

1. 玩家登录官网（复用现有账号体系）。
2. 玩家在商品页点击购买，生成订单：唯一 `out_trade_no`，状态 `待支付`，金额按分存储/按元两位小数展示。
3. 后端组装支付参数并用商户私钥加签，返回自动提交的 HTML 表单（POST）跳转快跑云收银台。
4. 玩家完成支付，快跑云 GET 回调 `notify_url`。
5. 后端验签 → 校验 `trade_status=TRADE_SUCCESS`、`pid`、`out_trade_no`、`money` 与订单一致 → 幂等更新订单为已支付 → 事务内原子分配一枚可用未过期 CDK。
6. 分配成功：订单状态 `已发放 CDK`，玩家订单详情可见 CDK；池空/全部过期：订单状态 `待补货`，不展示空码。
7. 通知处理完成返回 `success`；任何校验失败或系统异常记录日志并返回非 `success`。
8. 玩家跳回 `return_url` 订单详情页，仅提示“请查看订单状态/CDK”，不触发发货。
9. 玩家在游戏内输入 CDK，由游戏内插件核销并发放奖励。

异常处理：
- 重复通知：已处理订单直接返回 `success`，不重复分配。
- 验签失败 / 金额不一致 / 订单不存在 / pid 不符：拒绝，记异常日志，不改变订单。
- 待补货订单：后台补导入 CDK 后可手动触发分配。

---

## 4. 功能需求

### 4.1 前台（frontend）

| 编号 | 需求 |
| ---- | ---- |
| FR-01 | 商城入口与商品列表：展示上架商品（名称、价格、分类、简要描述） |
| FR-02 | 商品详情：名称、价格、描述、库存状态（有货/售罄）、购买按钮 |
| FR-03 | 下单：需登录；创建订单后跳转支付；未登录引导登录 |
| FR-04 | 订单列表/详情：仅本人可见；展示订单号、商品、金额、状态、创建时间、CDK（仅已发放后展示） |
| FR-05 | 支付返回页：跳回订单详情并提示刷新状态，不直接发货 |
| FR-06 | 移动端与深浅主题适配（遵循全局规约） |

### 4.2 后端支付模块（backend）

| 编号 | 需求 |
| ---- | ---- |
| PR-01 | 配置项全部来自 `backend/.env`：`PAY_PID`、`PAY_MERCHANT_PRIVATE_KEY`（PEM）、`PAY_PLATFORM_PUBLIC_KEY`（PEM）、`PAY_NOTIFY_URL`、`PAY_RETURN_URL`、`PAY_SUBMIT_URL`（默认 `https://pay.fastrun.com.cn/api/pay/submit`）；密钥不得入库/入仓库/下发前端 |
| PR-02 | 按快跑云 V2 签名规则实现 `sign(params, privateKey)` 与 `verify(params, publicKey)`，空值不参与签名，剔除 `sign`、`sign_type`，ASCII 升序 |
| PR-03 | 发起支付接口：校验登录与商品状态，创建订单（`out_trade_no` 全局唯一），返回自动提交到快跑云的 POST 表单 HTML（或由前端以表单提交） |
| PR-04 | 异步通知接口 `GET /api/pay/notify`（无登录态/CSRF 校验）：完整记录原始参数、验签结果、处理结果；验签通过后校验 `trade_status`、`pid`、`out_trade_no`、`money`；成功返回纯文本 `success`，失败返回 `fail` |
| PR-05 | 幂等：以订单状态与唯一约束保证同一订单只发货一次；重复通知直接返回 `success` |
| PR-06 | 支付成功后同事务/条件更新内分配 CDK；分配失败（池空/过期）置 `待补货` |
| PR-07 | 金额比较使用 `Decimal`/分，禁止浮点比较；`money` 必须与订单金额严格一致 |
| PR-08 | `return_url` 对应前端订单详情页，仅展示，不修改订单 |
| PR-09 | 订单查询/支付日志查询接口供后台使用 |

> 实现说明：V2 文档未明确 `sign` 的 Base64 编码细节，以官方 PHP SDK V2.0 示例为准并在联调阶段确认（见第 9 节）。支付通知为 GET 请求，需确保 nginx/网关不拦截 GET 回调路径。

### 4.3 CDK 导入与分配

| 编号 | 需求 |
| ---- | ---- |
| CR-01 | 后台 CDK 导入：选择商品、上传 CSV 或每行一个 code 的 UTF-8 文本（≤5MB），记录导入日志 |
| CR-02 | CSV 表头固定为 `code`，可选列 `expires_at`（北京时间 `YYYY-MM-DD HH:MM:SS`）、`batch_no`、`remark`；单行文本按每行一个 code 解析 |
| CR-03 | `cdk_code` 全局唯一索引；重复码、非法行跳过并统计；已存在且为已分配/已作废/已过期的码不得重新放回可用池 |
| CR-04 | CDK 状态：`available`（可用）、`allocated`（已分配）、`void`（已作废）、`expired`（过期）；分配时忽略并作废过期码 |
| CR-05 | 原子分配：SQLite 事务内条件更新（`UPDATE cdk_codes SET status='allocated', order_id=? WHERE id=(SELECT id FROM cdk_codes WHERE product_id=? AND status='available' AND (expires_at IS NULL OR expires_at > now) ORDER BY id LIMIT 1)` 并校验影响行数，失败重试），保证一码一单、一单一码 |
| CR-06 | 后台展示各商品可用 CDK 数量，低于阈值（默认 10，可配置）标记预警 |
| CR-07 | 后台支持对 `待补货` 订单手动触发分配/补发，操作写审计日志 |
| CR-08 | 支持手动作废可用 CDK、查看 CDK 绑定订单 |

### 4.4 后台管理（admin-frontend）

| 编号 | 需求 |
| ---- | ---- |
| AR-01 | 商品管理：新增/编辑/上下架、名称、价格、分类、描述、排序（挂到现有模块菜单 children 下，不新增一级菜单） |
| AR-02 | 订单管理：列表按订单号/玩家/状态筛选，详情展示支付信息、CDK、支付通知日志 |
| AR-03 | CDK 库存页：导入、按商品查看数量与预警、批次列表、手动作废、待补货订单补发 |
| AR-04 | 日志查询：支付通知日志、CDK 导入日志、操作审计日志 |
| AR-05 | 管理员鉴权复用现有后台登录体系 |

### 4.5 游戏内 CDK 插件约定（外部实现）

- 生成密码学随机 CDK（建议 ≥ 16 位字母数字，避免易混淆字符）。
- 导出文件格式与 CR-02 一致，至少含 `code`，可选 `expires_at`、`batch_no`。
- 核销须原子条件更新，一次性使用，记录兑换玩家 UUID、时间、结果。
- 支持失败尝试次数限制（建议 10 次/10 分钟临时封禁）。

---

## 5. 数据模型（SQLite，后端 DB snake_case，对外 JSON camelCase）

| 表 | 关键字段 |
| -- | -------- |
| `shop_products` | `id`、`name`、`category`、`description`、`price`（存分或 Decimal 字符串）、`is_published`（0/1）、`sort_order`、`created_at`、`updated_at` |
| `shop_orders` | `id`、`out_trade_no`（唯一）、`user_id`、`product_id`、`product_name`（快照）、`amount`、`status`（`pending_payment`/`paid_pending_assign`/`delivered`/`pending_restock`/`cancelled`）、`pay_type`、`trade_no`（平台订单号）、`paid_at`、`cdk_id`、`created_at`、`updated_at` |
| `shop_cdk_codes` | `id`、`code`（唯一）、`product_id`、`status`、`order_id`（唯一，可空）、`expires_at`、`batch_no`、`remark`、`imported_by`、`imported_at`、`allocated_at` |
| `shop_pay_notify_logs` | `id`、`out_trade_no`、`raw_params`（JSON 文本）、`sign_valid`、`result`、`message`、`created_at` |
| `shop_cdk_import_logs` | `id`、`product_id`、`filename`、`operator_id`、`total_count`、`success_count`、`duplicate_count`、`invalid_count`、`detail`、`created_at` |
| `shop_audit_logs` | `id`、`operator_id`、`action`、`target_type`、`target_id`、`detail`、`created_at` |

订单状态说明：
- `pending_payment` 待支付
- `paid_pending_assign` 已支付待分配（过渡态，同一事务内尽量直接流转）
- `delivered` 已发放 CDK（MVP 终态）
- `pending_restock` 待补货
- `cancelled` 已取消（仅未支付订单，MVP 可仅后台操作）

约束：`out_trade_no` 唯一；`cdk_code` 唯一；`shop_cdk_codes.order_id` 唯一；已分配/作废/过期码不得进入可用池。

---

## 6. 接口清单（统一 `/api` 前缀，包络 `{code, message, data}`）

### 6.1 前台

| 方法 | 路径 | 说明 |
| ---- | ---- | ---- |
| GET | `/api/shop/products` | 上架商品列表 |
| GET | `/api/shop/products/{id}` | 商品详情（含可用库存状态） |
| POST | `/api/shop/orders` | 创建订单（body：`productId`、可选 `payType`），返回订单与支付表单信息 |
| GET | `/api/shop/orders` | 当前用户订单列表 |
| GET | `/api/shop/orders/{outTradeNo}` | 订单详情（仅本人；已发放才返回 `cdkCode`） |

### 6.2 支付回调

| 方法 | 路径 | 说明 |
| ---- | ---- | ---- |
| GET | `/api/pay/notify` | 快跑云异步通知（无鉴权，验签处理，返回纯文本 `success`/`fail`，**不使用响应包络**） |

> 该路径是项目仅有的包络例外之一，需在 API 契约文档与 nginx 路由中显式登记。

### 6.3 后台（复用 admin 鉴权）

| 方法 | 路径 | 说明 |
| ---- | ---- | ---- |
| GET/POST/PUT | `/api/admin/shop/products` | 商品 CRUD、上下架 |
| GET | `/api/admin/shop/orders` | 订单列表/详情（筛选） |
| POST | `/api/admin/shop/orders/{id}/assign` | 待补货订单手动补发 |
| POST | `/api/admin/shop/cdk/import` | 上传导入 CDK（FormData） |
| GET | `/api/admin/shop/cdk` | CDK 库存/列表（按商品、状态筛选） |
| POST | `/api/admin/shop/cdk/{id}/void` | 作废 CDK |
| GET | `/api/admin/shop/logs/pay-notify` | 支付通知日志 |
| GET | `/api/admin/shop/logs/cdk-import` | 导入日志 |

---

## 7. 安全与可靠性

- 商户私钥、平台公钥只存后端 `.env` 或服务器密钥文件，不进仓库、不下发前端、不打日志明文。
- 异步通知：验签（使用平台公钥）→ 校验 `pid` → 校验 `out_trade_no` 存在 → 校验 `money` 与订单金额一致 → 校验 `trade_status=TRADE_SUCCESS` → 幂等处理。
- 通知日志记录原始参数、验签结果、处理结果，便于排查；日志中不记录密钥。
- 订单详情、CDK 展示必须登录且校验 `user_id` 归属，禁止仅凭订单号遍历。
- 后台导入/作废/补发写审计日志；上传文件仅存服务端非 Web 目录或解析后丢弃，限制大小与类型。
- SQLite 分配使用事务/条件更新，启用并发测试验证不重复分配。
- CDK 导入时文件编码强制 UTF-8，解析失败整行跳过并计数。

---

## 8. 验收标准（MVP）

| 编号 | 验收项 |
| ---- | ------ |
| AV-01 | 玩家登录后可下单并跳转快跑云 V2 支付页（表单含 `sign`、`sign_type=RSA`、`timestamp`） |
| AV-02 | 支付成功后异步通知验签通过，订单变为 `已发放 CDK` 且展示唯一 CDK |
| AV-03 | 同一通知重复推送多次，只分配一枚 CDK，均返回 `success` |
| AV-04 | 篡改金额/签名/pid 的通知被拒绝并记录日志，返回非 `success` |
| AV-05 | `return_url` 回跳仅展示订单页，不改变订单状态 |
| AV-06 | 导入含重复码文件：重复码跳过，已分配/作废码不恢复为可用，生成导入报告 |
| AV-07 | CDK 池为空或全部过期时订单进入 `待补货`，不展示空码；补导入后可手动补发成功 |
| AV-08 | 过期 CDK 不会被分配 |
| AV-09 | 非本人访问他人订单返回 403/404，无法看到 CDK |
| AV-10 | 并发分配测试中同一 CDK 不会分配给两个订单 |
| AV-11 | 后台可查询订单、支付通知日志、CDK 导入日志，操作有审计记录 |
| AV-12 | 前台/后台页面通过浅色+深色主题及移动端适配检查 |

---

## 9. 待确认事项（开发/联调前）

1. 快跑云商户后台获取 `pid`、商户私钥、平台公钥；确认 `sign` 字段编码格式（Base64）与官方 PHP SDK V2.0 一致。
2. 确认实际可用支付方式（`alipay` / `wxpay`）及是否默认走收银台（不传 `type`）。
3. 确认生产 `notify_url` 与 `return_url` 的域名与路径（HTTPS），以及通知重试策略。
4. 确认官网账号与游戏角色 UUID 的绑定方式（MVP 可暂不强制绑定，仅记录官网用户）。
5. 确认 CDK 插件导出格式是否可固定为 CSV（`code,expires_at,batch_no,remark`）及库存预警阈值。
6. 确认商品类型与定价；MVP 商品仅支持单商品单订单、不合并支付。

---

## 10. 里程碑（建议）

1. **M1 数据与后台基础**：商品、CDK 导入、订单/日志表与后台页面。
2. **M2 支付联调**：V2 签名/验签模块、发起支付、异步通知、小额联调（沙箱或 0.01 元实测）。
3. **M3 分配闭环**：事务分配、待补货、手动补发、并发测试。
4. **M4 验收与上线**：验收清单、主题/移动端检查、上线配置与日志监控。
