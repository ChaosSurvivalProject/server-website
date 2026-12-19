<template>
  <div class="shop-page">
    <div class="shop-wrap">
      <!-- ── 页头 ── -->
      <header class="shop-header">
        <div class="shop-header-main">
          <h1 class="shop-title"><i class="fa-solid fa-cart-shopping"></i> 星穹商城</h1>
          <p class="shop-subtitle">挑选心仪的商品，支付成功后 CDK 将自动发放到你的订单</p>
        </div>
        <router-link to="/shop/orders" class="shop-orders-link">
          <i class="fa-solid fa-receipt"></i>我的订单
        </router-link>
      </header>

      <!-- ── 分类筛选（由返回的商品派生） ── -->
      <nav v-if="categories.length > 1" class="shop-tabs" aria-label="商品分类">
        <button
          v-for="cat in categories"
          :key="cat.value"
          type="button"
          class="shop-tab"
          :class="{ on: activeCategory === cat.value }"
          @click="activeCategory = cat.value"
        >{{ cat.label }}</button>
      </nav>

      <!-- ── 加载中 ── -->
      <div v-if="loading && !products.length" class="shop-state">
        <i class="fa-solid fa-spinner fa-spin"></i>
        <span>商品加载中…</span>
      </div>

      <!-- ── 加载失败 ── -->
      <div v-else-if="error" class="shop-state shop-state-error">
        <i class="fa-solid fa-triangle-exclamation"></i>
        <span class="shop-state-text">商品加载失败：{{ error }}</span>
        <button type="button" class="shop-btn shop-btn-primary" @click="fetchProducts">重试</button>
      </div>

      <!-- ── 空列表 ── -->
      <div v-else-if="!filteredProducts.length" class="shop-state">
        <i class="fa-solid fa-box-open"></i>
        <span class="shop-state-text">
          {{ activeCategory ? '该分类下暂无商品' : '商城暂时没有上架的商品，敬请期待' }}
        </span>
        <button v-if="activeCategory" type="button" class="shop-btn" @click="activeCategory = ''">
          查看全部商品
        </button>
      </div>

      <!-- ── 商品卡片网格 ── -->
      <div v-else class="shop-grid">
        <article v-for="p in filteredProducts" :key="p.id" class="shop-card">
          <div v-if="p.coverUrl" class="shop-card-cover">
            <img :src="p.coverUrl" :alt="p.name" loading="lazy" />
          </div>
          <div class="shop-card-top">
            <span class="shop-card-cat">{{ p.category || '未分类' }}</span>
            <span class="shop-stock" :class="stockInfo(p).cls">{{ stockInfo(p).text }}</span>
          </div>

          <h2 class="shop-card-name">{{ p.name }}</h2>
          <div class="shop-card-price">
            <span class="shop-price-symbol">￥</span>{{ p.price }}
          </div>
          <p class="shop-card-desc">{{ p.description || '暂无商品描述' }}</p>

          <div class="shop-card-actions">
            <button type="button" class="shop-btn" @click="goDetail(p)">
              <i class="fa-solid fa-circle-info"></i>查看详情
            </button>
            <button type="button" class="shop-btn shop-btn-primary" @click="goDetail(p)">
              <i class="fa-solid fa-bolt"></i>立即购买
            </button>
          </div>
        </article>
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref, computed, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { shopAPI } from '../../api/api.js'

const router = useRouter()

const products = ref([])
const loading = ref(true)
const error = ref('')
const activeCategory = ref('')

/** 分类 Tab 由返回的商品去重派生，顺序保持后端返回顺序 */
const categories = computed(() => {
  const seen = new Set()
  const list = []
  for (const p of products.value) {
    const cat = p.category || '未分类'
    if (!seen.has(cat)) {
      seen.add(cat)
      list.push({ label: cat, value: cat })
    }
  }
  return list
})

const filteredProducts = computed(() =>
  activeCategory.value
    ? products.value.filter((p) => (p.category || '未分类') === activeCategory.value)
    : products.value
)

/** 库存徽章：售罄 / 库存紧张 / 有货，全部走语义色令牌（跟随浅深主题） */
function stockInfo(p) {
  if (p.inStock === false) return { text: '售罄', cls: 'stock-out' }
  if (p.lowStock) return { text: '库存紧张', cls: 'stock-low' }
  return { text: '有货', cls: 'stock-in' }
}

function goDetail(p) {
  router.push(`/shop/product/${p.id}`)
}

async function fetchProducts() {
  loading.value = true
  error.value = ''
  try {
    // axiosInstance 已解包包络，这里直接拿到商品数组
    products.value = (await shopAPI.getProducts()) || []
  } catch (e) {
    error.value = e?.message || '请稍后重试'
    products.value = []
  } finally {
    loading.value = false
  }
}

onMounted(fetchProducts)
</script>

<style scoped>
.shop-page {
  min-height: 72vh;
  padding: 24px 20px 60px;
}

.shop-wrap {
  max-width: 1200px;
  margin: 0 auto;
}

/* ── 页头 ── */
.shop-header {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 14px;
  padding-bottom: 18px;
  border-bottom: 2px solid var(--border-soft);
}

.shop-title {
  font-size: 26px;
  font-weight: 800;
  color: var(--text);
  line-height: 1.2;
}

.shop-title i {
  color: var(--brand);
  margin-right: 6px;
}

.shop-subtitle {
  margin-top: 6px;
  font-size: 13px;
  color: var(--text-2);
}

.shop-orders-link {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  min-height: 40px;
  padding: 8px 16px;
  border: 1px solid var(--brand);
  border-radius: 10px;
  background: var(--surface);
  color: var(--brand);
  font-size: 14px;
  font-weight: 600;
  transition: background-color 0.2s ease, color 0.2s ease;
}

.shop-orders-link:hover {
  background: var(--brand);
  color: var(--text-on-brand);
}

/* ── 分类 Tab ── */
.shop-tabs {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  padding: 18px 0 4px;
}

.shop-tab {
  min-height: 40px;
  padding: 8px 20px;
  border-radius: 999px;
  border: 1px solid var(--border-strong);
  background: var(--surface);
  color: var(--text-2);
  font-family: inherit;
  font-size: 13.5px;
  font-weight: 600;
  cursor: pointer;
  transition: all 0.15s ease;
}

.shop-tab:hover {
  border-color: var(--brand);
  color: var(--brand);
}

.shop-tab.on {
  background: var(--brand);
  border-color: var(--brand);
  color: var(--text-on-brand);
}

/* ── 状态（加载 / 错误 / 空） ── */
.shop-state {
  min-height: 260px;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 10px;
  color: var(--text-3);
  font-size: 14px;
  text-align: center;
}

.shop-state i {
  font-size: 28px;
  color: var(--brand);
}

.shop-state-error i {
  color: var(--danger);
}

.shop-state-text {
  max-width: 100%;
  word-break: break-word;
}

/* ── 商品网格 ── */
.shop-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 16px;
  padding-top: 18px;
}

.shop-card {
  display: flex;
  flex-direction: column;
  min-width: 0;
  padding: 18px;
  background: var(--surface);
  border: 1px solid var(--border-strong);
  border-radius: 12px;
  box-shadow: 0 2px 10px rgba(0, 0, 0, 0.05);
  transition: transform 0.18s ease, box-shadow 0.18s ease, border-color 0.18s ease;
}

.shop-card:hover {
  transform: translateY(-3px);
  border-color: var(--brand);
  box-shadow: 0 6px 18px rgba(0, 0, 0, 0.09);
}

.shop-card-cover {
  width: 100%;
  aspect-ratio: 16 / 9;
  overflow: hidden;
  border-radius: 8px;
  background: var(--surface-2);
  margin-bottom: 12px;
}

.shop-card-cover img {
  width: 100%;
  height: 100%;
  object-fit: cover;
  display: block;
}

.shop-card-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  flex-wrap: wrap;
}

.shop-card-cat {
  display: inline-block;
  padding: 3px 10px;
  border-radius: 999px;
  background: var(--brand-tint);
  color: var(--brand);
  font-size: 12px;
  font-weight: 600;
}

.shop-stock {
  display: inline-block;
  padding: 3px 10px;
  border-radius: 999px;
  font-size: 12px;
  font-weight: 600;
  white-space: nowrap;
}

.stock-in {
  background: var(--success-soft);
  color: var(--success-text);
}

.stock-low {
  background: var(--warn-soft);
  color: var(--warn-text);
}

.stock-out {
  background: var(--danger-soft);
  color: var(--danger-text);
}

.shop-card-name {
  margin-top: 12px;
  font-size: 18px;
  font-weight: 700;
  color: var(--text);
  word-break: break-word;
}

.shop-card-price {
  margin-top: 8px;
  font-size: 24px;
  font-weight: 800;
  color: var(--danger);
  line-height: 1.2;
}

.shop-price-symbol {
  font-size: 15px;
  margin-right: 2px;
}

.shop-card-desc {
  margin: 10px 0 16px;
  font-size: 13px;
  line-height: 1.6;
  color: var(--text-2);
  flex: 1;
  word-break: break-word;
  white-space: pre-wrap;
}

.shop-card-actions {
  display: flex;
  gap: 8px;
}

/* ── 按钮 ── */
.shop-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  min-height: 40px;
  padding: 8px 14px;
  border: 1px solid var(--border-strong);
  border-radius: 8px;
  background: var(--surface-2);
  color: var(--text);
  font-family: inherit;
  font-size: 13.5px;
  font-weight: 600;
  cursor: pointer;
  transition: all 0.15s ease;
}

.shop-btn:hover {
  border-color: var(--brand);
  color: var(--brand);
}

.shop-btn-primary {
  background: var(--brand);
  border-color: var(--brand);
  color: var(--text-on-brand);
}

.shop-btn-primary:hover {
  background: var(--brand-hover);
  border-color: var(--brand-hover);
  color: var(--text-on-brand);
}

.shop-card-actions .shop-btn {
  flex: 1;
}

/* ── 响应式 ── */
@media (max-width: 1024px) {
  .shop-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

@media (max-width: 768px) {
  .shop-page {
    padding: 18px 14px 48px;
  }
  .shop-grid {
    grid-template-columns: 1fr;
  }
  .shop-title {
    font-size: 22px;
  }
  .shop-header {
    align-items: flex-start;
  }
}

@media (max-width: 480px) {
  .shop-page {
    padding: 14px 10px 40px;
  }
  .shop-card {
    padding: 14px;
  }
  .shop-card-desc {
    font-size: 12.5px;
  }
}
</style>
