<script setup lang="ts">
import { ref, reactive, computed, onMounted } from "vue";
import { ElMessage, ElMessageBox, type FormInstance, type FormRules } from "element-plus";
import { Refresh, Search } from "@element-plus/icons-vue";
import {
  getProducts,
  createProduct,
  updateProduct,
  uploadShopImage
} from "@/api/shop";
import type { Product, ProductInput, ProductPageResult } from "@/api/shop";

const loading = ref(false);
const tableData = ref<Product[]>([]);
const keyword = ref("");
const pageData = reactive({
  page: 1,
  pageSize: 10,
  total: 0,
  totalPages: 1,
  hasNext: false,
  hasPrev: false
});

const fetchData = async () => {
  loading.value = true;
  try {
    const res: ProductPageResult = await getProducts({
      page: pageData.page,
      pageSize: pageData.pageSize,
      keyword: keyword.value.trim() || undefined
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
    ElMessage.error(e.message || "获取商品列表失败");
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

// ── 新增 / 编辑 ──────────────────────────────────────────────────

const dialogVisible = ref(false);
const editingId = ref<number | null>(null);
const dialogTitle = computed(() => (editingId.value ? "编辑商品" : "新增商品"));
const formRef = ref<FormInstance>();
const saving = ref(false);
const form = reactive({
  name: "",
  category: "",
  description: "",
  coverUrl: "",
  images: [] as string[],
  price: 0 as number,
  isPublished: 0 as 0 | 1,
  sortOrder: 0
});

const rules: FormRules = {
  name: [{ required: true, message: "请输入商品名称", trigger: "blur" }],
  price: [
    {
      validator: (_rule: any, value: any, callback: any) => {
        if (value === null || value === undefined || value === "" || Number(value) < 0) {
          callback(new Error("请输入正确的商品价格"));
        } else {
          callback();
        }
      },
      trigger: "blur"
    }
  ]
};

const resetForm = () => {
  form.name = "";
  form.category = "";
  form.description = "";
  form.coverUrl = "";
  form.images = [];
  form.price = 0;
  form.isPublished = 0;
  form.sortOrder = 0;
};

const openCreate = () => {
  editingId.value = null;
  resetForm();
  dialogVisible.value = true;
};

const openEdit = (row: Product) => {
  editingId.value = row.id;
  form.name = row.name;
  form.category = row.category || "";
  form.description = row.description || "";
  form.coverUrl = row.coverUrl || "";
  form.images = [...(row.images || [])];
  form.price = Number(row.price) || 0;
  form.isPublished = row.isPublished === 1 ? 1 : 0;
  form.sortOrder = row.sortOrder || 0;
  dialogVisible.value = true;
};

// ── 图片上传（el-upload 的 on-change 首参是 UploadFile，原生 File 在 .raw，不是 .file）──
const coverUploading = ref(false);
const imagesUploading = ref(false);

const onCoverChange = async (file: { raw?: File }) => {
  const raw = (file as any)?.raw;
  if (!raw) {
    ElMessage.warning("未读取到文件，请重新选择");
    return;
  }
  coverUploading.value = true;
  try {
    form.coverUrl = await uploadShopImage(raw);
    ElMessage.success("封面已上传");
  } catch (e: any) {
    ElMessage.error(e.message || "封面上传失败");
  } finally {
    coverUploading.value = false;
  }
};

const onImagesChange = async (file: { raw?: File }) => {
  const raw = (file as any)?.raw;
  if (!raw) {
    ElMessage.warning("未读取到文件，请重新选择");
    return;
  }
  if (form.images.length >= 20) {
    ElMessage.warning("详情图最多 20 张");
    return;
  }
  imagesUploading.value = true;
  try {
    form.images.push(await uploadShopImage(raw));
    ElMessage.success("图片已上传");
  } catch (e: any) {
    ElMessage.error(e.message || "图片上传失败");
  } finally {
    imagesUploading.value = false;
  }
};

const removeImage = (index: number) => {
  form.images.splice(index, 1);
};

const submit = async () => {
  const valid = await formRef.value?.validate().catch(() => false);
  if (!valid) return;
  saving.value = true;
  // 金额对外是元字符串；toFixed(2) 同时避免浮点误差导致后端 strict 校验失败
  const data: ProductInput = {
    name: form.name.trim(),
    category: form.category.trim(),
    description: form.description.trim(),
    coverUrl: form.coverUrl,
    images: form.images,
    price: Number(form.price).toFixed(2),
    isPublished: form.isPublished,
    sortOrder: form.sortOrder
  };
  try {
    if (editingId.value) {
      await updateProduct(editingId.value, data);
      ElMessage.success("商品已更新");
    } else {
      await createProduct(data);
      ElMessage.success("商品已创建");
    }
    dialogVisible.value = false;
    fetchData();
  } catch (e: any) {
    ElMessage.error(e.message || "保存商品失败");
  } finally {
    saving.value = false;
  }
};

/** 上下架切换（部分更新 isPublished） */
const togglePublish = (row: Product) => {
  const next: 0 | 1 = row.isPublished === 1 ? 0 : 1;
  ElMessageBox.confirm(
    `确定要${next === 1 ? "上架" : "下架"}商品「${row.name}」吗？`,
    next === 1 ? "上架确认" : "下架确认",
    { confirmButtonText: "确定", cancelButtonText: "取消", type: "warning" }
  ).then(
    async () => {
      try {
        await updateProduct(row.id, { isPublished: next });
        ElMessage.success(next === 1 ? "已上架" : "已下架");
        fetchData();
      } catch (e: any) {
        ElMessage.error(e.message || "操作失败");
      }
    },
    () => {
      /* 取消 */
    }
  );
};

const formatDate = (iso: string) => {
  if (!iso) return "-";
  const d = new Date(iso);
  if (isNaN(d.getTime())) return iso;
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
};

onMounted(() => {
  fetchData();
});
</script>

<template>
  <div class="shop-product">
    <div class="toolbar">
      <el-input
        v-model="keyword"
        placeholder="搜索商品名称"
        clearable
        class="search-input"
        :prefix-icon="Search"
        @keyup.enter="handleSearch"
      />
      <el-button :icon="Search" @click="handleSearch">搜索</el-button>
      <el-button type="primary" @click="openCreate">新增商品</el-button>
      <el-button :icon="Refresh" @click="fetchData">刷新</el-button>
    </div>

    <div class="table-wrap">
      <el-table v-loading="loading" :data="tableData" border stripe style="width: 100%">
        <el-table-column prop="id" label="ID" width="70" />
        <el-table-column label="封面" width="80">
          <template #default="{ row }">
            <img v-if="row.coverUrl" :src="row.coverUrl" alt="封面" class="table-cover" />
            <span v-else>-</span>
          </template>
        </el-table-column>
        <el-table-column prop="name" label="商品名称" min-width="150" show-overflow-tooltip />
        <el-table-column prop="category" label="分类" width="110" show-overflow-tooltip />
        <el-table-column prop="description" label="描述" min-width="180" show-overflow-tooltip />
        <el-table-column label="价格" width="100">
          <template #default="{ row }">
            <span class="price-text">¥{{ row.price }}</span>
          </template>
        </el-table-column>
        <el-table-column label="可用库存" width="120">
          <template #default="{ row }">
            <span v-if="row.inStock">{{ row.availableCount }}</span>
            <el-tag v-else-if="row.lowStock" type="danger" size="small">
              库存预警 {{ row.availableCount }}
            </el-tag>
            <el-tag v-else type="info" size="small">售罄</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="状态" width="90">
          <template #default="{ row }">
            <el-tag :type="row.isPublished === 1 ? 'success' : 'info'" size="small">
              {{ row.isPublished === 1 ? "已上架" : "草稿" }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="sortOrder" label="排序" width="80" />
        <el-table-column label="创建时间" width="160">
          <template #default="{ row }">{{ formatDate(row.createTime) }}</template>
        </el-table-column>
        <el-table-column label="操作" width="150" fixed="right">
          <template #default="{ row }">
            <el-button size="small" type="primary" link @click="openEdit(row)">编辑</el-button>
            <el-button size="small" :type="row.isPublished === 1 ? 'warning' : 'success'" link @click="togglePublish(row)">
              {{ row.isPublished === 1 ? "下架" : "上架" }}
            </el-button>
          </template>
        </el-table-column>
        <template #empty>
          <el-empty description="暂无商品" />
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

    <el-dialog v-model="dialogVisible" :title="dialogTitle" width="560px">
      <el-form ref="formRef" :model="form" :rules="rules" label-width="90px">
        <el-form-item label="名称" prop="name">
          <el-input v-model="form.name" maxlength="100" placeholder="商品名称" />
        </el-form-item>
        <el-form-item label="分类">
          <el-input v-model="form.category" maxlength="50" placeholder="如：会员 / 道具" />
        </el-form-item>
        <el-form-item label="描述">
          <el-input
            v-model="form.description"
            type="textarea"
            :rows="3"
            maxlength="2000"
            show-word-limit
            placeholder="商品简要描述"
          />
        </el-form-item>
        <el-form-item label="封面图">
          <div class="image-upload-row">
            <el-upload
              :auto-upload="false"
              :show-file-list="false"
              accept="image/jpeg,image/png,image/webp,image/gif"
              :on-change="onCoverChange"
            >
              <el-button size="small" :loading="coverUploading">上传封面</el-button>
            </el-upload>
            <img v-if="form.coverUrl" :src="form.coverUrl" alt="封面预览" class="cover-preview" />
            <el-button v-if="form.coverUrl" size="small" type="danger" plain @click="form.coverUrl = ''">移除</el-button>
          </div>
        </el-form-item>
        <el-form-item label="详情图">
          <el-upload
            :auto-upload="false"
            :show-file-list="false"
            accept="image/jpeg,image/png,image/webp,image/gif"
            :on-change="onImagesChange"
          >
            <el-button size="small" :loading="imagesUploading">添加图片</el-button>
          </el-upload>
          <div class="form-tip">最多 20 张，单张 ≤5MB；按添加顺序在商品详情页展示</div>
          <div v-if="form.images.length" class="image-list">
            <div v-for="(img, i) in form.images" :key="i" class="image-item">
              <img :src="img" :alt="`详情图 ${i + 1}`" />
              <el-button size="small" type="danger" plain @click="removeImage(i)">删除</el-button>
            </div>
          </div>
        </el-form-item>
        <el-form-item label="价格（元）" prop="price">
          <el-input-number v-model="form.price" :precision="2" :min="0" :step="1" style="width: 100%" />
        </el-form-item>
        <el-form-item label="排序">
          <el-input-number v-model="form.sortOrder" :min="0" :max="9999" style="width: 100%" />
        </el-form-item>
        <el-form-item label="上架">
          <el-switch v-model="form.isPublished" :active-value="1" :inactive-value="0" active-text="上架" inactive-text="草稿" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="submit">确定</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<style scoped>
.shop-product {
  padding: 20px;
}
.toolbar {
  margin-bottom: 16px;
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  align-items: center;
}
.search-input {
  width: 220px;
  max-width: 100%;
}
.table-wrap {
  width: 100%;
  overflow-x: auto;
  -webkit-overflow-scrolling: touch;
}
.price-text {
  font-weight: 600;
  color: var(--el-text-color-primary);
}
.table-cover {
  width: 52px;
  height: 52px;
  object-fit: cover;
  border-radius: 6px;
  display: block;
  border: 1px solid var(--el-border-color-lighter);
}
.image-upload-row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
}
.cover-preview {
  width: 72px;
  height: 72px;
  object-fit: cover;
  border-radius: 6px;
  border: 1px solid var(--el-border-color-lighter);
}
.form-tip {
  margin-top: 4px;
  font-size: 12px;
  color: var(--el-text-color-secondary);
}
.image-list {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 8px;
}
.image-item {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 4px;
  padding: 4px;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 6px;
}
.image-item img {
  width: 72px;
  height: 72px;
  object-fit: cover;
  border-radius: 4px;
}
.pagination {
  margin-top: 16px;
  display: flex;
  justify-content: flex-end;
}
@media (max-width: 768px) {
  .shop-product {
    padding: 12px;
  }
  .search-input {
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
