import { http } from "@/utils/http";

/** 平台模型类型：只有对话 / 向量两类（不存在 both） */
export type ModelType = "chat" | "embed";

/** DeepSeek 原生思考档位：off / low / high / max（high 为默认均衡档，对应「中」） */
export type ReasoningEffort = "off" | "low" | "high" | "max";

/** 对话模型参数（对应 ModelConfigOut.param 的 chat 分支） */
export type ChatModelParam = {
  contextWindow: number;
  maxOutputTokens: number;
  reasoningEffort: ReasoningEffort;
  extraBody: Record<string, any>;
};

/** 向量模型参数（对应 ModelConfigOut.param 的 embed 分支） */
export type EmbedModelParam = {
  dimension: number;
};

export type ModelConfigParam = ChatModelParam | EmbedModelParam;

/** 模型提供商（ProviderOut：apiKey 明文永不下发，只有 hasApiKey 布尔） */
export type ModelProvider = {
  id: number;
  name: string;
  type: ModelType;
  baseUrl: string;
  hasApiKey: boolean;
  extraBody: Record<string, any>;
  remark: string;
  createTime: string;
  updateTime: string;
};

/** 提供商列表结果（GET /providers） */
export type ModelProviderList = {
  providers: ModelProvider[];
  count: number;
};

/** 删除结果（DELETE /providers/{id}、DELETE /configs/{id}） */
export type ModelDeleteResult = {
  id: number;
  deleted: boolean;
};

/** 新增/编辑模型提供商入参（ProviderUpsert）
 * 编辑时：省略 apiKey = 保留原 key；传空字符串 = 清除 */
export type ModelProviderInput = {
  name: string;
  type: ModelType;
  baseUrl: string;
  apiKey?: string;
  extraBody?: Record<string, any>;
  remark?: string;
};

/** 模型定义（ModelConfigOut） */
export type ModelConfig = {
  id: number;
  providerId: number;
  providerName: string;
  type: ModelType;
  model: string;
  displayName: string;
  param: ModelConfigParam;
  createTime: string;
  updateTime: string;
};

/** 模型定义列表结果（GET /configs） */
export type ModelConfigList = {
  configs: ModelConfig[];
  count: number;
};

/** 新增/编辑模型定义入参（ConfigUpsert） */
export type ModelConfigInput = {
  providerId: number;
  model: string;
  displayName: string;
  param: ModelConfigParam;
};

/** 上游网关返回的单个模型条目 */
export type RemoteModel = {
  id: string;
  name: string;
  ownedBy: string;
  reasoning: boolean;
};

/** 连通性测试结果（TestOut） */
export type ModelTestResult = {
  ok: boolean;
  message: string;
  models?: RemoteModel[];
  elapsedMs?: number;
};

/** 上游模型列表（ModelsOut） */
export type ProviderModelList = {
  models: RemoteModel[];
  count: number;
};

/** 当前选用（SelectionsOut：null 表示未选用，客服不再回退 .env） */
export type ModelSelection = {
  chatModelConfigId: number | null;
  embedModelConfigId: number | null;
  chatModelConfig: ModelConfig | null;
  embedModelConfig: ModelConfig | null;
  /** 2026-12-01：是否已选用平台模型（false = 客服将显示未配置警告且不可用） */
  chatConfigured: boolean;
  embedConfigured: boolean;
  chatDefault: { model: string; baseUrl: string };
  embedDefault: { model: string; dimension: number; baseUrl: string };
  embedPendingRebuild: boolean;
};

/** 当前选用入参（SelectionsUpsert：null = 清除回退 .env） */
export type ModelSelectionInput = {
  chatModelConfigId?: number | null;
  embedModelConfigId?: number | null;
};

// ── 提供商 ─────────────────────────────────────────────────────

export const listModelProviders = () => {
  return http.request<ModelProviderList>("get", "/api/models/providers");
};

export const createModelProvider = (data: ModelProviderInput) => {
  return http.request<ModelProvider>("post", "/api/models/providers", { data });
};

export const updateModelProvider = (id: number, data: ModelProviderInput) => {
  return http.request<ModelProvider>("put", `/api/models/providers/${id}`, { data });
};

export const deleteModelProvider = (id: number) => {
  return http.request<ModelDeleteResult>("delete", `/api/models/providers/${id}`);
};

/** 连通性测试（不落库） */
export const testModelProvider = (id: number) => {
  return http.request<ModelTestResult>("post", `/api/models/providers/${id}/test`);
};

/** 拉取该提供商上游可用模型列表 */
export const listProviderModels = (id: number) => {
  return http.request<ProviderModelList>("get", `/api/models/providers/${id}/models`);
};

// ── 模型定义 ───────────────────────────────────────────────────

export const listModelConfigs = (params?: {
  providerType?: ModelType;
  providerId?: number;
}) => {
  return http.request<ModelConfigList>(
    "get",
    "/api/models/configs",
    params ? { params } : undefined
  );
};

export const createModelConfig = (data: ModelConfigInput) => {
  return http.request<ModelConfig>("post", "/api/models/configs", { data });
};

export const updateModelConfig = (id: number, data: ModelConfigInput) => {
  return http.request<ModelConfig>("put", `/api/models/configs/${id}`, { data });
};

export const deleteModelConfig = (id: number) => {
  return http.request<ModelDeleteResult>("delete", `/api/models/configs/${id}`);
};

// ── 当前选用 ───────────────────────────────────────────────────

export const getModelSelections = () => {
  return http.request<ModelSelection>("get", "/api/models/selections");
};

export const updateModelSelections = (data: ModelSelectionInput) => {
  return http.request<ModelSelection>("put", "/api/models/selections", { data });
};
