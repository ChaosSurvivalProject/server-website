<script setup lang="ts">
import { ref, reactive, computed, onMounted } from "vue";
import { ElMessage, ElMessageBox } from "element-plus";
import { Search, Refresh, UploadFilled, Download } from "@element-plus/icons-vue";
import {
  getCdkList,
  importCdk,
  downloadCdkTemplate,
  voidCdk,
  getProducts
} from "@/api/shop";
import type {
  CdkItem,
  CdkStatus,
  CdkStock,
  CdkPageResult,
  ImportLog,
  Product
} from "@/api/shop";

const loading = ref(false);
const tableData = ref<CdkItem[]>([]);
const stock = ref<CdkStock[]>([]);
const lowStockThreshold = ref(10);
const filters = reactive({
  productId: undefined as number | undefined,
  status: "" as CdkStatus | ""
});
const pageData = reactive({
  page: 1,
  pageSize: 10,
  total: 0,
  totalPages: 1,
  hasNext: false,
  hasPrev: false
});

const statusOptions: { value: CdkStatus; label: string }[] = [
  { value: "available", label: "可用" },
  { value: "allocated", label: "已分配" },
  { value: "void", label: "已作废" },
  { value: "expired", label: "已过期" }
];

const STATUS_TAG: Record<string, "success" | "info" | "danger" | "warning"> = {
  available: "success",
  allocated: "info",
  void: "danger",
  expired: "warning"
};
const statusTag = (status: string) => STATUS_TAG[status] || "info";

/** 商品下拉（库存汇总 + 导入/筛选共用） */
const products = ref<Product[]>([]);
const fetchProducts = async () => {
  try {
    const res = await getProducts({ page: 1, pageSize: 100 });
    products.value = res.items || [];
  } catch (e: any) {
    ElMessage.error(e.message || "获取商品列表失败");
  }
};

const fetchData = async () => {
  loading.value = true;
  try {
    const res: CdkPageResult = await getCdkList({
      page: pageData.page,
      pageSize: pageData.pageSize,
      productId: filters.productId,
      status: filters.status || undefined
    });
    tableData.value = res.items || [];
    stock.value = res.stock || [];
    lowStockThreshold.value = res.lowStockThreshold ?? 10;
    Object.assign(pageData, {
      page: res.page,
      pageSize: res.pageSize,
      total: res.total,
      totalPages: res.totalPages,
      hasNext: res.hasNext,
      hasPrev: res.hasPrev
    });
  } catch (e: any) {
    ElMessage.error(e.message || "获取 CDK 列表失败");
  } finally {
    loading.value = false;
  }
};

const handleSearch = () => {
  pageData.page = 1;
  fetchData();
};

const handlePageChange = (val: number) => {
  pageData.page = val;
  fetchData();
};

const handleSizeChange = (val: number) => {
  pageData.pageSize = val;
  pageData.page = 1;
  fetchData();
};

// ── CDK 导入 ──────────────────────────────────────────────────────

const importProductId = ref<number | undefined>(undefined);
const uploadRef = ref();
const uploading = ref(false);
const importReport = ref<ImportLog | null>(null);

/** el-upload 的 :on-change 首参是 UploadFile 对象：原生 File 在 .raw，不是 .file，
 * 也不是 input event。这里必须取 raw 判空后 append，否则会把字符串 "undefined" 传给后端 422。 */
/** 下载导入模板：后端返回 CSV Blob，前端用临时 <a download> 触发浏览器保存 */
const downloadingTemplate = ref(false);
const handleDownloadTemplate = async () => {
  downloadingTemplate.value = true;
  try {
    const blob = await downloadCdkTemplate();
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = "cdk-import-template.csv";
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  } catch (e: any) {
    ElMessage.error(e.message || "下载导入模板失败");
  } finally {
    downloadingTemplate.value = false;
  }
};

const onImportChange = async (file: { raw?: File }) => {
  const raw = (file as any)?.raw;
  if (!raw) {
    ElMessage.warning("未读取到文件，请重新选择");
    return;
  }
  if (!importProductId.value) {
    ElMessage.warning("请先选择所属商品");
    uploadRef.value?.clearFiles();
    return;
  }
  uploading.value = true;
  try {
    const fd = new FormData();
    fd.append("productId", String(importProductId.value));
    fd.append("file", raw);
    importReport.value = await importCdk(importProductId.value, fd);
    ElMessage.success("导入完成");
    handleSearch();
    fetchProducts();
  } catch (e: any) {
    ElMessage.error(e.message || "导入失败");
  } finally {
    uploading.value = false;
    uploadRef.value?.clearFiles();
  }
};

// ── 作废 ──────────────────────────────────────────────────────────

const voidingId = ref<number | null>(null);
const handleVoid = (row: CdkItem) => {
  ElMessageBox.confirm(
    `确定要作废 CDK「${row.code}」吗？作废后不可恢复。`,
    "作废确认",
    { confirmButtonText: "确定作废", cancelButtonText: "取消", type: "warning" }
  ).then(
    async () => {
      voidingId.value = row.id;
      try {
        await voidCdk(row.id);
        ElMessage.success("已作废");
        fetchData();
      } catch (e: any) {
        ElMessage.error(e.message || "作废失败");
      } finally {
        voidingId.value = null;
      }
    },
    () => {
      /* 取消 */
    }
  );
};

const productName = (id: number) =>
  stock.value.find(s => s.productId === id)?.productName ||
  products.value.find(p => p.id === id)?.name ||
  `商品 #${id}`;

const formatDate = (iso: string | null) => {
  if (!iso) return "-";
  const d = new Date(iso);
  if (isNaN(d.getTime())) return iso;
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
};

const totalAvailable = computed(() =>
  stock.value.reduce((sum, s) => sum + s.availableCount, 0)
);

onMounted(() => {
  fetchProducts();
  fetchData();
});
</script>

<template>
  <div class="shop-cdk">
    <!-- 库存汇总 -->
    <el-card shadow="never" class="section-card">
      <template #header>
        <div class="card-header">
          <span class="card-title">库存概览</span>
          <span class="card-hint">可用总数 {{ totalAvailable }} · 预警阈值 {{ lowStockThreshold }}</span>
          <el-button size="small" :icon="Refresh" @click="fetchData">刷新</el-button>
        </div>
      </template>
      <div class="stock-grid">
        <div
          v-for="s in stock"
          :key="s.productId"
          class="stock-card"
          :class="{ 'stock-card--low': s.lowStock }"
        >
          <div class="stock-name" :title="s.productName">{{ s.productName }}</div>
          <div class="stock-count">{{ s.availableCount }}</div>
          <el-tag v-if="s.lowStock" type="danger" size="small" effect="dark">库存不足</el-tag>
          <el-tag v-else type="success" size="small">库存充足</el-tag>
        </div>
        <el-empty v-if="!stock.length" description="暂无商品库存" :image-size="60" />
      </div>
    </el-card>

    <!-- 导入 -->
    <el-card shadow="never" class="section-card">
      <template #header>
        <div class="card-header">
          <span class="card-title">导入 CDK</span>
          <span class="card-hint">支持 CSV（表头 code，可选 expires_at / batch_no / remark）或每行一个码的 UTF-8 文本，≤5MB；可先下载模板，导入前请删除示例行</span>
        </div>
      </template>
      <div class="import-row">
        <el-select
          v-model="importProductId"
          placeholder="选择所属商品"
          class="import-select"
          clearable
        >
          <el-option
            v-for="p in products"
            :key="p.id"
            :label="p.name"
            :value="p.id"
          />
        </el-select>
        <el-upload
          ref="uploadRef"
          :auto-upload="false"
          :show-file-list="false"
          accept=".csv,.txt,text/csv,text/plain"
          :on-change="onImportChange"
          :disabled="uploading"
        >
          <el-button type="primary" :icon="UploadFilled" :loading="uploading">选择文件并导入</el-button>
        </el-upload>
        <el-button
          :icon="Download"
          :loading="downloadingTemplate"
          @click="handleDownloadTemplate"
        >下载导入模板</el-button>
      </div>
      <el-alert v-if="importReport" type="success" :closable="true" class="import-report" @close="importReport = null">
        <template #title>
          导入报告：{{ importReport.filename }} ·
          总计 {{ importReport.totalCount }} ·
          成功 {{ importReport.successCount }} ·
          重复 {{ importReport.duplicateCount }} ·
          非法 {{ importReport.invalidCount }}
        </template>
        <template #default>
          <div v-if="importReport.detail" class="report-detail">{{ importReport.detail }}</div>
        </template>
      </el-alert>
    </el-card>

    <!-- CDK 列表 -->
    <el-card shadow="never" class="section-card">
      <template #header>
        <span class="card-title">CDK 列表</span>
      </template>
      <div class="toolbar">
        <el-select
          v-model="filters.productId"
          placeholder="全部商品"
          clearable
          class="filter-select"
          @change="handleSearch"
        >
          <el-option
            v-for="p in products"
            :key="p.id"
            :label="p.name"
            :value="p.id"
          />
        </el-select>
        <el-select
          v-model="filters.status"
          placeholder="全部状态"
          clearable
          class="filter-select"
          @change="handleSearch"
        >
          <el-option
            v-for="opt in statusOptions"
            :key="opt.value"
            :label="opt.label"
            :value="opt.value"
          />
        </el-select>
        <el-button :icon="Search" @click="handleSearch">搜索</el-button>
      </div>

      <div class="table-wrap">
        <el-table v-loading="loading" :data="tableData" border stripe style="width: 100%">
          <el-table-column prop="id" label="ID" width="70" />
          <el-table-column prop="code" label="CDK" min-width="170" show-overflow-tooltip />
          <el-table-column label="商品" min-width="140" show-overflow-tooltip>
            <template #default="{ row }">{{ productName(row.productId) }}</template>
          </el-table-column>
          <el-table-column label="状态" width="90">
            <template #default="{ row }">
              <el-tag :type="statusTag(row.status)" size="small">{{ row.statusText }}</el-tag>
            </template>
          </el-table-column>
          <el-table-column label="绑定订单" width="100">
            <template #default="{ row }">{{ row.orderId ?? "-" }}</template>
          </el-table-column>
          <el-table-column prop="batchNo" label="批次" width="120" show-overflow-tooltip />
          <el-table-column label="有效期" width="160">
            <template #default="{ row }">{{ formatDate(row.expiresAt) }}</template>
          </el-table-column>
          <el-table-column label="导入时间" width="160">
            <template #default="{ row }">{{ formatDate(row.importedAt) }}</template>
          </el-table-column>
          <el-table-column label="操作" width="90" fixed="right">
            <template #default="{ row }">
              <el-button
                v-if="row.status === 'available'"
                size="small"
                type="danger"
                link
                :loading="voidingId === row.id"
                @click="handleVoid(row)"
                >作废</el-button
              >
              <span v-else class="muted">-</span>
            </template>
          </el-table-column>
          <template #empty>
            <el-empty description="暂无 CDK 记录" />
          </template>
        </el-table>
      </div>

      <div class="pagination">
        <el-pagination
          v-model:current-page="pageData.page"
          v-model:page-size="pageData.pageSize"
          :total="pageData.total"
          :page-sizes="[10, 20, 50]"
          layout="total, sizes, prev, pager, next, jumper"
          @current-change="handlePageChange"
          @size-change="handleSizeChange"
        />
      </div>
    </el-card>
  </div>
</template>

<style scoped>
.shop-cdk {
  padding: 20px;
}
.section-card {
  margin-bottom: 16px;
}
.card-header {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
}
.card-title {
  font-size: 15px;
  font-weight: 600;
  color: var(--el-text-color-primary);
}
.card-hint {
  font-size: 12px;
  color: var(--el-text-color-secondary);
}
.card-header .el-button {
  margin-left: auto;
}
.stock-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(180px, 1fr));
  gap: 12px;
}
.stock-card {
  padding: 14px;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 6px;
  background: var(--el-bg-color);
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.stock-card--low {
  border-color: var(--el-color-danger);
}
.stock-name {
  font-size: 13px;
  color: var(--el-text-color-regular);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.stock-count {
  font-size: 24px;
  font-weight: 600;
  color: var(--el-text-color-primary);
}
.import-row {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  align-items: center;
}
.import-select,
.filter-select {
  width: 180px;
  max-width: 100%;
}
.import-report {
  margin-top: 14px;
}
.report-detail {
  margin-top: 6px;
  font-size: 12px;
  line-height: 1.6;
  white-space: pre-wrap;
  word-break: break-all;
  color: var(--el-text-color-regular);
}
.toolbar {
  margin-bottom: 16px;
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  align-items: center;
}
.table-wrap {
  width: 100%;
  overflow-x: auto;
  -webkit-overflow-scrolling: touch;
}
.pagination {
  margin-top: 16px;
  display: flex;
  justify-content: flex-end;
}
.muted {
  color: var(--el-text-color-secondary);
}
@media (max-width: 768px) {
  .shop-cdk {
    padding: 12px;
  }
  .import-select,
  .filter-select {
    width: 100%;
  }
  .card-header .el-button {
    margin-left: 0;
  }
  .toolbar .el-button {
    margin-left: 0;
  }
  .pagination {
    justify-content: center;
  }
}
</style>
