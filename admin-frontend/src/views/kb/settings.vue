<script setup lang="ts">
import { ref, computed, watch, onMounted, onUnmounted } from "vue";
import { useRoute } from "vue-router";
import { ElMessage, ElMessageBox } from "element-plus";
import { Connection } from "@element-plus/icons-vue";
import {
  listModelProviders,
  listModelConfigs,
  getModelSelections,
  updateModelSelections
} from "@/api/model";
import {
  getKBStats,
  precheckKBEmbed,
  startKBRebuild,
  getKBRebuildProgress,
  rollbackKBRebuild,
  getKBEnabled,
  setKBEnabled
} from "@/api/kb";
import type {
  KBStats,
  KBEmbedPrecheck,
  KBRebuildProgress,
  KBEnabledState
} from "@/api/kb";
import type {
  ModelProvider,
  ModelConfig,
  ModelSelection
} from "@/api/model";

// 客服设置：配置智能客服「用哪个模型」——对话模型 / 嵌入模型两个 tab。
// 模型资源本身（提供商 / 模型列表）在「AI设置 - 模型配置」维护；本页只读拉取用于下拉与预检带出。
// 嵌入模型 tab 承载引导式全量重建（预检不落库 → 二次确认 → 备份 → 异步重建 → 进度/回滚）。

// ── 窄屏适配（沿用 list.vue / tree.vue 的 isNarrow 口径） ──────
const isNarrow = ref(false);
const mqNarrow = window.matchMedia("(max-width: 768px)");
const onNarrow = (e: MediaQueryListEvent | MediaQueryList) => (isNarrow.value = e.matches);

// ── 启用开关（页面开关，即时生效；开 / 关均写 kb_settings） ──────
const kbEnabled = ref<KBEnabledState | null>(null);
const switchValue = ref(false);
const togglingEnabled = ref(false);
const fetchKBEnabled = async () => {
  try {
    kbEnabled.value = await getKBEnabled();
    switchValue.value = kbEnabled.value.enabled;
  } catch (e: any) {
    ElMessage.error(e.message || "获取客服启用状态失败");
  }
};
/** 开关变更：后端会校验模型是否已选用；关闭无需校验。成功后以返回值刷新状态。 */
const onToggleEnabled = async (val: boolean) => {
  if (togglingEnabled.value) return;
  togglingEnabled.value = true;
  try {
    const res = await setKBEnabled(val);
    kbEnabled.value = res;
    switchValue.value = res.enabled;
    ElMessage.success(val ? "智能客服已启用" : "智能客服已关闭");
    await fetchSelection(); // 刷新选用状态（警告横幅跟随）
  } catch (e: any) {
    switchValue.value = kbEnabled.value?.enabled ?? false; // 回滚到服务端真实状态
    ElMessage.error(e.message || "切换启用状态失败");
  } finally {
    togglingEnabled.value = false;
  }
};
/** 未选中模型标记（供警告横幅用）；null = 尚未加载 */
const chatMissing = computed(() => selection.value !== null && !selection.value.chatConfigured);
const embedMissing = computed(() => selection.value !== null && !selection.value.embedConfigured);

// ── 列表 / 加载状态（providers / configs 只读） ────────────────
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
    ElMessage.error(e.message || "获取模型列表失败");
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

const chatConfigs = computed(() => configs.value.filter(c => c.type === "chat"));
const embedConfigs = computed(() => configs.value.filter(c => c.type === "embed"));
const configOptionLabel = (c: ModelConfig) => `${c.displayName}（${c.model}）`;

// ── 1. 当前选用 ────────────────────────────────────────────────
const chatSelectionId = ref<number | null>(null);
const embedSelectionId = ref<number | null>(null);
const savingSelection = ref(false);

/** el-select 清空会给出 undefined / ''：统一转成 null = 清除选用 */
const normalizeId = (value: unknown): number | null => {
  if (value === null || value === undefined || value === "") return null;
  const n = Number(value);
  return Number.isFinite(n) && n > 0 ? n : null;
};

/** 对话 tab 保存：只改 chat，embed 保持原值 */
const saveChatSelection = async () => {
  savingSelection.value = true;
  try {
    selection.value = await updateModelSelections({
      chatModelConfigId: normalizeId(chatSelectionId.value),
      embedModelConfigId: selection.value?.embedModelConfigId ?? null
    });
    chatSelectionId.value = selection.value.chatModelConfigId;
    embedSelectionId.value = selection.value.embedModelConfigId;
    ElMessage.success("对话模型选用已保存，即时生效");
  } catch (e: any) {
    ElMessage.error(e.message || "保存对话模型选用失败");
  } finally {
    savingSelection.value = false;
  }
};

/** 嵌入 tab 保存：只改 embed，chat 保持原值 */
const saveEmbedSelection = async () => {
  savingSelection.value = true;
  try {
    selection.value = await updateModelSelections({
      chatModelConfigId: selection.value?.chatModelConfigId ?? null,
      embedModelConfigId: normalizeId(embedSelectionId.value)
    });
    chatSelectionId.value = selection.value.chatModelConfigId;
    embedSelectionId.value = selection.value.embedModelConfigId;
    ElMessage.success("向量模型选用已保存，即时生效");
  } catch (e: any) {
    ElMessage.error(e.message || "保存向量模型选用失败");
  } finally {
    savingSelection.value = false;
  }
};

// ── 2. tab 拆分 + 嵌入模型引导式全量重建 ───────────────────────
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

// 候选配置：优先选用已配置的 embed 模型；内联字段只用于未落库预检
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

// ── 统一进度表格：文档状态标签 + 排序 ──────────────────────────
/** 文档状态 → 中文标签 */
const docStatusLabel = (status: string) =>
  ({ running: "正在重建", queued: "排队中", succeeded: "已完成", failed: "失败" }[status] || status);

/** 文档状态 → 标签颜色（重建中=主蓝、排队中=灰、已完成=绿、失败=红） */
const docStatusTagType = (status: string) =>
  status === "running"
    ? "primary"
    : status === "queued"
      ? "info"
      : status === "succeeded"
        ? "success"
        : status === "failed"
          ? "danger"
          : "info";

/** 排序权重：正在重建 → 排队中 → 已完成 → 失败；同级按文档 ID */
const DOC_STATUS_ORDER: Record<string, number> = { running: 0, queued: 1, succeeded: 2, failed: 3 };
const sortedDocs = computed(() => {
  const docs = progress.value?.docs || [];
  return [...docs].sort(
    (a, b) =>
      (DOC_STATUS_ORDER[a.status] ?? 9) - (DOC_STATUS_ORDER[b.status] ?? 9) ||
      (a.documentId ?? 0) - (b.documentId ?? 0)
  );
});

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
        "请先在「AI设置 - 模型配置 - 模型列表」中修正维度后再重建"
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
  fetchKBEnabled();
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
      title="客服设置 · 智能客服模型选用"
      class="page-alert"
    >
      配置智能客服用哪个模型：对话模型用于聊天，嵌入模型用于知识库检索。模型需在「AI设置 - 模型配置」中先建好，保存后即时生效。
    </el-alert>

    <!-- 启用开关：页面开关，即时生效（服务端无需重启） -->
    <section class="enable-section" v-loading="togglingEnabled">
      <div class="enable-row">
        <div class="enable-meta">
          <h3>启用智能客服</h3>
          <span class="enable-desc">
            关闭后网站不显示客服入口、对话接口返回未开放；开启要求对话 / 向量模型都已选用。
            <template v-if="kbEnabled && !kbEnabled.envEnabled">服务端总开关 KB_ENABLED=0，需先在服务端开启。</template>
          </span>
        </div>
        <el-switch
          v-model="switchValue"
          :loading="togglingEnabled"
          :disabled="(kbEnabled && !kbEnabled.envEnabled) || togglingEnabled"
          @change="onToggleEnabled"
        />
      </div>
      <div v-if="kbEnabled && !kbEnabled.effective && kbEnabled.reasonHint" class="enable-status-off">
        当前实际状态：未生效（{{ kbEnabled.reasonHint }}）
      </div>
    </section>

    <!-- 未配置模型警告 -->
    <el-alert
      v-if="chatMissing || embedMissing"
      type="warning"
      :closable="false"
      show-icon
      title="模型未配置，智能客服不可用"
      class="page-alert"
    >
      <template v-if="chatMissing && embedMissing">
        对话模型与向量模型均未选用。请到「AI设置 - 模型配置」建好提供商与模型后，回到本页两个 tab 分别选用。
      </template>
      <template v-else-if="chatMissing">
        对话模型未选用。请到「AI设置 - 模型配置」建好对话模型，回到本页「对话模型」tab 选用。
      </template>
      <template v-else>
        向量模型未选用。请到「AI设置 - 模型配置」建好向量模型，回到本页「嵌入模型」tab 选用。
      </template>
    </el-alert>

    <div class="toolbar">
      <span class="toolbar-hint">平台级配置 · 管理员可见</span>
      <el-button :icon="Connection" :loading="loading" @click="fetchAll">刷新</el-button>
    </div>

    <el-tabs v-model="activeTab" class="kb-settings-tabs">
      <el-tab-pane label="对话模型" name="chat">
        <section class="model-section" v-loading="selectionLoading">
          <div class="section-head">
            <h3>对话模型选用</h3>
          </div>
          <el-form
            :label-position="isNarrow ? 'top' : 'right'"
            :label-width="isNarrow ? 'auto' : '130px'"
          >
            <el-form-item label="对话模型配置">
              <el-select
                v-model="chatSelectionId"
                clearable
                placeholder="未选用（请先到模型配置建好模型）"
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
                当前生效：{{ selection?.chatModelConfig ? configOptionLabel(selection.chatModelConfig) : '未选用 · 智能客服不可用' }}
              </div>
            </el-form-item>
            <el-form-item>
              <el-button type="primary" :loading="savingSelection" @click="saveChatSelection">
                保存对话模型
              </el-button>
              <span class="form-hint inline">清空下拉框即清除选用</span>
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

        <section class="model-section" v-loading="selectionLoading || statsLoading">
          <div class="section-head">
            <h3>向量模型选用</h3>
          </div>
          <el-form
            :label-position="isNarrow ? 'top' : 'right'"
            :label-width="isNarrow ? 'auto' : '130px'"
          >
            <el-form-item label="向量模型配置">
              <el-select
                v-model="embedSelectionId"
                clearable
                placeholder="未选用（请先到模型配置建好模型）"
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
                当前生效：{{ selection?.embedModelConfig ? configOptionLabel(selection.embedModelConfig) : '未选用 · 向量检索不可用' }}
              </div>
            </el-form-item>
            <el-form-item>
              <el-button type="primary" :loading="savingSelection" @click="saveEmbedSelection">
                保存向量模型
              </el-button>
              <span class="form-hint inline">清空下拉框即清除选用</span>
            </el-form-item>
          </el-form>
        </section>

        <section class="model-section" v-loading="statsLoading">
          <div class="section-head">
            <h3>候选嵌入配置</h3>
            <span class="head-count">预检不落库 · 仅测试连通性与真实维度</span>
          </div>
          <div class="form-hint candidate-hint">
            如需新增向量提供商 / 模型，请前往「AI设置 - 模型配置」页面维护。
          </div>
          <el-form
            :label-position="isNarrow ? 'top' : 'right'"
            :label-width="isNarrow ? 'auto' : '130px'"
          >
            <el-form-item label="向量模型">
              <el-select
                v-model="embedCandidateId"
                clearable
                placeholder="未选用（预检用，请先到模型配置建好模型）"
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
            <el-form-item label="重建备注">
              <el-input v-model="rebuildRemark" placeholder="可选，记录本次重建原因" />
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

          <!-- 统一进度表格：全部文档，按 正在重建 → 排队中 → 已完成 → 失败 排序，状态用彩色标签 -->
          <div class="table-wrap rebuild-table-wrap">
            <el-table
              :data="sortedDocs"
              border
              size="small"
              max-height="460"
              v-loading="progress.status === 'running'"
              :row-class-name="({ row }) => `rebuild-row-${row.status}`"
            >
              <el-table-column prop="documentId" label="ID" width="80" />
              <el-table-column prop="title" label="文档" min-width="240" show-overflow-tooltip />
              <el-table-column label="状态" width="110" align="center">
                <template #default="{ row }">
                  <el-tag :type="docStatusTagType(row.status)" size="small" effect="light">
                    {{ docStatusLabel(row.status) }}
                  </el-tag>
                </template>
              </el-table-column>
              <el-table-column prop="chunkCount" label="切片数" width="90" align="right" />
              <el-table-column label="错误" min-width="220" show-overflow-tooltip>
                <template #default="{ row }">
                  <span :class="{ 'error-text': row.status === 'failed' }">{{ row.errorMessage || '—' }}</span>
                </template>
              </el-table-column>
            </el-table>
          </div>
          <div class="form-hint rebuild-table-hint">
            共 {{ sortedDocs.length }} 篇 · 正在重建 {{ progress.running.total }} · 排队中 {{ progress.queued.total }} ·
            已完成 {{ progress.rebuiltDocs }} · 失败 {{ progress.failedDocs }}
          </div>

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
  </div>
</template>

<style scoped>
.model-settings {
  padding: 4px 0;
}
.page-alert {
  margin-bottom: 16px;
}
.enable-section {
  margin-bottom: 16px;
  padding: 14px 16px;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 6px;
  background: var(--el-fill-color-blank);
}
.enable-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}
.enable-meta h3 {
  margin: 0 0 4px;
  font-size: 15px;
  font-weight: 600;
  color: var(--el-text-color-primary);
}
.enable-desc {
  font-size: 12px;
  line-height: 1.5;
  color: var(--el-text-color-secondary);
}
.enable-status-off {
  margin-top: 10px;
  padding-top: 10px;
  border-top: 1px dashed var(--el-border-color-lighter);
  font-size: 12px;
  color: var(--el-color-danger);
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
.candidate-hint {
  margin: 0 0 12px;
  padding: 8px 12px;
  background: var(--el-fill-color-light);
  border-radius: 4px;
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
/* 统一重建进度表格 */
.rebuild-table-wrap {
  margin-top: 6px;
}
.rebuild-table-hint {
  margin-top: 8px;
}
.error-text {
  color: var(--el-color-danger);
}
:deep(.rebuild-row-running) {
  --el-table-tr-bg-color: var(--el-color-primary-light-9);
}
:deep(.rebuild-row-failed) {
  --el-table-tr-bg-color: var(--el-color-danger-light-9);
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
  .form-hint.inline {
    margin-left: 0;
  }
}
</style>
