<script setup lang="ts">
import { ref, reactive, computed, onMounted } from "vue";
import { ElMessage } from "element-plus";
import { Search, Refresh } from "@element-plus/icons-vue";
import {
  getPayNotifyLogs,
  getCdkImportLogs,
  getAuditLogs,
  getProducts
} from "@/api/shop";
import type {
  PayLogPageResult,
  ImportLogPageResult,
  AuditLogPageResult,
  PayLog,
  ImportLog,
  AuditLog,
  Product
} from "@/api/shop";

type TabKey = "pay" | "import" | "audit";
type TabState = {
  loading: boolean;
  items: any[];
  page: number;
  pageSize: number;
  total: number;
  totalPages: number;
  hasNext: boolean;
  hasPrev: boolean;
  filters: Record<string, any>;
};

const activeTab = ref<TabKey>("pay");

/** 三个面板各自持有筛选/分页状态，共用同一套加载与分页逻辑 */
const states: Record<TabKey, TabState> = reactive({
  pay: {
    loading: false,
    items: [],
    page: 1,
    pageSize: 10,
    total: 0,
    totalPages: 1,
    hasNext: false,
    hasPrev: false,
    filters: { outTradeNo: "", result: "" }
  },
  import: {
    loading: false,
    items: [],
    page: 1,
    pageSize: 10,
    total: 0,
    totalPages: 1,
    hasNext: false,
    hasPrev: false,
    filters: { productId: undefined }
  },
  audit: {
    loading: false,
    items: [],
    page: 1,
    pageSize: 10,
    total: 0,
    totalPages: 1,
    hasNext: false,
    hasPrev: false,
    filters: { action: "" }
  }
});

const activeState = computed(() => states[activeTab.value]);

const applyPage = (s: TabState, res: { items: any[]; page: number; pageSize: number; total: number; totalPages: number; hasNext: boolean; hasPrev: boolean }) => {
  s.items = res.items || [];
  Object.assign(s, {
    page: res.page,
    pageSize: res.pageSize,
    total: res.total,
    totalPages: res.totalPages,
    hasNext: res.hasNext,
    hasPrev: res.hasPrev
  });
};

const loadActive = async () => {
  const s = activeState.value;
  s.loading = true;
  try {
    if (activeTab.value === "pay") {
      const res: PayLogPageResult = await getPayNotifyLogs({
        page: s.page,
        pageSize: s.pageSize,
        outTradeNo: s.filters.outTradeNo.trim() || undefined,
        result: s.filters.result || undefined
      });
      applyPage(s, res);
    } else if (activeTab.value === "import") {
      const res: ImportLogPageResult = await getCdkImportLogs({
        page: s.page,
        pageSize: s.pageSize,
        productId: s.filters.productId
      });
      applyPage(s, res);
    } else {
      const res: AuditLogPageResult = await getAuditLogs({
        page: s.page,
        pageSize: s.pageSize,
        action: s.filters.action.trim() || undefined
      });
      applyPage(s, res);
    }
  } catch (e: any) {
    ElMessage.error(e.message || "获取日志失败");
  } finally {
    s.loading = false;
  }
};

const resetAndLoad = () => {
  activeState.value.page = 1;
  loadActive();
};

const onTabChange = () => {
  // 每次切到面板都拉取一次，确保展示的是最新日志
  loadActive();
};

const onPageChange = (val: number) => {
  activeState.value.page = val;
  loadActive();
};

const onSizeChange = (val: number) => {
  activeState.value.pageSize = val;
  activeState.value.page = 1;
  loadActive();
};

// ── 展示辅助 ──────────────────────────────────────────────────────

const products = ref<Product[]>([]);
const fetchProducts = async () => {
  try {
    const res = await getProducts({ page: 1, pageSize: 100 });
    products.value = res.items || [];
  } catch {
    // 商品下拉失败不影响日志查询
  }
};
const productName = (id: number) =>
  products.value.find(p => p.id === id)?.name || `商品 #${id}`;

/** 支付通知原始参数是 JSON 文本，展开成可阅读的 key=value 行 */
const parseRawParams = (raw: string): string => {
  if (!raw) return "-";
  try {
    const obj = JSON.parse(raw);
    if (obj && typeof obj === "object" && !Array.isArray(obj)) {
      return Object.entries(obj)
        .map(([k, v]) => `${k} = ${v}`)
        .join("\n");
    }
    return String(obj);
  } catch {
    return raw;
  }
};

const resultTag = (result: string) => (result === "success" ? "success" : "danger");

const actionTag = (action: string) => {
  if (action.includes("void") || action.includes("delete")) return "danger";
  if (action.includes("import") || action.includes("assign")) return "warning";
  return "info";
};

const formatDate = (iso: string | null) => {
  if (!iso) return "-";
  const d = new Date(iso);
  if (isNaN(d.getTime())) return iso;
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`;
};

onMounted(() => {
  loadActive();
  fetchProducts();
});
</script>

<template>
  <div class="shop-logs">
    <el-tabs v-model="activeTab" @tab-change="onTabChange">
      <!-- 支付通知日志 -->
      <el-tab-pane label="支付通知日志" name="pay">
        <div class="toolbar">
          <el-input
            v-model="states.pay.filters.outTradeNo"
            placeholder="订单号"
            clearable
            class="filter-input"
            :prefix-icon="Search"
            @keyup.enter="resetAndLoad"
          />
          <el-select
            v-model="states.pay.filters.result"
            placeholder="处理结果"
            clearable
            class="filter-select"
            @change="resetAndLoad"
          >
            <el-option label="成功" value="success" />
            <el-option label="失败" value="fail" />
          </el-select>
          <el-button :icon="Search" @click="resetAndLoad">搜索</el-button>
          <el-button :icon="Refresh" @click="loadActive">刷新</el-button>
        </div>
        <div class="table-wrap">
          <el-table v-loading="states.pay.loading" :data="states.pay.items" border stripe style="width: 100%">
            <el-table-column prop="id" label="ID" width="70" />
            <el-table-column prop="outTradeNo" label="订单号" min-width="190" show-overflow-tooltip />
            <el-table-column label="验签" width="80">
              <template #default="{ row }">
                <el-tag :type="row.signValid === 1 ? 'success' : 'danger'" size="small">
                  {{ row.signValid === 1 ? "通过" : "失败" }}
                </el-tag>
              </template>
            </el-table-column>
            <el-table-column label="结果" width="85">
              <template #default="{ row }">
                <el-tag :type="resultTag(row.result)" size="small">{{ row.result }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column prop="message" label="说明" min-width="140" show-overflow-tooltip />
            <el-table-column label="原始参数" min-width="240">
              <template #default="{ row }">
                <pre class="raw-params">{{ parseRawParams(row.rawParams) }}</pre>
              </template>
            </el-table-column>
            <el-table-column label="时间" width="160">
              <template #default="{ row }">{{ formatDate(row.createTime) }}</template>
            </el-table-column>
            <template #empty>
              <el-empty description="暂无支付通知日志" />
            </template>
          </el-table>
        </div>
      </el-tab-pane>

      <!-- 导入日志 -->
      <el-tab-pane label="导入日志" name="import">
        <div class="toolbar">
          <el-select
            v-model="states.import.filters.productId"
            placeholder="全部商品"
            clearable
            class="filter-select"
            @change="resetAndLoad"
          >
            <el-option v-for="p in products" :key="p.id" :label="p.name" :value="p.id" />
          </el-select>
          <el-button :icon="Search" @click="resetAndLoad">搜索</el-button>
          <el-button :icon="Refresh" @click="loadActive">刷新</el-button>
        </div>
        <div class="table-wrap">
          <el-table v-loading="states.import.loading" :data="states.import.items" border stripe style="width: 100%">
            <el-table-column prop="id" label="ID" width="70" />
            <el-table-column label="商品" min-width="140" show-overflow-tooltip>
              <template #default="{ row }">{{ productName(row.productId) }}</template>
            </el-table-column>
            <el-table-column prop="filename" label="文件名" min-width="170" show-overflow-tooltip />
            <el-table-column prop="totalCount" label="总计" width="80" />
            <el-table-column prop="successCount" label="成功" width="80" />
            <el-table-column prop="duplicateCount" label="重复" width="80" />
            <el-table-column prop="invalidCount" label="非法" width="80" />
            <el-table-column label="详情" min-width="200">
              <template #default="{ row }">
                <pre class="raw-params">{{ row.detail || "-" }}</pre>
              </template>
            </el-table-column>
            <el-table-column label="时间" width="160">
              <template #default="{ row }">{{ formatDate(row.createTime) }}</template>
            </el-table-column>
            <template #empty>
              <el-empty description="暂无导入日志" />
            </template>
          </el-table>
        </div>
      </el-tab-pane>

      <!-- 审计日志 -->
      <el-tab-pane label="审计日志" name="audit">
        <div class="toolbar">
          <el-input
            v-model="states.audit.filters.action"
            placeholder="操作动作，如 shop_cdk_import"
            clearable
            class="filter-input action-input"
            :prefix-icon="Search"
            @keyup.enter="resetAndLoad"
          />
          <el-button :icon="Search" @click="resetAndLoad">搜索</el-button>
          <el-button :icon="Refresh" @click="loadActive">刷新</el-button>
        </div>
        <div class="table-wrap">
          <el-table v-loading="states.audit.loading" :data="states.audit.items" border stripe style="width: 100%">
            <el-table-column prop="id" label="ID" width="70" />
            <el-table-column prop="operatorName" label="操作人" min-width="130" show-overflow-tooltip />
            <el-table-column label="动作" min-width="170">
              <template #default="{ row }">
                <el-tag :type="actionTag(row.action)" size="small">{{ row.action }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column prop="targetType" label="对象类型" width="110" />
            <el-table-column prop="targetId" label="对象ID" width="90" />
            <el-table-column prop="detail" label="详情" min-width="240" show-overflow-tooltip />
            <el-table-column label="时间" width="160">
              <template #default="{ row }">{{ formatDate(row.createTime) }}</template>
            </el-table-column>
            <template #empty>
              <el-empty description="暂无审计日志" />
            </template>
          </el-table>
        </div>
      </el-tab-pane>
    </el-tabs>

    <!-- 三个面板共用分页（绑定当前面板的状态） -->
    <div class="pagination">
      <el-pagination
        v-model:current-page="activeState.page"
        v-model:page-size="activeState.pageSize"
        :total="activeState.total"
        :page-sizes="[10, 20, 50]"
        layout="total, sizes, prev, pager, next, jumper"
        @current-change="onPageChange"
        @size-change="onSizeChange"
      />
    </div>
  </div>
</template>

<style scoped>
.shop-logs {
  padding: 20px;
}
.toolbar {
  margin-bottom: 16px;
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  align-items: center;
}
.filter-input {
  width: 180px;
  max-width: 100%;
}
.action-input {
  width: 240px;
}
.filter-select {
  width: 180px;
  max-width: 100%;
}
.table-wrap {
  width: 100%;
  overflow-x: auto;
  -webkit-overflow-scrolling: touch;
}
.raw-params {
  margin: 0;
  max-height: 120px;
  overflow: auto;
  white-space: pre-wrap;
  word-break: break-all;
  font-size: 12px;
  line-height: 1.5;
  color: var(--el-text-color-regular);
}
.pagination {
  margin-top: 16px;
  display: flex;
  justify-content: flex-end;
}
@media (max-width: 768px) {
  .shop-logs {
    padding: 12px;
  }
  .filter-input,
  .action-input,
  .filter-select {
    width: 100%;
  }
  .toolbar .el-button {
    margin-left: 0;
  }
  .pagination {
    justify-content: center;
  }
}
</style>
