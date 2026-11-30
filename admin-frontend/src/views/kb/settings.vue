<script setup lang="ts">
import { ref, computed, watch, onMounted, onUnmounted } from "vue";
import { useRoute } from "vue-router";
import { ElMessage, ElMessageBox } from "element-plus";
import { Plus, Refresh, Delete, Connection } from "@element-plus/icons-vue";
import {
  listModelProviders,
  createModelProvider,
  updateModelProvider,
  deleteModelProvider,
  testModelProvider,
  listProviderModels,
  listModelConfigs,
  createModelConfig,
  updateModelConfig,
  deleteModelConfig,
  getModelSelections,
  updateModelSelections
} from "@/api/model";
import {
  getKBStats,
  precheckKBEmbed,
  startKBRebuild,
  getKBRebuildProgress,
  rollbackKBRebuild
} from "@/api/kb";
import type {
  KBStats,
  KBEmbedPrecheck,
  KBRebuildProgress
} from "@/api/kb";
import type {
  ModelProvider,
  ModelProviderInput,
  ModelConfig,
  ModelConfigInput,
  ModelSelection,
  RemoteModel,
  ModelType,
  ReasoningEffort
} from "@/api/model";

// 客服设置（FLPR-85）：平台级模型管理
// - 模型提供商：chat / embed 两类，apiKey 只写不读（列表仅下发 hasApiKey），编辑留空 = 保留原 key
// - 模型定义：参数表单按提供商类型渲染；更改向量维度会触发全量重建提示（重建本身由 FLPR-22 实现）
// - 当前选用：null = 清除覆盖、回退 .env 默认；保存后即时生效

// ── 窄屏适配（沿用 list.vue / tree.vue 的 isNarrow 口径） ──────
const isNarrow = ref(false);
const mqNarrow = window.matchMedia("(max-width: 768px)");
const onNarrow = (e: MediaQueryListEvent | MediaQueryList) => (isNarrow.value = e.matches);

// ── 列表 / 加载状态 ────────────────────────────────────────────
const providers = ref<ModelProvider[]>([]);
const configs = ref<ModelConfig[]>([]);
const selection = ref<ModelSelection | null>(null);
const providersLoading = ref(false);
const configsLoading = ref(false);
const selectionLoading = ref(false);
const loading = computed(
  () => providersLoading.value || configsLoading.value || selectionLoading.value
);

const fetchProviders = async () => {
  providersLoading.value = true;
  try {
    const r = await listModelProviders();
    providers.value = r.providers || [];
  } catch (e: any) {
    ElMessage.error(e.message || "获取模型提供商失败");
  } finally {
    providersLoading.value = false;
  }
};

const fetchConfigs = async () => {
  configsLoading.value = true;
  try {
    const r = await listModelConfigs();
    configs.value = r.configs || [];
  } catch (e: any) {
    ElMessage.error(e.message || "获取模型定义失败");
  } finally {
    configsLoading.value = false;
  }
};

const fetchSelection = async () => {
  selectionLoading.value = true;
  try {
    selection.value = await getModelSelections();
    chatSelectionId.value = selection.value.chatModelConfigId;
    embedSelectionId.value = selection.value.embedModelConfigId;
  } catch (e: any) {
    ElMessage.error(e.message || "获取当前选用失败");
  } finally {
    selectionLoading.value = false;
  }
};

const fetchAll = async () => {
  await Promise.all([fetchProviders(), fetchConfigs(), fetchSelection()]);
};

const chatProviders = computed(() => providers.value.filter(p => p.type === "chat"));
const embedProviders = computed(() => providers.value.filter(p => p.type === "embed"));
const chatConfigs = computed(() => configs.value.filter(c => c.type === "chat"));
const embedConfigs = computed(() => configs.value.filter(c => c.type === "embed"));

const typeLabel = (type: ModelType) => (type === "chat" ? "对话" : "向量");
const configOptionLabel = (c: ModelConfig) => `${c.displayName}（${c.model}）`;

const reasoningOptions: Array<{ value: ReasoningEffort; label: string }> = [
  { value: "off", label: "关闭" },
  { value: "low", label: "低" },
  { value: "high", label: "高（默认·中）" },
  { value: "max", label: "最高" }
];

const paramSummary = (row: ModelConfig): string => {
  if ("dimension" in row.param) return `维度 ${row.param.dimension}`;
  const p = row.param;
  const effort = reasoningOptions.find(o => o.value === p.reasoningEffort)?.label || p.reasoningEffort;
  return `上下文 ${p.contextWindow} · 输出上限 ${p.maxOutputTokens} · 思考 ${effort}`;
};

/** JSON 文本区 → 对象：空文本 = {}；非法 / 非对象 = null 并提示 */
const parseJsonObject = (text: string, label: string): Record<string, any> | null => {
  const t = text.trim();
  if (!t) return {};
  try {
    const parsed = JSON.parse(t);
    if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
      ElMessage.warning(`${label}必须是 JSON 对象`);
      return null;
    }
    return parsed as Record<string, any>;
  } catch {
    ElMessage.warning(`${label}不是合法 JSON`);
    return null;
  }
};

/** 正整数校验：el-input-number 清空时会变成 undefined，必须显式拦截 */
const positiveInt = (value: unknown, label: string): number | null => {
  const n = Number(value);
  if (!Number.isFinite(n) || n <= 0) {
    ElMessage.warning(`${label}必须大于 0`);
    return null;
  }
  return Math.floor(n);
};

// ── 1. 模型提供商 ──────────────────────────────────────────────
const providerDialogVisible = ref(false);
const editingProviderId = ref<number | null>(null);
const providerSaving = ref(false);
const providerName = ref("");
const providerType = ref<string>("chat");
const providerBaseUrl = ref("");
const providerApiKey = ref("");
const providerExtraText = ref("");
const providerRemark = ref("");

const openProviderCreate = () => {
  editingProviderId.value = null;
  providerName.value = "";
  providerType.value = "chat";
  providerBaseUrl.value = "";
  providerApiKey.value = "";
  providerExtraText.value = "";
  providerRemark.value = "";
  providerDialogVisible.value = true;
};

const openProviderEdit = (row: ModelProvider) => {
  editingProviderId.value = row.id;
  providerName.value = row.name;
  providerType.value = row.type;
  providerBaseUrl.value = row.baseUrl;
  providerApiKey.value = ""; // 明文永不下发：留空 = 保留原 key
  providerExtraText.value = JSON.stringify(row.extraBody || {}, null, 2);
  providerRemark.value = row.remark || "";
  providerDialogVisible.value = true;
};

const saveProvider = async () => {
  if (!providerName.value.trim()) {
    ElMessage.warning("请填写提供商名称");
    return;
  }
  if (!providerBaseUrl.value.trim()) {
    ElMessage.warning("请填写 Base URL");
    return;
  }
  const extraBody = parseJsonObject(providerExtraText.value, "额外请求体");
  if (extraBody === null) return;

  const payload: ModelProviderInput = {
    name: providerName.value.trim(),
    type: providerType.value as ModelType,
    baseUrl: providerBaseUrl.value.trim(),
    extraBody,
    remark: providerRemark.value.trim()
  };
  // 编辑留空 = 不传该字段（保留原 key）；填写才覆盖。新增时为空则不带 key。
  if (providerApiKey.value) payload.apiKey = providerApiKey.value;

  providerSaving.value = true;
  try {
    if (editingProviderId.value === null) {
      await createModelProvider(payload);
      ElMessage.success("提供商已新增");
    } else {
      await updateModelProvider(editingProviderId.value, payload);
      ElMessage.success("提供商已保存");
    }
    providerDialogVisible.value = false;
    await Promise.all([fetchProviders(), fetchConfigs()]);
  } catch (e: any) {
    ElMessage.error(e.message || "保存提供商失败");
  } finally {
    providerSaving.value = false;
  }
};

const onDeleteProvider = (row: ModelProvider) => {
  ElMessageBox.confirm(
    `删除「${row.name}」后引用它的模型定义将失效，确定删除？`,
    "删除模型提供商",
    { type: "warning", confirmButtonText: "删除", cancelButtonText: "取消" }
  )
    .then(async () => {
      try {
        await deleteModelProvider(row.id);
        ElMessage.success("删除成功");
        await fetchAll();
      } catch (e: any) {
        ElMessage.error(e.message || "删除失败");
      }
    })
    .catch(() => {});
};

// ── 连通性测试 / 上游模型列表弹窗 ──────────────────────────────
type ResultPayload = {
  ok?: boolean;
  message?: string;
  models?: RemoteModel[];
  count?: number;
  elapsedMs?: number;
};

const resultDialogVisible = ref(false);
const resultMode = ref<"test" | "models">("test");
const resultTitle = ref("");
const resultLoading = ref(false);
const result = ref<ResultPayload | null>(null);
const resultProviderId = ref<number | null>(null);

const showResult = async (row: ModelProvider, mode: "test" | "models") => {
  resultMode.value = mode;
  resultTitle.value = mode === "test" ? `连通性测试 · ${row.name}` : `模型列表 · ${row.name}`;
  resultProviderId.value = row.id;
  result.value = null;
  resultDialogVisible.value = true;
  resultLoading.value = true;
  try {
    result.value =
      mode === "test" ? await testModelProvider(row.id) : await listProviderModels(row.id);
  } catch (e: any) {
    result.value = {
      ok: false,
      message: e.message || (mode === "test" ? "测试失败" : "获取模型列表失败")
    };
  } finally {
    resultLoading.value = false;
  }
};

// 上游模型 → 新建配置弹窗：预填 providerId / model / displayName
const useRemoteModel = (m: RemoteModel) => {
  const pid = resultProviderId.value;
  if (!pid) return;
  resultDialogVisible.value = false;
  openConfigCreate({ providerId: pid, model: m.id, displayName: m.name || m.id });
};

// ── 2. 模型定义 ────────────────────────────────────────────────
const configDialogVisible = ref(false);
const editingConfigId = ref<number | null>(null);
const configSaving = ref(false);
const configType = ref<string>("chat"); // 提供商筛选类型
const configProviderId = ref<number | null>(null);
const configModel = ref("");
const configDisplayName = ref("");
const chatContextWindow = ref(128000);
const chatMaxOutputTokens = ref(4096);
const chatReasoningEffort = ref<string>("high");
const chatExtraText = ref("");
const embedDimension = ref(1024);

const configProviderOptions = computed(() =>
  providers.value.filter(p => p.type === configType.value)
);
/** 参数表单按「已选提供商」的类型渲染（未选时用类型单选的兜底） */
const configParamType = computed<ModelType>(() => {
  const fromProvider = providers.value.find(p => p.id === configProviderId.value)?.type;
  return (fromProvider || configType.value || "chat") as ModelType;
});

// 切换类型时丢弃不匹配的提供商选择
watch(configType, () => {
  if (!configProviderOptions.value.some(p => p.id === configProviderId.value)) {
    configProviderId.value = null;
  }
});

const openConfigCreate = (prefill?: {
  providerId: number;
  model: string;
  displayName?: string;
}) => {
  editingConfigId.value = null;
  configType.value = prefill
    ? (providers.value.find(p => p.id === prefill.providerId)?.type || "chat")
    : "chat";
  configProviderId.value = prefill?.providerId ?? null;
  configModel.value = prefill?.model ?? "";
  configDisplayName.value = prefill?.displayName ?? prefill?.model ?? "";
  chatContextWindow.value = 128000;
  chatMaxOutputTokens.value = 4096;
  chatReasoningEffort.value = "high";
  chatExtraText.value = "";
  embedDimension.value = 1024;
  configDialogVisible.value = true;
};

const openConfigEdit = (row: ModelConfig) => {
  editingConfigId.value = row.id;
  configType.value = row.type;
  configProviderId.value = row.providerId;
  configModel.value = row.model;
  configDisplayName.value = row.displayName;
  if ("contextWindow" in row.param) {
    chatContextWindow.value = row.param.contextWindow;
    chatMaxOutputTokens.value = row.param.maxOutputTokens;
    chatReasoningEffort.value = row.param.reasoningEffort;
    chatExtraText.value = JSON.stringify(row.param.extraBody || {}, null, 2);
  } else {
    embedDimension.value = row.param.dimension;
  }
  configDialogVisible.value = true;
};

const saveConfig = async () => {
  if (!configProviderId.value) {
    ElMessage.warning("请选择模型提供商");
    return;
  }
  if (!configModel.value.trim()) {
    ElMessage.warning("请填写模型 ID");
    return;
  }
  if (!configDisplayName.value.trim()) {
    ElMessage.warning("请填写展示名称");
    return;
  }

  let param: ModelConfigInput["param"];
  if (configParamType.value === "embed") {
    const dimension = positiveInt(embedDimension.value, "向量维度");
    if (dimension === null) return;
    param = { dimension };
  } else {
    const contextWindow = positiveInt(chatContextWindow.value, "上下文窗口");
    if (contextWindow === null) return;
    const maxOutputTokens = positiveInt(chatMaxOutputTokens.value, "最大输出 tokens");
    if (maxOutputTokens === null) return;
    const extraBody = parseJsonObject(chatExtraText.value, "额外请求体");
    if (extraBody === null) return;
    param = {
      contextWindow,
      maxOutputTokens,
      reasoningEffort: chatReasoningEffort.value as ReasoningEffort,
      extraBody
    };
  }

  const payload: ModelConfigInput = {
    providerId: configProviderId.value,
    model: configModel.value.trim(),
    displayName: configDisplayName.value.trim(),
    param
  };

  configSaving.value = true;
  try {
    if (editingConfigId.value === null) {
      await createModelConfig(payload);
      ElMessage.success("模型定义已新增");
    } else {
      await updateModelConfig(editingConfigId.value, payload);
      ElMessage.success("模型定义已保存");
    }
    configDialogVisible.value = false;
    await Promise.all([fetchConfigs(), fetchSelection()]);
  } catch (e: any) {
    ElMessage.error(e.message || "保存模型定义失败");
  } finally {
    configSaving.value = false;
  }
};

const onDeleteConfig = (row: ModelConfig) => {
  ElMessageBox.confirm(
    `删除「${row.displayName}」？已选用该配置的场合会自动回退 .env。`,
    "删除模型定义",
    { type: "warning", confirmButtonText: "删除", cancelButtonText: "取消" }
  )
    .then(async () => {
      try {
        await deleteModelConfig(row.id);
        ElMessage.success("删除成功");
        await Promise.all([fetchConfigs(), fetchSelection()]);
      } catch (e: any) {
        ElMessage.error(e.message || "删除失败");
      }
    })
    .catch(() => {});
};

// ── 3. 当前选用 ────────────────────────────────────────────────
const chatSelectionId = ref<number | null>(null);
const embedSelectionId = ref<number | null>(null);
const savingSelection = ref(false);

/** el-select 清空会给出 undefined / ''：统一转成 null = 清除、回退 .env */
const normalizeId = (value: unknown): number | null => {
  if (value === null || value === undefined || value === "") return null;
  const n = Number(value);
  return Number.isFinite(n) && n > 0 ? n : null;
};

const saveSelection = async () => {
  savingSelection.value = true;
  try {
    selection.value = await updateModelSelections({
      chatModelConfigId: normalizeId(chatSelectionId.value),
      embedModelConfigId: normalizeId(embedSelectionId.value)
    });
    chatSelectionId.value = selection.value.chatModelConfigId;
    embedSelectionId.value = selection.value.embedModelConfigId;
    ElMessage.success("当前选用已保存，即时生效");
  } catch (e: any) {
    ElMessage.error(e.message || "保存当前选用失败");
  } finally {
    savingSelection.value = false;
  }
};

// ── FLPR-22：tab 拆分 + 嵌入模型引导式全量重建 ───────────────────
const route = useRoute();
const activeTab = ref<"chat" | "embed">(route.query.tab === "embed" ? "embed" : "chat");
const kbStats = ref<KBStats | null>(null);
const statsLoading = ref(false);

const fetchStats = async () => {
  statsLoading.value = true;
  try {
    kbStats.value = await getKBStats();
  } catch (e: any) {
    ElMessage.error(e.message || "获取知识库统计失败");
  } finally {
    statsLoading.value = false;
  }
};

// 候选配置：优先选用已配置的 embed 模型定义；内联字段只用于未落库预检
const embedCandidateId = ref<number | null>(null);
const embedCandidateModel = ref("");
const embedCandidateBaseUrl = ref("");
const embedCandidateApiKey = ref("");
const embedCandidateDimension = ref(1024);

watch(embedCandidateId, id => {
  const cfg = embedConfigs.value.find(c => c.id === id);
  if (!cfg) return;
  embedCandidateModel.value = cfg.model;
  embedCandidateDimension.value =
    "dimension" in cfg.param ? Number((cfg.param as { dimension: number }).dimension) : 1024;
  embedCandidateBaseUrl.value =
    providers.value.find(p => p.id === cfg.providerId)?.baseUrl || "";
  embedCandidateApiKey.value = ""; // 明文永不下发：留空 = 用已保存密钥
});

const precheckResult = ref<KBEmbedPrecheck | null>(null);
const prechecking = ref(false);
const rebuildRemark = ref("");
const rebuildStarting = ref(false);
const rebuildPhase = ref<"idle" | "precheck" | "confirm" | "rebuilding" | "done">("idle");

const candidatePayload = () => ({
  configId: embedCandidateId.value || undefined,
  model: embedCandidateModel.value.trim(),
  baseUrl: embedCandidateBaseUrl.value.trim(),
  apiKey: embedCandidateApiKey.value.trim() || undefined,
  dimension: embedCandidateDimension.value
});

const diffRows = computed(() => [
  {
    label: "库内记录",
    model: kbStats.value?.embedModel || "—",
    dimension: kbStats.value?.embedDim ?? "—"
  },
  {
    label: "当前生效",
    model: kbStats.value?.effectiveEmbedModel || "—",
    dimension: kbStats.value?.effectiveEmbedDim ?? "—"
  },
  {
    label: "候选配置",
    model: embedCandidateModel.value || "—",
    dimension: embedCandidateDimension.value || "—"
  }
]);

const statusLabel = (status: string) =>
  ({
    idle: "未开始",
    running: "重建中",
    succeeded: "已完成",
    failed: "失败",
    rolled_back: "已回滚"
  }[status] || status);

const statusTagType = (status: string) =>
  status === "succeeded" ? "success" : status === "failed" ? "danger" : status === "running" ? "warning" : "info";

const runPrecheck = async () => {
  prechecking.value = true;
  precheckResult.value = null;
  try {
    precheckResult.value = await precheckKBEmbed(candidatePayload());
    if (!precheckResult.value.ok) {
      ElMessage.error(precheckResult.value.message || "预检未通过");
    }
  } catch (e: any) {
    ElMessage.error(e.message || "预检失败");
  } finally {
    prechecking.value = false;
  }
};

const progress = ref<KBRebuildProgress | null>(null);
const currentJobId = ref("");
const runningPage = ref(1);
const queuedPage = ref(1);
let pollTimer: ReturnType<typeof setInterval> | undefined;

const stopPolling = () => {
  if (pollTimer) {
    clearInterval(pollTimer);
    pollTimer = undefined;
  }
};

const fetchProgress = async () => {
  try {
    const res = await getKBRebuildProgress({
      jobId: currentJobId.value || undefined,
      runningPage: runningPage.value,
      queuedPage: queuedPage.value,
      pageSize: 10
    });
    progress.value = res;
    if (res.hasJob && res.jobId) currentJobId.value = res.jobId;
    if (res.status !== "running") {
      stopPolling();
      rebuildPhase.value = res.status === "succeeded" || res.status === "failed" ? "done" : "idle";
      await Promise.all([fetchStats(), fetchSelection()]);
    }
  } catch {
    // 轮询失败不打断操作；重建结束时会再拉一次
  }
};

const startPolling = (jobId?: string) => {
  stopPolling();
  if (jobId) currentJobId.value = jobId;
  fetchProgress();
  pollTimer = setInterval(fetchProgress, 2000);
};

/** 预检（不落库）→ 二次确认 → 备份 → 异步重建 → 进度/结果 */
const saveAndRebuild = async () => {
  precheckResult.value = null;
  rebuildPhase.value = "precheck";
  prechecking.value = true;
  try {
    precheckResult.value = await precheckKBEmbed(candidatePayload());
  } catch (e: any) {
    ElMessage.error(e.message || "预检失败");
    precheckResult.value = null;
  } finally {
    prechecking.value = false;
  }
  if (!precheckResult.value?.ok) {
    rebuildPhase.value = "idle";
    ElMessage.error(precheckResult.value?.message || "预检未通过，未提交重建");
    return;
  }
  if (!precheckResult.value.dimensionMatch) {
    rebuildPhase.value = "idle";
    ElMessage.error(
      `上游真实维度 ${precheckResult.value.actualDimension} 与配置维度 ${precheckResult.value.configuredDimension} 不一致，` +
        "请先在「模型定义」中修正维度后再重建"
    );
    return;
  }

  const target = precheckResult.value;
  try {
    await ElMessageBox.confirm(
      `候选模型 ${target.model}，真实维度 ${target.actualDimension}，配置维度 ${target.configuredDimension}。` +
        `将忽略 MD5 重嵌全部 ${kbStats.value?.documentCount ?? "—"} 篇文档（含手动新增），` +
        `重建前自动备份旧索引，完成后不重启后端即恢复向量检索。确认开始？`,
      "引导式全量重建 · 二次确认",
      { type: "warning", confirmButtonText: "确认重建", cancelButtonText: "取消" }
    );
  } catch {
    rebuildPhase.value = "idle";
    return;
  }

  rebuildStarting.value = true;
  rebuildPhase.value = "confirm";
  try {
    const currentId = selection.value?.embedModelConfigId ?? null;
    const wanted = embedCandidateId.value || null;
    if (currentId !== wanted) {
      selection.value = await updateModelSelections({
        chatModelConfigId: selection.value?.chatModelConfigId ?? null,
        embedModelConfigId: wanted
      });
      chatSelectionId.value = selection.value.chatModelConfigId;
      embedSelectionId.value = selection.value.embedModelConfigId;
    }
    const res = await startKBRebuild({ remark: rebuildRemark.value });
    rebuildPhase.value = "rebuilding";
    ElMessage.success(
      res.alreadyRunning ? "已有重建任务进行中，正在接入进度" : "已提交全量重建，正在备份并重嵌"
    );
    startPolling(res.jobId);
  } catch (e: any) {
    rebuildPhase.value = "idle";
    ElMessage.error(e.message || "提交全量重建失败");
  } finally {
    rebuildStarting.value = false;
  }
};

const onRollback = async () => {
  try {
    await ElMessageBox.confirm(
      "将恢复重建前的全部切片、模型选用与配置标记，并重新触发索引热更新。确认回滚？",
      "回滚到重建前状态",
      { type: "warning", confirmButtonText: "确认回滚", cancelButtonText: "取消" }
    );
  } catch {
    return;
  }
  try {
    const res = await rollbackKBRebuild(currentJobId.value || undefined);
    ElMessage.success(res.message || "已回滚");
    await Promise.all([fetchStats(), fetchSelection(), fetchProgress()]);
  } catch (e: any) {
    ElMessage.error(e.message || "回滚失败");
  }
};

const openRebuildGuide = () => {
  activeTab.value = "embed";
};

// 嵌入 tab 内直接新增向量提供商 / 模型定义，无需切回对话 tab
const openEmbedProviderCreate = () => {
  openProviderCreate();
  providerType.value = "embed";
};
const openEmbedConfigCreate = () => {
  openConfigCreate();
  configType.value = "embed";
};

watch(activeTab, tab => {
  if (tab === "embed") {
    if (!embedCandidateId.value && selection.value?.embedModelConfigId) {
      embedCandidateId.value = selection.value.embedModelConfigId;
    }
    if (!embedCandidateModel.value) {
      embedCandidateModel.value = kbStats.value?.effectiveEmbedModel || "";
      embedCandidateBaseUrl.value =
        providers.value.find(p => p.type === "embed")?.baseUrl || "";
      embedCandidateDimension.value = kbStats.value?.effectiveEmbedDim || 1024;
    }
    fetchStats();
    fetchProgress();
  } else {
    stopPolling();
  }
});

onMounted(() => {
  onNarrow(mqNarrow);
  mqNarrow.addEventListener("change", onNarrow);
  fetchAll().then(() => {
    embedCandidateId.value = selection.value?.embedModelConfigId ?? null;
    if (route.query.tab === "embed") {
      fetchStats();
      fetchProgress();
    }
  });
});
onUnmounted(() => {
  mqNarrow.removeEventListener("change", onNarrow);
  stopPolling();
});
</script>

<template>
  <div class="model-settings">
    <el-alert
      type="info"
      :closable="false"
      show-icon
      title="客服设置 · 平台模型管理"
      class="page-alert"
    >
      统一维护模型提供商、模型定义与当前选用。提供商的 API Key 只写不读（编辑留空即保留原 key）；
      「当前选用」留空即回退 `.env` 默认配置，保存后下一次对话即时生效。
    </el-alert>

    <div class="toolbar">
      <span class="toolbar-hint">平台级配置 · 管理员可见</span>
      <el-button :icon="Refresh" :loading="loading" @click="fetchAll">刷新</el-button>
    </div>

    <el-tabs v-model="activeTab" class="kb-settings-tabs">
      <el-tab-pane label="对话模型" name="chat">
    <!-- 1. 模型提供商 -->
    <section class="model-section">
      <div class="section-head">
        <h3>
          模型提供商
          <span class="head-count">共 {{ providers.length }} · 对话 {{ chatProviders.length }} · 向量 {{ embedProviders.length }}</span>
        </h3>
        <el-button type="primary" size="small" :icon="Plus" @click="openProviderCreate">
          新增提供商
        </el-button>
      </div>
      <div class="table-wrap">
        <el-table :data="providers" border v-loading="providersLoading" min-width="760">
          <el-table-column prop="name" label="名称" min-width="140" />
          <el-table-column label="类型" width="90">
            <template #default="{ row }">
              <el-tag size="small" :type="row.type === 'chat' ? 'primary' : 'success'" effect="plain">
                {{ typeLabel(row.type) }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column label="Base URL" min-width="220" show-overflow-tooltip>
            <template #default="{ row }">
              <span class="mono">{{ row.baseUrl }}</span>
            </template>
          </el-table-column>
          <el-table-column label="API Key" width="100" align="center">
            <template #default="{ row }">
              <el-tag v-if="row.hasApiKey" size="small" type="warning">已配置</el-tag>
              <span v-else class="muted">未配置</span>
            </template>
          </el-table-column>
          <el-table-column prop="remark" label="备注" min-width="160" show-overflow-tooltip />
          <el-table-column label="操作" min-width="300" fixed="right">
            <template #default="{ row }">
              <el-button link type="primary" size="small" @click="openProviderEdit(row)">编辑</el-button>
              <el-button link type="danger" size="small" @click="onDeleteProvider(row)">删除</el-button>
              <el-button
                link
                type="primary"
                size="small"
                :icon="Connection"
                @click="showResult(row, 'test')"
              >
                测试连通性
              </el-button>
              <el-button link type="primary" size="small" @click="showResult(row, 'models')">
                获取模型列表
              </el-button>
            </template>
          </el-table-column>
        </el-table>
      </div>
      <el-empty
        v-if="!providers.length && !providersLoading"
        description="暂无模型提供商，点击「新增提供商」开始"
        :image-size="60"
      />
    </section>

    <!-- 2. 模型定义 -->
    <section class="model-section">
      <div class="section-head">
        <h3>模型定义</h3>
        <el-button type="primary" size="small" :icon="Plus" @click="openConfigCreate()">
          新增模型定义
        </el-button>
      </div>
      <div class="table-wrap">
        <el-table :data="configs" border v-loading="configsLoading" min-width="760">
          <el-table-column prop="providerName" label="提供商" min-width="140" />
          <el-table-column label="类型" width="90">
            <template #default="{ row }">
              <el-tag size="small" :type="row.type === 'chat' ? 'primary' : 'success'" effect="plain">
                {{ typeLabel(row.type) }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column label="模型 ID" min-width="180">
            <template #default="{ row }">
              <span class="mono">{{ row.model }}</span>
            </template>
          </el-table-column>
          <el-table-column prop="displayName" label="展示名称" min-width="140" />
          <el-table-column label="参数" min-width="260">
            <template #default="{ row }">
              <span class="param-summary">{{ paramSummary(row) }}</span>
            </template>
          </el-table-column>
          <el-table-column label="操作" width="130" fixed="right">
            <template #default="{ row }">
              <el-button link type="primary" size="small" @click="openConfigEdit(row)">编辑</el-button>
              <el-button link type="danger" size="small" :icon="Delete" @click="onDeleteConfig(row)" />
            </template>
          </el-table-column>
        </el-table>
      </div>
      <el-empty
        v-if="!configs.length && !configsLoading"
        description="暂无模型定义，可新增或从提供商的模型列表中快速创建"
        :image-size="60"
      />
    </section>

    <!-- 3. 当前选用 -->
    <section class="model-section" v-loading="selectionLoading">
      <div class="section-head">
        <h3>当前选用</h3>
      </div>
      <el-alert
        v-if="selection?.embedPendingRebuild"
        type="warning"
        :closable="false"
        show-icon
        title="向量模型配置已变更，需要全量重建索引"
        class="rebuild-alert"
      >
        当前向量模型配置与已入库切片不一致，检索结果可能异常。全量重建由后续工单（FLPR-22）提供，本页暂不触发。
      </el-alert>
      <el-form
        :label-position="isNarrow ? 'top' : 'right'"
        :label-width="isNarrow ? 'auto' : '130px'"
      >
        <el-form-item label="对话模型配置">
          <el-select
            v-model="chatSelectionId"
            clearable
            placeholder="未配置（回退 .env）"
            class="selection-select"
          >
            <el-option
              v-for="c in chatConfigs"
              :key="c.id"
              :label="configOptionLabel(c)"
              :value="c.id"
            />
          </el-select>
          <div class="form-hint">
            .env 默认：{{ selection?.chatDefault.model || '—' }} · {{ selection?.chatDefault.baseUrl || '—' }}
          </div>
          <div class="form-hint">
            当前来源：{{ selection?.chatModelConfig ? configOptionLabel(selection.chatModelConfig) : '读取 .env' }}
          </div>
        </el-form-item>
        <el-form-item label="向量模型配置">
          <el-select
            v-model="embedSelectionId"
            clearable
            placeholder="未配置（回退 .env）"
            class="selection-select"
          >
            <el-option
              v-for="c in embedConfigs"
              :key="c.id"
              :label="configOptionLabel(c)"
              :value="c.id"
            />
          </el-select>
          <div class="form-hint">
            .env 默认：{{ selection?.embedDefault.model || '—' }} · 维度 {{ selection?.embedDefault.dimension ?? '—' }} ·
            {{ selection?.embedDefault.baseUrl || '—' }}
          </div>
          <div class="form-hint">
            当前来源：{{ selection?.embedModelConfig ? configOptionLabel(selection.embedModelConfig) : '读取 .env' }}
          </div>
        </el-form-item>
        <el-form-item>
          <el-button type="primary" :loading="savingSelection" @click="saveSelection">
            保存选用
          </el-button>
          <span class="form-hint inline">清空下拉框即清除覆盖、回退 .env 默认</span>
        </el-form-item>
      </el-form>
    </section>
      </el-tab-pane>

      <el-tab-pane label="嵌入模型" name="embed">
        <el-alert
          v-if="selection?.embedPendingRebuild || (kbStats && !kbStats.dimConsistent)"
          type="warning"
          :closable="false"
          show-icon
          title="嵌入模型配置已变更，文档尚未按新模型重建"
          class="rebuild-alert clickable-alert"
          @click="openRebuildGuide"
        >
          检索结果可能异常。点击下方「保存选用并全量重建」按候选配置重嵌全部文档（含手动新增），完成后不重启后端即恢复向量检索。
        </el-alert>

        <section class="model-section" v-loading="statsLoading">
          <div class="section-head">
            <h3>候选嵌入配置</h3>
            <span class="head-count">预检不落库 · 仅测试连通性与真实维度</span>
            <span class="embed-quick-actions">
              <el-button size="small" @click="openEmbedProviderCreate">新增向量提供商</el-button>
              <el-button size="small" @click="openEmbedConfigCreate">新增向量模型</el-button>
            </span>
          </div>
          <el-form
            :label-position="isNarrow ? 'top' : 'right'"
            :label-width="isNarrow ? 'auto' : '130px'"
          >
            <el-form-item label="向量模型定义">
              <el-select
                v-model="embedCandidateId"
                clearable
                placeholder="未配置（回退 .env）"
                class="selection-select"
              >
                <el-option
                  v-for="c in embedConfigs"
                  :key="c.id"
                  :label="configOptionLabel(c)"
                  :value="c.id"
                />
              </el-select>
              <div class="form-hint">选择已配置的向量模型，Base URL / 维度自动带出；API Key 只写不读</div>
            </el-form-item>
            <el-form-item label="模型 ID">
              <el-input v-model="embedCandidateModel" placeholder="如 BAAI/bge-m3" />
            </el-form-item>
            <el-form-item label="Base URL">
              <el-input v-model="embedCandidateBaseUrl" placeholder="https://api.example.com/v1" />
            </el-form-item>
            <el-form-item label="向量维度">
              <el-input-number
                v-model="embedCandidateDimension"
                :min="1"
                :step="128"
                controls-position="right"
                class="full-width"
              />
            </el-form-item>
            <el-form-item label="临时 API Key">
              <el-input
                v-model="embedCandidateApiKey"
                type="password"
                show-password
                placeholder="仅用于本次预检，不落库；留空 = 使用已保存密钥"
              />
            </el-form-item>
            <el-form-item>
              <el-button :loading="prechecking" :icon="Connection" @click="runPrecheck">
                测试连接并验证真实维度
              </el-button>
              <el-button
                type="primary"
                :loading="rebuildStarting"
                :disabled="prechecking"
                @click="saveAndRebuild"
              >
                保存选用并全量重建
              </el-button>
            </el-form-item>
          </el-form>
        </section>

        <section class="model-section">
          <div class="section-head"><h3>配置差异比对</h3></div>
          <div class="table-wrap">
            <el-table :data="diffRows" border size="small">
              <el-table-column prop="label" label="来源" width="100" />
              <el-table-column prop="model" label="嵌入模型" min-width="200" show-overflow-tooltip />
              <el-table-column prop="dimension" label="维度" width="90" />
            </el-table>
          </div>
          <div class="form-hint">
            库内记录来自最后一次重建；当前生效取平台选用（空则 .env）。模型名或维度任一不一致都不会标绿。
          </div>
        </section>

        <el-alert
          v-if="precheckResult"
          :type="precheckResult.ok ? 'success' : 'error'"
          :closable="false"
          show-icon
          :title="precheckResult.message"
          class="rebuild-alert"
        >
          <template #default>
            <div>候选模型 {{ precheckResult.model }} · {{ precheckResult.baseUrl }}</div>
            <div>
              配置维度 {{ precheckResult.configuredDimension }} · 真实维度 {{ precheckResult.actualDimension }} ·
              耗时 {{ precheckResult.latencyMs }} ms
              <el-tag v-if="precheckResult.dimensionMatch" type="success" size="small">维度一致</el-tag>
              <el-tag v-else type="danger" size="small">维度不一致</el-tag>
            </div>
          </template>
        </el-alert>

        <section class="model-section" v-if="progress?.hasJob">
          <div class="section-head">
            <h3>重建进度</h3>
            <el-tag :type="statusTagType(progress.status)" size="small">
              {{ statusLabel(progress.status) }}
            </el-tag>
          </div>
          <el-progress
            :percentage="progress.percent"
            :status="
              progress.status === 'failed'
                ? 'exception'
                : progress.status === 'succeeded'
                  ? 'success'
                  : undefined
            "
          />
          <div class="form-hint">
            已重建 {{ progress.rebuiltDocs }} / {{ progress.totalDocs }} · 失败 {{ progress.failedDocs }} ·
            当前：{{ progress.currentDoc?.title || '—' }}
          </div>

          <div class="rebuild-list-head">正在重建（{{ progress.running.total }}）</div>
          <div class="table-wrap">
            <el-table :data="progress.running.items" border size="small" v-loading="progress.status === 'running'">
              <el-table-column prop="documentId" label="ID" width="80" />
              <el-table-column prop="title" label="文档" min-width="220" show-overflow-tooltip />
              <el-table-column prop="chunkCount" label="切片数" width="90" />
              <el-table-column prop="errorMessage" label="错误" min-width="180" show-overflow-tooltip />
            </el-table>
          </div>
          <el-pagination
            v-model:current-page="runningPage"
            :page-size="10"
            :total="progress.running.total"
            layout="total, prev, pager, next"
            @current-change="fetchProgress"
          />

          <div class="rebuild-list-head">排队中（{{ progress.queued.total }}）</div>
          <div class="table-wrap">
            <el-table :data="progress.queued.items" border size="small">
              <el-table-column prop="documentId" label="ID" width="80" />
              <el-table-column prop="title" label="文档" min-width="220" show-overflow-tooltip />
              <el-table-column prop="chunkCount" label="切片数" width="90" />
            </el-table>
          </div>
          <el-pagination
            v-model:current-page="queuedPage"
            :page-size="10"
            :total="progress.queued.total"
            layout="total, prev, pager, next"
            @current-change="fetchProgress"
          />

          <el-alert
            v-if="progress.status === 'succeeded' || progress.status === 'failed'"
            :type="progress.status === 'succeeded' ? 'success' : 'error'"
            :closable="false"
            show-icon
            :title="progress.status === 'succeeded' ? '全量重建完成' : '全量重建失败'"
            class="rebuild-alert"
          >
            <template #default>
              <div>
                成功 {{ progress.result?.succeeded ?? 0 }} 篇 · 失败 {{ progress.result?.failed ?? 0 }} 篇 ·
                耗时 {{ progress.result?.durationMs ?? 0 }} ms
              </div>
              <div v-if="progress.result?.failures?.length">
                <div v-for="f in progress.result.failures" :key="f.documentId" class="failure-row">
                  {{ f.title }}：{{ f.error }}
                </div>
              </div>
              <div v-if="progress.errorMessage">{{ progress.errorMessage }}</div>
              <div v-if="progress.status === 'succeeded'">向量检索已恢复，服务端无需重启。</div>
            </template>
          </el-alert>

          <el-button
            v-if="progress.canRollback"
            type="warning"
            plain
            :loading="rebuildStarting"
            @click="onRollback"
          >
            回滚到重建前状态
          </el-button>
        </section>
      </el-tab-pane>
    </el-tabs>

    <!-- 提供商新增 / 编辑 -->
    <el-dialog
      v-model="providerDialogVisible"
      :title="editingProviderId === null ? '新增模型提供商' : '编辑模型提供商'"
      width="90%"
      class="model-dialog"
      append-to-body
      destroy-on-close
    >
      <el-form
        :label-position="isNarrow ? 'top' : 'right'"
        :label-width="isNarrow ? 'auto' : '110px'"
      >
        <el-form-item label="名称" required>
          <el-input v-model="providerName" placeholder="如 DeepSeek 主网关" />
        </el-form-item>
        <el-form-item label="类型" required>
          <el-radio-group v-model="providerType">
            <el-radio value="chat">对话（chat）</el-radio>
            <el-radio value="embed">向量（embed）</el-radio>
          </el-radio-group>
        </el-form-item>
        <el-form-item label="Base URL" required>
          <el-input v-model="providerBaseUrl" placeholder="https://api.example.com/v1" />
        </el-form-item>
        <el-form-item label="API Key">
          <el-input
            v-model="providerApiKey"
            type="password"
            show-password
            :placeholder="editingProviderId === null ? '可选，按上游网关要求填写' : '留空 = 保留原 key'"
          />
        </el-form-item>
        <el-form-item label="额外请求体">
          <el-input
            v-model="providerExtraText"
            type="textarea"
            :rows="3"
            placeholder='JSON 对象，留空视为 {}'
          />
          <div class="form-hint">必须是合法 JSON 对象，将随上游请求一起发送</div>
        </el-form-item>
        <el-form-item label="备注">
          <el-input v-model="providerRemark" placeholder="可选" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="providerDialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="providerSaving" @click="saveProvider">保存</el-button>
      </template>
    </el-dialog>

    <!-- 模型定义新增 / 编辑 -->
    <el-dialog
      v-model="configDialogVisible"
      :title="editingConfigId === null ? '新增模型定义' : '编辑模型定义'"
      width="90%"
      class="model-dialog"
      append-to-body
      destroy-on-close
    >
      <el-form
        :label-position="isNarrow ? 'top' : 'right'"
        :label-width="isNarrow ? 'auto' : '120px'"
      >
        <el-form-item label="类型" required>
          <el-radio-group v-model="configType">
            <el-radio value="chat">对话</el-radio>
            <el-radio value="embed">向量</el-radio>
          </el-radio-group>
        </el-form-item>
        <el-form-item label="提供商" required>
          <el-select
            v-model="configProviderId"
            placeholder="请选择"
            class="full-width"
          >
            <el-option
              v-for="p in configProviderOptions"
              :key="p.id"
              :label="p.name"
              :value="p.id"
            />
          </el-select>
          <div v-if="!configProviderOptions.length" class="form-hint">
            暂无{{ typeLabel(configParamType) }}类型提供商，请先在「模型提供商」中新增
          </div>
        </el-form-item>
        <el-form-item label="模型 ID" required>
          <el-input v-model="configModel" placeholder="如 deepseek-chat" />
        </el-form-item>
        <el-form-item label="展示名称" required>
          <el-input v-model="configDisplayName" placeholder="如 DeepSeek V4 Flash" />
        </el-form-item>

        <template v-if="configParamType === 'chat'">
          <el-divider content-position="left">对话参数</el-divider>
          <el-form-item label="上下文窗口">
            <el-input-number
              v-model="chatContextWindow"
              :min="1"
              :step="1000"
              controls-position="right"
              class="full-width"
            />
          </el-form-item>
          <el-form-item label="最大输出 tokens">
            <el-input-number
              v-model="chatMaxOutputTokens"
              :min="1"
              :step="512"
              controls-position="right"
              class="full-width"
            />
          </el-form-item>
          <el-form-item label="思考强度">
            <el-select v-model="chatReasoningEffort" class="full-width">
              <el-option
                v-for="o in reasoningOptions"
                :key="o.value"
                :label="o.label"
                :value="o.value"
              />
            </el-select>
          </el-form-item>
          <el-form-item label="额外请求体">
            <el-input
              v-model="chatExtraText"
              type="textarea"
              :rows="3"
              placeholder='JSON 对象，留空视为 {}'
            />
            <div class="form-hint">必须是合法 JSON 对象</div>
          </el-form-item>
        </template>
        <template v-else>
          <el-divider content-position="left">向量参数</el-divider>
          <el-form-item label="向量维度">
            <el-input-number
              v-model="embedDimension"
              :min="1"
              :step="128"
              controls-position="right"
              class="full-width"
            />
          </el-form-item>
          <div class="form-hint embed-hint">
            更改向量维度会影响已入库索引：保存配置后请到「客服设置 - 嵌入模型」tab 预检并发起全量重建。
          </div>
        </template>
      </el-form>
      <template #footer>
        <el-button @click="configDialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="configSaving" @click="saveConfig">保存</el-button>
      </template>
    </el-dialog>

    <!-- 连通性测试 / 上游模型列表结果 -->
    <el-dialog
      v-model="resultDialogVisible"
      :title="resultTitle"
      width="90%"
      class="model-dialog"
      append-to-body
      destroy-on-close
    >
      <div v-loading="resultLoading" class="result-body">
        <template v-if="result">
          <el-alert
            :type="result.ok === false ? 'error' : 'success'"
            :closable="false"
            show-icon
            :title="result.message || (result.ok === false ? '请求失败' : '请求成功')"
          />
          <div v-if="typeof result.elapsedMs === 'number'" class="form-hint">
            耗时 {{ result.elapsedMs }} ms
          </div>
          <div v-if="result.models?.length" class="result-models">
            <div class="result-models-head">
              模型列表（{{ result.count ?? result.models.length }}）
            </div>
            <div v-for="m in result.models" :key="m.id" class="result-model-row">
              <div class="model-main">
                <span class="mono">{{ m.id }}</span>
                <el-tag v-if="m.reasoning" size="small" type="success" effect="plain">可思考</el-tag>
                <span v-if="m.name && m.name !== m.id" class="model-sub">{{ m.name }}</span>
                <span v-if="m.ownedBy" class="model-sub">归属：{{ m.ownedBy }}</span>
              </div>
              <el-button size="small" type="primary" @click="useRemoteModel(m)">
                用此模型新建配置
              </el-button>
            </div>
          </div>
          <el-empty
            v-else-if="resultMode === 'models'"
            description="上游未返回任何模型"
            :image-size="60"
          />
        </template>
        <el-skeleton v-else :rows="3" animated />
      </div>
      <template #footer>
        <el-button @click="resultDialogVisible = false">关闭</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<style scoped>
.model-settings {
  padding: 4px 0;
}
.page-alert {
  margin-bottom: 16px;
}
.toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 12px;
}
.toolbar-hint {
  font-size: 12px;
  color: var(--el-text-color-secondary);
}
.model-section {
  margin-bottom: 24px;
}
.section-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 10px;
}
.section-head h3 {
  margin: 0;
  font-size: 15px;
  font-weight: 600;
  color: var(--el-text-color-primary);
}
.head-count {
  margin-left: 8px;
  font-size: 12px;
  font-weight: 400;
  color: var(--el-text-color-secondary);
}
/* 窄屏横向滚动只发生在表格容器内部，不产生页面级横向滚动 */
.table-wrap {
  width: 100%;
  overflow-x: auto;
  -webkit-overflow-scrolling: touch;
}
.form-hint {
  margin-top: 4px;
  font-size: 12px;
  line-height: 1.5;
  color: var(--el-text-color-secondary);
}
.form-hint.inline {
  margin-left: 10px;
}
.embed-hint {
  margin: 0 0 12px 120px;
}
.mono {
  font-family: var(--el-font-family-mono, monospace);
  font-size: 12px;
  word-break: break-all;
}
.muted {
  color: var(--el-text-color-secondary);
}
.param-summary {
  font-size: 12px;
  color: var(--el-text-color-regular);
}
.selection-select,
.full-width {
  width: 100%;
  max-width: 520px;
}
.rebuild-alert {
  margin-bottom: 12px;
}
.clickable-alert {
  cursor: pointer;
}
.embed-quick-actions {
  display: inline-flex;
  gap: 8px;
  flex-wrap: wrap;
}
.rebuild-list-head {
  margin: 16px 0 8px;
  font-size: 13px;
  font-weight: 600;
  color: var(--el-text-color-primary);
}
.failure-row {
  font-size: 12px;
  line-height: 1.6;
  color: var(--el-text-color-regular);
  word-break: break-all;
}
.el-pagination {
  margin-top: 8px;
  flex-wrap: wrap;
}
.result-body {
  min-height: 80px;
}
.result-models {
  margin-top: 12px;
  max-height: 360px;
  overflow-y: auto;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 6px;
}
.result-models-head {
  padding: 8px 12px;
  font-size: 13px;
  color: var(--el-text-color-secondary);
  border-bottom: 1px solid var(--el-border-color-lighter);
}
.result-model-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 8px 12px;
  border-bottom: 1px solid var(--el-border-color-lighter);
}
.result-model-row:last-child {
  border-bottom: none;
}
.model-main {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  min-width: 0;
}
.model-sub {
  font-size: 12px;
  color: var(--el-text-color-secondary);
}
@media (max-width: 768px) {
  .toolbar,
  .section-head {
    align-items: stretch;
  }
  .toolbar .el-button,
  .section-head .el-button {
    width: 100%;
    margin-left: 0;
  }
  .selection-select,
  .full-width {
    max-width: none;
  }
  .embed-hint {
    margin-left: 0;
  }
  .form-hint.inline {
    margin-left: 0;
  }
}
</style>

<style>
/* el-dialog 被 teleport 到 body：用非 scoped 样式约束最大宽度，避免窄屏铺满 */
.model-dialog.el-dialog {
  max-width: 760px;
}
</style>
