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
  deleteModelConfig
} from "@/api/model";
import type {
  ModelProvider,
  ModelProviderInput,
  ModelConfig,
  ModelConfigInput,
  RemoteModel,
  ModelType,
  ReasoningEffort
} from "@/api/model";

// 模型配置（AI设置 · FLPR-85 / 2026-11-30 菜单调整）：平台级模型资源管理，只管「有哪些模型可用」。
// - 模型提供商：chat / embed 两类，apiKey 只写不读（列表仅下发 hasApiKey），编辑留空 = 保留原 key
// - 模型列表（原「模型定义」）：参数表单按提供商类型渲染
// - 智能客服「用哪个模型」在「智能客服 - 客服设置」页；嵌入维度变更后的全量重建也在那里

// ── 窄屏适配（沿用 list.vue / tree.vue 的 isNarrow 口径） ──────
const isNarrow = ref(false);
const mqNarrow = window.matchMedia("(max-width: 768px)");
const onNarrow = (e: MediaQueryListEvent | MediaQueryList) => (isNarrow.value = e.matches);

// ── tab ────────────────────────────────────────────────────────
const activeTab = ref<"providers" | "configs">("providers");

// ── 列表 / 加载状态 ────────────────────────────────────────────
const providers = ref<ModelProvider[]>([]);
const configs = ref<ModelConfig[]>([]);
const providersLoading = ref(false);
const configsLoading = ref(false);
const loading = computed(() => providersLoading.value || configsLoading.value);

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
    ElMessage.error(e.message || "获取模型列表失败");
  } finally {
    configsLoading.value = false;
  }
};

const fetchAll = async () => {
  await Promise.all([fetchProviders(), fetchConfigs()]);
};

const chatProviders = computed(() => providers.value.filter(p => p.type === "chat"));
const embedProviders = computed(() => providers.value.filter(p => p.type === "embed"));

const typeLabel = (type: ModelType) => (type === "chat" ? "对话" : "向量");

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
    `删除「${row.name}」后引用它的模型列表配置将失效，确定删除？`,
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

// 上游模型列表搜索（id / name / ownedBy 模糊匹配，大小写不敏感）
const modelKeyword = ref("");
const filteredResultModels = computed(() => {
  const models = result.value?.models || [];
  const kw = modelKeyword.value.trim().toLowerCase();
  return kw
    ? models.filter(m =>
        [m.id, m.name, m.ownedBy].some(v => (v || "").toLowerCase().includes(kw))
      )
    : models;
});

const showResult = async (row: ModelProvider, mode: "test" | "models") => {
  resultMode.value = mode;
  resultTitle.value = mode === "test" ? `连通性测试 · ${row.name}` : `模型列表 · ${row.name}`;
  resultProviderId.value = row.id;
  result.value = null;
  modelKeyword.value = ""; // 每次打开重置搜索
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

// ── 2. 模型列表（原「模型定义」） ──────────────────────────────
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

// ── 上游模型列表（在弹窗内直接拉取，横向 tag 单选） ────────────
const remoteModels = ref<RemoteModel[]>([]);
const remoteModelsLoading = ref(false);
const remoteModelsFetched = ref(false);
const remoteModelsError = ref("");

/** 从当前选中的提供商拉取上游模型列表；结果只用于本弹窗展示与快速填入 */
const fetchRemoteModels = async () => {
  if (!configProviderId.value) {
    ElMessage.warning("请先选择模型提供商");
    return;
  }
  remoteModelsLoading.value = true;
  remoteModelsError.value = "";
  try {
    const r = await listProviderModels(configProviderId.value);
    remoteModels.value = r.models || [];
    remoteModelsFetched.value = true;
    if (!remoteModels.value.length) {
      remoteModelsError.value = "上游未返回任何模型";
    }
  } catch (e: any) {
    remoteModels.value = [];
    remoteModelsFetched.value = true;
    remoteModelsError.value = e.message || "获取模型列表失败";
  } finally {
    remoteModelsLoading.value = false;
  }
};

/** 点击模型 tag：模型 ID 回填；展示名称为空或仍是上次自动带出时，跟随新模型更新（手填的不覆盖） */
const autoDisplayName = ref("");
const pickRemoteModel = (m: RemoteModel) => {
  configModel.value = m.id;
  if (!configDisplayName.value.trim() || configDisplayName.value === autoDisplayName.value) {
    configDisplayName.value = m.name || m.id;
    autoDisplayName.value = configDisplayName.value;
  }
};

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
// 切换提供商后上游模型列表失效，清空（避免展示上一个提供商的模型）
watch(configProviderId, () => {
  remoteModels.value = [];
  remoteModelsFetched.value = false;
  remoteModelsError.value = "";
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
  remoteModels.value = [];
  remoteModelsFetched.value = false;
  remoteModelsError.value = "";
  autoDisplayName.value = "";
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
  remoteModels.value = [];
  remoteModelsFetched.value = false;
  remoteModelsError.value = "";
  autoDisplayName.value = "";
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
      ElMessage.success("模型已新增");
    } else {
      await updateModelConfig(editingConfigId.value, payload);
      ElMessage.success("模型已保存");
    }
    configDialogVisible.value = false;
    await fetchConfigs();
  } catch (e: any) {
    ElMessage.error(e.message || "保存模型失败");
  } finally {
    configSaving.value = false;
  }
};

const onDeleteConfig = (row: ModelConfig) => {
  ElMessageBox.confirm(
    `删除「${row.displayName}」？已选用该配置的场合将变为未配置，智能客服会提示模型未配置。`,
    "删除模型列表配置",
    { type: "warning", confirmButtonText: "删除", cancelButtonText: "取消" }
  )
    .then(async () => {
      try {
        await deleteModelConfig(row.id);
        ElMessage.success("删除成功");
        await fetchConfigs();
      } catch (e: any) {
        ElMessage.error(e.message || "删除失败");
      }
    })
    .catch(() => {});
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
      title="模型配置 · 平台模型管理"
      class="page-alert"
    >
      维护模型提供商与可用模型列表（API Key 只写不读，编辑留空即保留原 key）。智能客服「用哪个模型」请到「智能客服 - 客服设置」配置。
    </el-alert>

    <div class="toolbar">
      <span class="toolbar-hint">平台级配置 · 管理员可见</span>
      <el-button :icon="Refresh" :loading="loading" @click="fetchAll">刷新</el-button>
    </div>

    <el-tabs v-model="activeTab" class="kb-settings-tabs">
      <el-tab-pane label="模型提供商" name="providers">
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
      </el-tab-pane>

      <el-tab-pane label="模型列表" name="configs">
        <section class="model-section">
          <div class="section-head">
            <h3>模型列表</h3>
            <el-button type="primary" size="small" :icon="Plus" @click="openConfigCreate()">
              新增模型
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
            description="暂无模型，可新增或从提供商的模型列表中快速创建"
            :image-size="60"
          />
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

    <!-- 模型新增 / 编辑 -->
    <el-dialog
      v-model="configDialogVisible"
      :title="editingConfigId === null ? '新增模型' : '编辑模型'"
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
          <div class="model-id-row">
            <el-input v-model="configModel" placeholder="如 deepseek-chat" class="model-id-input" />
            <el-button :icon="Connection" :loading="remoteModelsLoading" @click="fetchRemoteModels">
              获取模型列表
            </el-button>
          </div>
          <div v-if="remoteModelsFetched" class="remote-models">
            <div v-if="remoteModelsError" class="form-hint">{{ remoteModelsError }}</div>
            <template v-else>
              <div class="remote-models-hint">点击选择（已选 {{ remoteModels.length }} 个，单选）</div>
              <div class="remote-model-tags">
                <el-tag
                  v-for="m in remoteModels"
                  :key="m.id"
                  :type="configModel === m.id ? 'success' : 'info'"
                  :effect="configModel === m.id ? 'dark' : 'plain'"
                  size="small"
                  class="remote-model-tag"
                  @click="pickRemoteModel(m)"
                >
                  {{ m.id }}
                </el-tag>
              </div>
            </template>
          </div>
          <div v-else-if="!configProviderId" class="form-hint">选择提供商后可拉取其可用模型列表</div>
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
            更改向量维度会影响已入库索引：保存配置后请到「智能客服 - 客服设置 - 嵌入模型」tab 预检并发起全量重建。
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
              <span>模型列表（{{ filteredResultModels.length }} / {{ result.count ?? result.models.length }}）</span>
              <el-input
                v-model="modelKeyword"
                placeholder="搜索模型 ID / 名称 / 归属"
                clearable
                size="small"
                class="model-search"
              />
            </div>
            <div v-for="m in filteredResultModels" :key="m.id" class="result-model-row">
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
            <div v-if="!filteredResultModels.length" class="result-no-match">
              没有匹配的模型，试试其他关键词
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
.model-id-row {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  width: 100%;
}
.model-id-input {
  flex: 1 1 260px;
  min-width: 0;
}
.remote-models {
  width: 100%;
  margin-top: 8px;
}
.remote-models-hint {
  font-size: 12px;
  line-height: 1.5;
  color: var(--el-text-color-secondary);
  margin-bottom: 6px;
}
.remote-model-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  max-height: 120px;
  overflow-y: auto;
}
.remote-model-tag {
  cursor: pointer;
  user-select: none;
  max-width: 260px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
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
.full-width {
  width: 100%;
  max-width: 520px;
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
  position: sticky;
  top: 0;
  z-index: 1;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 8px 12px;
  font-size: 13px;
  color: var(--el-text-color-secondary);
  background: var(--el-bg-color);
  border-bottom: 1px solid var(--el-border-color-lighter);
}
.model-search {
  width: 240px;
  max-width: 100%;
}
.result-no-match {
  padding: 24px 12px;
  text-align: center;
  font-size: 13px;
  color: var(--el-text-color-secondary);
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
  .full-width {
    max-width: none;
  }
  .embed-hint {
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
