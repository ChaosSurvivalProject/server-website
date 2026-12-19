<script setup lang="ts">
import { ref, reactive, onMounted, onUnmounted } from "vue";
import { ElMessage, ElMessageBox } from "element-plus";
import { Search, Refresh } from "@element-plus/icons-vue";
import { getOrders, getOrderDetail, assignOrder } from "@/api/shop";
import type {
  Order,
  OrderStatus,
  OrderPageResult,
  OrderDetail,
  PayLog
} from "@/api/shop";

const loading = ref(false);
const tableData = ref<Order[]>([]);
const filters = reactive({
  outTradeNo: "",
  username: "",
  status: "" as OrderStatus | ""
});
const pageData = reactive({
  page: 1,
  pageSize: 10,
  total: 0,
  totalPages: 1,
  hasNext: false,
  hasPrev: false
});

const statusOptions: { value: OrderStatus; label: string }[] = [
  { value: "pending_payment", label: "待支付" },
  { value: "paid_pending_assign", label: "已支付待分配" },
  { value: "delivered", label: "已发放 CDK" },
  { value: "pending_restock", label: "待补货" },
  { value: "cancelled", label: "已取消" }
];

const STATUS_TAG: Record<string, "warning" | "success" | "danger" | "info"> = {
  pending_payment: "warning",
  paid_pending_assign: "warning",
  delivered: "success",
  pending_restock: "danger",
  cancelled: "info"
};
const statusTag = (status: string) => STATUS_TAG[status] || "info";

const fetchData = async () => {
  loading.value = true;
  try {
    const res: OrderPageResult = await getOrders({
      page: pageData.page,
      pageSize: pageData.pageSize,
      outTradeNo: filters.outTradeNo.trim() || undefined,
      username: filters.username.trim() || undefined,
      status: filters.status || undefined
    });
    tableData.value = res.items || [];
    Object.assign(pageData, {
      page: res.page,
      pageSize: res.pageSize,
      total: res.total,
      totalPages: res.totalPages,
      hasNext: res.hasNext,
      hasPrev: res.hasPrev
    });
  } catch (e: any) {
    ElMessage.error(e.message || "获取订单列表失败");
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

// ── 详情 ──────────────────────────────────────────────────────────

const detailVisible = ref(false);
const detailLoading = ref(false);
const detail = ref<OrderDetail | null>(null);

const showDetail = async (row: Order) => {
  detail.value = null;
  detailVisible.value = true;
  detailLoading.value = true;
  try {
    detail.value = await getOrderDetail(row.id);
  } catch (e: any) {
    ElMessage.error(e.message || "获取订单详情失败");
  } finally {
    detailLoading.value = false;
  }
};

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

// ── 手动补发 ──────────────────────────────────────────────────────

const assignLoading = ref<number | null>(null);
const handleAssign = (row: Order) => {
  ElMessageBox.confirm(
    `确定为订单「${row.outTradeNo}」手动补发一枚 CDK 吗？请先确认该商品已导入可用库存。`,
    "手动补发",
    { confirmButtonText: "确定补发", cancelButtonText: "取消", type: "warning" }
  ).then(
    async () => {
      assignLoading.value = row.id;
      try {
        await assignOrder(row.id);
        ElMessage.success("补发成功");
        fetchData();
        if (detailVisible.value && detail.value?.order.id === row.id) {
          // 详情弹窗保持打开时重新拉取，展示最新 CDK
          await showDetail(row);
        }
      } catch (e: any) {
        ElMessage.error(e.message || "补发失败");
      } finally {
        assignLoading.value = null;
      }
    },
    () => {
      /* 取消 */
    }
  );
};

const formatDate = (iso: string | null) => {
  if (!iso) return "-";
  const d = new Date(iso);
  if (isNaN(d.getTime())) return iso;
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`;
};

/** 详情字段窄屏降为单列，避免信息被挤压 */
const descColumn = ref(2);
const syncDescColumn = () => {
  descColumn.value = window.innerWidth <= 768 ? 1 : 2;
};

onMounted(() => {
  syncDescColumn();
  window.addEventListener("resize", syncDescColumn);
  fetchData();
});
onUnmounted(() => {
  window.removeEventListener("resize", syncDescColumn);
});
</script>

<template>
  <div class="shop-order">
    <div class="toolbar">
      <el-input
        v-model="filters.outTradeNo"
        placeholder="订单号"
        clearable
        class="filter-input"
        :prefix-icon="Search"
        @keyup.enter="handleSearch"
      />
      <el-input
        v-model="filters.username"
        placeholder="玩家账号"
        clearable
        class="filter-input"
        @keyup.enter="handleSearch"
      />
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
      <el-button :icon="Refresh" @click="fetchData">刷新</el-button>
    </div>

    <div class="table-wrap">
      <el-table v-loading="loading" :data="tableData" border stripe style="width: 100%">
        <el-table-column prop="id" label="ID" width="70" />
        <el-table-column prop="outTradeNo" label="订单号" min-width="190" show-overflow-tooltip />
        <el-table-column prop="username" label="玩家" min-width="130" show-overflow-tooltip />
        <el-table-column prop="productName" label="商品" min-width="140" show-overflow-tooltip />
        <el-table-column label="金额" width="100">
          <template #default="{ row }">¥{{ row.amount }}</template>
        </el-table-column>
        <el-table-column label="状态" width="120">
          <template #default="{ row }">
            <el-tag :type="statusTag(row.status)" size="small">{{ row.statusText }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="CDK" min-width="150" show-overflow-tooltip>
          <template #default="{ row }">{{ row.cdkCode || "-" }}</template>
        </el-table-column>
        <el-table-column label="支付时间" width="160">
          <template #default="{ row }">{{ formatDate(row.paidAt) }}</template>
        </el-table-column>
        <el-table-column label="创建时间" width="160">
          <template #default="{ row }">{{ formatDate(row.createTime) }}</template>
        </el-table-column>
        <el-table-column label="操作" width="160" fixed="right">
          <template #default="{ row }">
            <el-button size="small" type="primary" link @click="showDetail(row)">详情</el-button>
            <el-button
              v-if="row.status === 'pending_restock'"
              size="small"
              type="warning"
              link
              :loading="assignLoading === row.id"
              @click="handleAssign(row)"
              >手动补发</el-button
            >
          </template>
        </el-table-column>
        <template #empty>
          <el-empty description="暂无订单" />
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

    <!-- 订单详情 -->
    <el-dialog v-model="detailVisible" title="订单详情" width="min(820px, 96vw)">
      <div v-loading="detailLoading">
        <template v-if="detail">
          <el-descriptions :column="descColumn" border class="detail-desc">
            <el-descriptions-item label="订单号" :span="2">{{ detail.order.outTradeNo }}</el-descriptions-item>
            <el-descriptions-item label="商品">{{ detail.order.productName }}</el-descriptions-item>
            <el-descriptions-item label="玩家账号">{{ detail.order.username }}</el-descriptions-item>
            <el-descriptions-item label="金额">¥{{ detail.order.amount }}</el-descriptions-item>
            <el-descriptions-item label="状态">
              <el-tag :type="statusTag(detail.order.status)" size="small">{{ detail.order.statusText }}</el-tag>
            </el-descriptions-item>
            <el-descriptions-item label="支付方式">{{ detail.order.payType || "-" }}</el-descriptions-item>
            <el-descriptions-item label="平台订单号">{{ detail.order.tradeNo || "-" }}</el-descriptions-item>
            <el-descriptions-item label="支付时间">{{ formatDate(detail.order.paidAt) }}</el-descriptions-item>
            <el-descriptions-item label="创建时间">{{ formatDate(detail.order.createTime) }}</el-descriptions-item>
            <el-descriptions-item label="更新时间">{{ formatDate(detail.order.updateTime) }}</el-descriptions-item>
          </el-descriptions>

          <h4 class="section-title">CDK 信息</h4>
          <el-alert v-if="detail.cdk" type="success" :closable="false" show-icon>
            <template #title>
              <span class="cdk-code">{{ detail.cdk.code }}</span>
              <el-tag size="small" class="cdk-status">{{ detail.cdk.statusText }}</el-tag>
            </template>
            <template #default>
              <div class="cdk-meta">
                <span>批次：{{ detail.cdk.batchNo || "-" }}</span>
                <span>分配时间：{{ formatDate(detail.cdk.allocatedAt) }}</span>
                <span>有效期：{{ formatDate(detail.cdk.expiresAt) }}</span>
              </div>
            </template>
          </el-alert>
          <el-empty v-else description="尚未分配 CDK" :image-size="60" />

          <h4 class="section-title">支付通知日志</h4>
          <div class="table-wrap">
            <el-table :data="detail.payLogs" border size="small" style="width: 100%">
              <el-table-column prop="id" label="ID" width="65" />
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
              <el-table-column prop="message" label="说明" min-width="130" show-overflow-tooltip />
              <el-table-column label="通知参数" min-width="220">
                <template #default="{ row }">
                  <pre class="raw-params">{{ parseRawParams(row.rawParams) }}</pre>
                </template>
              </el-table-column>
              <el-table-column label="时间" width="160">
                <template #default="{ row }">{{ formatDate(row.createTime) }}</template>
              </el-table-column>
              <template #empty>
                <el-empty description="暂无支付通知日志" :image-size="60" />
              </template>
            </el-table>
          </div>
        </template>
      </div>
      <template #footer>
        <el-button
          v-if="detail && detail.order.status === 'pending_restock'"
          type="warning"
          :loading="assignLoading === detail.order.id"
          @click="handleAssign(detail.order)"
          >手动补发</el-button
        >
        <el-button @click="detailVisible = false">关闭</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<style scoped>
.shop-order {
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
.filter-select {
  width: 150px;
  max-width: 100%;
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
.detail-desc {
  margin-bottom: 16px;
}
.section-title {
  margin: 16px 0 10px;
  font-size: 14px;
  font-weight: 600;
  color: var(--el-text-color-primary);
}
.cdk-code {
  font-family: var(--el-font-family-mono, monospace);
  font-weight: 600;
  word-break: break-all;
}
.cdk-status {
  margin-left: 10px;
}
.cdk-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  font-size: 12px;
  color: var(--el-text-color-regular);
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
@media (max-width: 768px) {
  .shop-order {
    padding: 12px;
  }
  .filter-input,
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
