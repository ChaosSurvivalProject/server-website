import { http } from "@/utils/http";

/** 商城模块接口封装（契约参照 backend/app/shop.py）。
 * http 层已解包 {code, message, data}，此处拿到的都是裸 data，不要在页面里再判 code。
 * 布尔语义用 int（isPublished 0=草稿/1=已发布）；金额对外是元字符串（price/amount），
 * 另有 priceCents / amountCents 分整数，提交金额一律用元字符串。
 */

// ── 通用分页 ────────────────────────────────────────────────────────

export type PagedResult<T> = {
  items: T[];
  page: number;
  pageSize: number;
  totalPages: number;
  total: number;
  hasNext: boolean;
  hasPrev: boolean;
};

// ── 商品 ────────────────────────────────────────────────────────────

export type Product = {
  id: number;
  name: string;
  category: string;
  description: string;
  /** 封面图 URL（空串=未设置） */
  coverUrl: string;
  /** 详情多图 URL 数组（最多 20 张） */
  images: string[];
  /** 元，两位小数字符串 */
  price: string;
  priceCents: number;
  /** 0=草稿（下架），1=已发布（上架） */
  isPublished: 0 | 1;
  sortOrder: number;
  createTime: string;
  updateTime: string;
  /** 仅后台列表附带 */
  availableCount?: number;
  inStock?: boolean;
  lowStock?: boolean;
};

export type ProductInput = {
  name?: string;
  category?: string;
  description?: string;
  coverUrl?: string;
  images?: string[];
  price?: string;
  isPublished?: 0 | 1;
  sortOrder?: number;
};

export type ProductPageResult = PagedResult<Product>;

// ── 订单 ────────────────────────────────────────────────────────────

/** pending_payment 待支付 / paid_pending_assign 已支付待分配 /
 * delivered 已发放 / pending_restock 待补货 / cancelled 已取消 */
export type OrderStatus =
  | "pending_payment"
  | "paid_pending_assign"
  | "delivered"
  | "pending_restock"
  | "cancelled";

export type Order = {
  id: number;
  outTradeNo: string;
  userId: number;
  username: string;
  productId: number;
  productName: string;
  /** 元，两位小数字符串 */
  amount: string;
  amountCents: number;
  status: OrderStatus;
  statusText: string;
  payType: string;
  tradeNo: string;
  /** 可能为 null 或空串 */
  paidAt: string | null;
  cdkCode: string | null;
  createTime: string;
  updateTime: string;
};

export type OrderPageResult = PagedResult<Order>;

export type PayLog = {
  id: number;
  outTradeNo: string;
  /** 原始通知参数 JSON 文本 */
  rawParams: string;
  signValid: 0 | 1;
  result: "success" | "fail";
  message: string;
  createTime: string;
};

export type OrderCdk = {
  id: number;
  code: string;
  status: string;
  statusText: string;
  batchNo: string;
  expiresAt: string | null;
  allocatedAt: string | null;
};

export type OrderDetail = {
  order: Order;
  cdk: OrderCdk | null;
  payLogs: PayLog[];
};

// ── CDK ─────────────────────────────────────────────────────────────

/** available 可用 / allocated 已分配 / void 已作废 / expired 已过期 */
export type CdkStatus = "available" | "allocated" | "void" | "expired";

export type CdkItem = {
  id: number;
  code: string;
  productId: number;
  status: CdkStatus;
  statusText: string;
  orderId: number | null;
  expiresAt: string | null;
  batchNo: string;
  remark: string;
  importedBy: number;
  importedAt: string;
  allocatedAt: string | null;
};

export type CdkStock = {
  productId: number;
  productName: string;
  availableCount: number;
  lowStock: boolean;
};

/** CDK 列表顶层除分页字段外，还附带库存汇总与预警阈值 */
export type CdkPageResult = PagedResult<CdkItem> & {
  stock: CdkStock[];
  lowStockThreshold: number;
};

export type ImportLog = {
  id: number;
  productId: number;
  filename: string;
  operatorId: number;
  totalCount: number;
  successCount: number;
  duplicateCount: number;
  invalidCount: number;
  detail: string;
  createTime: string;
};

export type ImportLogPageResult = PagedResult<ImportLog>;

export type AuditLog = {
  id: number;
  operatorId: number;
  operatorName: string;
  action: string;
  targetType: string;
  targetId: number;
  detail: string;
  createTime: string;
};

export type AuditLogPageResult = PagedResult<AuditLog>;

export type PayLogPageResult = PagedResult<PayLog>;

// ── 商品接口 ────────────────────────────────────────────────────────

/** 管理员：商品分页（keyword 按名称模糊搜索） */
/** 商品图片上传（复用公告通用上传接口，返回可直接写入 coverUrl/images 的相对 URL）。
 * ⚠️ 必须取 el-upload on-change 首参的 .raw（原生 File），且显式 multipart 头。 */
export const uploadShopImage = (file: File): Promise<string> => {
  const fd = new FormData();
  fd.append("file", file);
  return http
    .request<{ url: string }>("post", "/api/announcement/upload/image", {
      data: fd,
      headers: { "Content-Type": "multipart/form-data" }
    })
    .then(res => res.url);
};

export const getProducts = (params: {
  page?: number;
  pageSize?: number;
  keyword?: string;
}) => {
  return http.request<ProductPageResult>("get", "/api/admin/shop/products", { params });
};

/** 管理员：新增商品 */
export const createProduct = (data: ProductInput) => {
  return http.request<Product>("post", "/api/admin/shop/products", { data });
};

/** 管理员：编辑 / 上下架商品（部分更新，未传字段保持原值） */
export const updateProduct = (id: number, data: ProductInput) => {
  return http.request<Product>("put", `/api/admin/shop/products/${id}`, { data });
};

// ── 订单接口 ────────────────────────────────────────────────────────

/** 管理员：订单分页（订单号/玩家/状态筛选） */
export const getOrders = (params: {
  page?: number;
  pageSize?: number;
  outTradeNo?: string;
  username?: string;
  status?: OrderStatus | "";
}) => {
  return http.request<OrderPageResult>("get", "/api/admin/shop/orders", { params });
};

/** 管理员：订单详情（含 CDK 与支付通知日志） */
export const getOrderDetail = (id: number) => {
  return http.request<OrderDetail>("get", `/api/admin/shop/orders/${id}`);
};

/** 管理员：待补货订单手动补发（400 表示仍无可用 CDK） */
export const assignOrder = (id: number) => {
  return http.request<Order>("post", `/api/admin/shop/orders/${id}/assign`);
};

// ── CDK 接口 ────────────────────────────────────────────────────────

/** 管理员：导入 CDK（FormData 必须显式声明 multipart，否则 http 实例默认
 * application/json 会把 FormData 序列化成 JSON，后端解析不到字段直接 422）。
 * 调用方传入的必须是 el-upload on-change 首参的 .raw（原生 File，不要传 UploadFile 本身），
 * 也可直接传已 append 好 raw 文件的 FormData。 */
export const importCdk = (
  productId: number | string,
  file: File | FormData
): Promise<ImportLog> => {
  const fd =
    file instanceof FormData
      ? file
      : (() => {
          const form = new FormData();
          form.append("productId", String(productId));
          form.append("file", file);
          return form;
        })();
  return http.request<ImportLog>("post", "/api/admin/shop/cdk/import", {
    data: fd,
    timeout: 30000,
    headers: { "Content-Type": "multipart/form-data" }
  });
};

/** 管理员：下载 CDK 导入模板（UTF-8 BOM CSV，带示例行）。
 * 响应是二进制流而非业务包络，需显式 responseType=blob；
 * http 响应拦截器遇到 Blob 会直接原样返回（无 code 字段）。
 */
export const downloadCdkTemplate = () =>
  http.request<Blob>("get", "/api/admin/shop/cdk/template", {
    responseType: "blob"
  });

/** 管理员：CDK 分页（附带 stock 汇总与 lowStockThreshold） */
export const getCdkList = (params: {
  page?: number;
  pageSize?: number;
  productId?: number;
  status?: CdkStatus | "";
}) => {
  return http.request<CdkPageResult>("get", "/api/admin/shop/cdk", { params });
};

/** 管理员：手动作废可用 CDK */
export const voidCdk = (id: number) => {
  return http.request<{ id: number; code: string; status: string }>(
    "post",
    `/api/admin/shop/cdk/${id}/void`
  );
};

// ── 日志接口 ────────────────────────────────────────────────────────

/** 管理员：支付通知日志 */
export const getPayNotifyLogs = (params: {
  page?: number;
  pageSize?: number;
  outTradeNo?: string;
  result?: "success" | "fail" | "";
}) => {
  return http.request<PayLogPageResult>("get", "/api/admin/shop/logs/pay-notify", { params });
};

/** 管理员：CDK 导入日志 */
export const getCdkImportLogs = (params: {
  page?: number;
  pageSize?: number;
  productId?: number;
}) => {
  return http.request<ImportLogPageResult>("get", "/api/admin/shop/logs/cdk-import", { params });
};

/** 管理员：操作审计日志 */
export const getAuditLogs = (params: {
  page?: number;
  pageSize?: number;
  action?: string;
}) => {
  return http.request<AuditLogPageResult>("get", "/api/admin/shop/logs/audit", { params });
};
