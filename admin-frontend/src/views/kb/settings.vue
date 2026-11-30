<script setup lang="ts">
import { ref, computed, watch, onMounted, onUnmounted } from "vue";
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

onMounted(() => {
  onNarrow(mqNarrow);
  mqNarrow.addEventListener("change", onNarrow);
  fetchAll();
});
onUnmounted(() => {
  mqNarrow.removeEventListener("change", onNarrow);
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
            更改向量维度会影响已入库索引，需要全量重建（FLPR-22）。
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
