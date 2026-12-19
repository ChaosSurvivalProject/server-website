<template>
  <div class="shop-page">
    <div class="shop-detail-wrap">
      <router-link to="/shop" class="shop-back">
        <i class="fa-solid fa-arrow-left"></i>返回商城
      </router-link>

      <!-- ── 加载中 ── -->
      <div v-if="loading" class="shop-state">
        <i class="fa-solid fa-spinner fa-spin"></i>
        <span>商品加载中…</span>
      </div>

      <!-- ── 加载失败 / 不存在 ── -->
      <div v-else-if="error || !product" class="shop-state shop-state-error">
        <i class="fa-solid fa-triangle-exclamation"></i>
        <span class="shop-state-text">{{ error || '商品不存在或已下架' }}</span>
        <router-link to="/shop" class="shop-btn shop-btn-primary">返回商城</router-link>
      </div>

      <!-- ── 商品详情 ── -->
      <div v-else class="shop-detail-card">
        <div class="shop-detail-main">
          <div class="shop-detail-badges">
            <span class="shop-card-cat">{{ product.category || '未分类' }}</span>
            <span class="shop-stock" :class="stockInfo.cls">{{ stockInfo.text }}</span>
          </div>

          <h1 class="shop-detail-name">{{ product.name }}</h1>
          <div class="shop-detail-price">
            <span class="shop-price-symbol">￥</span>{{ product.price }}
          </div>

          <!-- ── 封面 / 详情多图（点击放大） ── -->
          <div v-if="product.coverUrl" class="shop-detail-cover" @click="openLightbox(product.coverUrl)">
            <img :src="product.coverUrl" :alt="product.name" />
          </div>
          <div v-if="product.images && product.images.length" class="shop-detail-gallery">
            <button
              v-for="(img, i) in product.images"
              :key="i"
              type="button"
              class="shop-gallery-item"
              :aria-label="`查看第 ${i + 1} 张图片`"
              @click="openLightbox(img)"
            >
              <img :src="img" :alt="`${product.name} 图片 ${i + 1}`" loading="lazy" />
            </button>
          </div>

          <section class="shop-detail-section">
            <h2 class="shop-section-title">商品介绍</h2>
            <p class="shop-detail-desc">{{ product.description || '暂无商品描述' }}</p>
          </section>

          <div v-if="product.inStock === false" class="shop-hint">
            <i class="fa-solid fa-circle-info"></i>
            <span>当前库存不足，支付成功后将进入待补货队列，管理员补货后可补发</span>
          </div>
        </div>

        <!-- ── 购买面板 ── -->
        <aside class="shop-buy-panel">
          <div class="shop-buy-row">
            <span class="shop-buy-label">数量</span>
            <div class="shop-qty">1 <span class="shop-qty-note">件（MVP 每单限 1 件）</span></div>
          </div>
          <div class="shop-buy-row shop-buy-total">
            <span class="shop-buy-label">合计</span>
            <span class="shop-buy-amount">￥{{ product.price }}</span>
          </div>
          <button
            type="button"
            class="shop-buy-btn"
            :disabled="submitting"
            @click="onBuy"
          >
            <i class="fa-solid fa-bolt"></i>
            {{ submitting ? '正在创建订单…' : '立即购买' }}
          </button>
          <p class="shop-buy-tip">购买后将跳转至快跑云收银台完成支付</p>
        </aside>
      </div>

      <!-- ── 隐藏支付表单：由后端返回的 payForm 动态生成并自动提交 ── -->
      <form
        v-if="payForm"
        ref="payFormRef"
        :action="payForm.action"
        :method="payForm.method || 'POST'"
        target="_self"
        class="shop-pay-form"
      >
        <input
          v-for="(value, key) in payForm.fields"
          :key="key"
          type="hidden"
          :name="key"
          :value="value"
        />
      </form>

      <!-- ── 图片预览灯箱 ── -->
      <div v-if="lightboxUrl" class="shop-lightbox" @click="lightboxUrl = ''">
        <img :src="lightboxUrl" alt="商品图片预览" @click.stop />
        <button type="button" class="shop-lightbox-close" aria-label="关闭预览" @click="lightboxUrl = ''">
          <i class="fa-solid fa-xmark"></i>
        </button>
      </div>

      <!-- ── 跳转支付遮罩 ── -->
      <div v-if="paying" class="shop-pay-overlay" role="status" aria-live="polite">
        <div class="shop-pay-overlay-box">
          <i class="fa-solid fa-spinner fa-spin"></i>
          <p>正在跳转支付…</p>
          <span>请稍候，即将进入收银台</span>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref, computed, nextTick, onMounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { shopAPI } from '../../api/api.js'
import { getToken } from '../../utils/auth.js'

const props = defineProps({
  id: { type: [String, Number], required: true }
})

const route = useRoute()
const router = useRouter()

const product = ref(null)
const loading = ref(true)
const error = ref('')
const submitting = ref(false)
const paying = ref(false)
const payForm = ref(null)
const payFormRef = ref(null)
const lightboxUrl = ref('')

function openLightbox(url) {
  lightboxUrl.value = url
}

const stockInfo = computed(() => {
  const p = product.value
  if (!p) return { text: '', cls: '' }
  if (p.inStock === false) return { text: '售罄 / 库存不足', cls: 'stock-out' }
  if (p.lowStock) return { text: '库存紧张', cls: 'stock-low' }
  return { text: '有货', cls: 'stock-in' }
})

async function fetchProduct() {
  loading.value = true
  error.value = ''
  try {
    product.value = await shopAPI.getProduct(props.id)
  } catch (e) {
    error.value = e?.message || '商品加载失败，请稍后重试'
    product.value = null
  } finally {
    loading.value = false
  }
}

/** 购买：未登录先跳登录页并带 redirect；已登录创建订单后自动提交支付表单 */
async function onBuy() {
  if (!getToken()) {
    router.push({ path: '/login', query: { redirect: route.fullPath } })
    return
  }
  if (submitting.value || paying.value) return

  submitting.value = true
  try {
    const data = await shopAPI.createOrder({ productId: Number(props.id) })
    payForm.value = data?.payForm || null
    if (!payForm.value?.action) {
      throw new Error('支付参数返回异常，请稍后重试')
    }
    paying.value = true
    // 等隐藏表单渲染完成后再提交，target=_self 在当前页跳转收银台
    await nextTick()
    if (payFormRef.value) {
      payFormRef.value.submit()
    } else {
      throw new Error('支付表单初始化失败，请稍后重试')
    }
  } catch (e) {
    paying.value = false
    // 401 等错误由 axiosInstance 全局提示；此处仅兜底展示本地异常
    if (e?.message && !e?.response) {
      error.value = e.message
    }
  } finally {
    submitting.value = false
  }
}

onMounted(fetchProduct)
</script>

<style scoped>
.shop-page {
  min-height: 72vh;
  padding: 24px 20px 60px;
}

.shop-detail-wrap {
  position: relative;
  max-width: 1000px;
  margin: 0 auto;
}

.shop-back {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  min-height: 40px;
  margin-bottom: 16px;
  color: var(--text-2);
  font-size: 14px;
}

.shop-back:hover {
  color: var(--brand);
}

/* ── 状态 ── */
.shop-state {
  min-height: 320px;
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

/* ── 详情卡片 ── */
.shop-detail-card {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 300px;
  gap: 20px;
  align-items: start;
}

.shop-detail-main,
.shop-buy-panel {
  padding: 22px;
  background: var(--surface);
  border: 1px solid var(--border-strong);
  border-radius: 12px;
}

.shop-detail-badges {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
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

.shop-detail-name {
  margin-top: 14px;
  font-size: 24px;
  font-weight: 800;
  color: var(--text);
  word-break: break-word;
}

.shop-detail-price {
  margin-top: 10px;
  font-size: 32px;
  font-weight: 800;
  color: var(--danger);
  line-height: 1.2;
}

.shop-price-symbol {
  font-size: 18px;
  margin-right: 2px;
}

.shop-detail-cover {
  margin-top: 16px;
  width: 100%;
  aspect-ratio: 16 / 9;
  overflow: hidden;
  border-radius: 10px;
  background: var(--surface-2);
  cursor: zoom-in;
}

.shop-detail-cover img {
  width: 100%;
  height: 100%;
  object-fit: cover;
  display: block;
}

.shop-detail-gallery {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(96px, 1fr));
  gap: 8px;
  margin-top: 10px;
}

.shop-gallery-item {
  padding: 0;
  border: 1px solid var(--border-soft);
  border-radius: 8px;
  overflow: hidden;
  background: var(--surface-2);
  cursor: zoom-in;
  aspect-ratio: 1;
}

.shop-gallery-item img {
  width: 100%;
  height: 100%;
  object-fit: cover;
  display: block;
}

.shop-detail-section {
  margin-top: 22px;
}

.shop-section-title {
  font-size: 15px;
  font-weight: 700;
  color: var(--text);
  padding-bottom: 8px;
  margin-bottom: 10px;
  border-bottom: 1px solid var(--border-soft);
}

.shop-detail-desc {
  font-size: 14px;
  line-height: 1.8;
  color: var(--text-2);
  white-space: pre-wrap;
  word-break: break-word;
}

.shop-hint {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  margin-top: 18px;
  padding: 12px 14px;
  border: 1px solid var(--warn);
  border-radius: 8px;
  background: var(--warn-soft);
  color: var(--warn-text);
  font-size: 13px;
  line-height: 1.6;
}

.shop-hint i {
  flex: 0 0 auto;
  margin-top: 2px;
}

/* ── 购买面板 ── */
.shop-buy-panel {
  position: sticky;
  top: 80px;
}

.shop-buy-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 10px 0;
  border-bottom: 1px solid var(--border-soft);
}

.shop-buy-label {
  font-size: 14px;
  color: var(--text-2);
}

.shop-qty {
  font-size: 16px;
  font-weight: 700;
  color: var(--text);
}

.shop-qty-note {
  font-size: 12px;
  font-weight: normal;
  color: var(--text-3);
}

.shop-buy-total {
  border-bottom: none;
  padding-bottom: 16px;
}

.shop-buy-amount {
  font-size: 24px;
  font-weight: 800;
  color: var(--danger);
}

.shop-buy-btn {
  width: 100%;
  min-height: 44px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  border: 1px solid var(--brand);
  border-radius: 8px;
  background: var(--brand);
  color: var(--text-on-brand);
  font-family: inherit;
  font-size: 16px;
  font-weight: 700;
  cursor: pointer;
  transition: background-color 0.2s ease, opacity 0.2s ease;
}

.shop-buy-btn:hover {
  background: var(--brand-hover);
  border-color: var(--brand-hover);
}

.shop-buy-btn:disabled {
  opacity: 0.6;
  cursor: not-allowed;
}

.shop-buy-tip {
  margin-top: 10px;
  font-size: 12px;
  line-height: 1.5;
  color: var(--text-3);
  text-align: center;
}

/* ── 图片预览灯箱 ── */
.shop-lightbox {
  position: fixed;
  inset: 0;
  z-index: 3200;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 32px;
  background: rgba(0, 0, 0, 0.85);
  cursor: zoom-out;
}

.shop-lightbox img {
  max-width: 100%;
  max-height: 100%;
  object-fit: contain;
  border-radius: 8px;
  cursor: default;
}

.shop-lightbox-close {
  position: absolute;
  top: 20px;
  right: 24px;
  width: 44px;
  height: 44px;
  border: 1px solid rgba(255, 255, 255, 0.35);
  border-radius: 50%;
  background: rgba(0, 0, 0, 0.35);
  color: #fff;
  font-size: 20px;
  cursor: pointer;
}

/* ── 隐藏表单 / 遮罩 ── */
.shop-pay-form {
  display: none;
}

.shop-pay-overlay {
  position: fixed;
  inset: 0;
  z-index: 3000;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 20px;
  background: rgba(0, 0, 0, 0.55);
}

.shop-pay-overlay-box {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 8px;
  padding: 28px 36px;
  border-radius: 12px;
  background: var(--surface);
  color: var(--text);
  text-align: center;
  box-shadow: 0 8px 28px rgba(0, 0, 0, 0.25);
}

.shop-pay-overlay-box i {
  font-size: 30px;
  color: var(--brand);
}

.shop-pay-overlay-box p {
  font-size: 17px;
  font-weight: 700;
}

.shop-pay-overlay-box span {
  font-size: 13px;
  color: var(--text-2);
}

/* ── 响应式 ── */
@media (max-width: 768px) {
  .shop-page {
    padding: 18px 14px 48px;
  }
  .shop-detail-card {
    grid-template-columns: 1fr;
  }
  .shop-buy-panel {
    position: static;
  }
  .shop-detail-name {
    font-size: 20px;
  }
}

@media (max-width: 480px) {
  .shop-page {
    padding: 14px 10px 40px;
  }
  .shop-detail-main,
  .shop-buy-panel {
    padding: 16px;
  }
  .shop-lightbox {
    padding: 16px;
  }
}
</style>
