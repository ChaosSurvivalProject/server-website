<template>
  <div class="shop-page">
    <div class="shop-wrap">
      <header class="shop-header">
        <div>
          <h1 class="shop-title"><i class="fa-solid fa-receipt"></i>我的订单</h1>
          <p class="shop-subtitle">查看订单状态与 CDK，仅你本人可见</p>
        </div>
        <div class="shop-header-actions">
          <button type="button" class="shop-btn" :disabled="loading" @click="fetchOrders">
            <i class="fa-solid fa-rotate" :class="{ 'fa-spin': loading }"></i>刷新
          </button>
          <router-link to="/shop" class="shop-btn">
            <i class="fa-solid fa-cart-shopping"></i>去商城
          </router-link>
        </div>
      </header>

      <!-- ── 加载中 ── -->
      <div v-if="loading && !orders.length" class="shop-state">
        <i class="fa-solid fa-spinner fa-spin"></i>
        <span>订单加载中…</span>
      </div>

      <!-- ── 加载失败 ── -->
      <div v-else-if="error" class="shop-state shop-state-error">
        <i class="fa-solid fa-triangle-exclamation"></i>
        <span class="shop-state-text">订单加载失败：{{ error }}</span>
        <button type="button" class="shop-btn shop-btn-primary" @click="fetchOrders">重试</button>
      </div>

      <!-- ── 空列表 ── -->
      <div v-else-if="!orders.length" class="shop-state">
        <i class="fa-solid fa-file-circle-plus"></i>
        <span class="shop-state-text">你还没有订单，去商城挑选商品吧</span>
        <router-link to="/shop" class="shop-btn shop-btn-primary">去商城</router-link>
      </div>

      <!-- ── 订单列表 ── -->
      <div v-else class="shop-order-list">
        <article v-for="o in orders" :key="o.id || o.outTradeNo" class="shop-order-card">
          <div class="shop-order-head">
            <span class="shop-order-no">订单号：{{ o.outTradeNo }}</span>
            <span class="shop-status" :class="statusClass(o)">{{ statusText(o) }}</span>
          </div>

          <div class="shop-order-body">
            <div class="shop-order-info">
              <div class="shop-order-product">
                <i class="fa-solid fa-box"></i>{{ o.productName || '商品' }}
              </div>
              <div class="shop-order-meta">
                <span>下单时间：{{ formatDateTime(o.createTime) }}</span>
                <span class="shop-order-amount">￥{{ o.amount }}</span>
                <span
                  v-if="o.status === 'pending_payment' && o.expiresAt"
                  class="shop-countdown"
                  :class="{ 'is-urgent': isCountdownExpired(o.expiresAt, now) || remainingMs(o.expiresAt, now) < 60000 }"
                >
                  <i class="fa-regular fa-clock"></i>
                  {{ isCountdownExpired(o.expiresAt, now) ? '支付已超时' : `剩余 ${formatCountdown(o.expiresAt, now)}` }}
                </span>
              </div>
            </div>
            <div class="shop-order-actions">
              <button
                v-if="o.status === 'pending_payment'"
                type="button"
                class="shop-btn shop-btn-primary"
                :disabled="!!repayingNo || isCountdownExpired(o.expiresAt, now)"
                @click="repay(o)"
              >
                <i class="fa-solid fa-credit-card"></i>
                {{
                  isCountdownExpired(o.expiresAt, now)
                    ? '已超时'
                    : repayingNo === o.outTradeNo
                      ? '正在跳转…'
                      : '继续支付'
                }}
              </button>
              <router-link
                :to="{ name: 'ShopOrderDetail', params: { outTradeNo: o.outTradeNo } }"
                class="shop-btn shop-order-detail-link"
              >
                查看详情<i class="fa-solid fa-chevron-right"></i>
              </router-link>
            </div>
          </div>
        </article>
      </div>

      <!-- ── 跳转支付遮罩 ── -->
      <div v-if="repayingNo" class="shop-pay-overlay" role="status" aria-live="polite">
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
import { ref, onMounted, onUnmounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { shopAPI } from '../../api/api.js'
import { getToken } from '../../utils/auth.js'
import { formatDateTime } from '../../utils/date.js'
import { submitPayForm } from '../../utils/pay.js'
import { formatCountdown, isCountdownExpired, remainingMs } from '../../utils/countdown.js'

const route = useRoute()
const router = useRouter()

const orders = ref([])
const loading = ref(true)
const error = ref('')
const repayingNo = ref('')
// 单一 tick 驱动整页倒计时（避免每张卡一个定时器）
const now = ref(Date.now())
let countdownTimer = null

/** 状态 → 样式类；文案优先用后端 statusText，缺失时本地兜底 */
const STATUS_FALLBACK = {
  pending_payment: '待支付',
  paid_pending_assign: '已支付待分配',
  delivered: '已发放CDK',
  pending_restock: '待补货',
  cancelled: '已取消',
}
const STATUS_CLASS = {
  pending_payment: 'st-pending',
  paid_pending_assign: 'st-assign',
  delivered: 'st-delivered',
  pending_restock: 'st-restock',
  cancelled: 'st-cancelled',
}

function statusText(o) {
  return o.statusText || STATUS_FALLBACK[o.status] || '未知状态'
}

function statusClass(o) {
  return STATUS_CLASS[o.status] || 'st-cancelled'
}

async function fetchOrders() {
  loading.value = true
  error.value = ''
  try {
    // axiosInstance 已解包包络，这里直接拿到订单数组
    orders.value = (await shopAPI.getOrders()) || []
  } catch (e) {
    error.value = e?.message || '请稍后重试'
    orders.value = []
  } finally {
    loading.value = false
  }
}

/** 待支付订单重新发起支付：后端重签后提交隐藏表单到收银台 */
async function repay(o) {
  if (repayingNo.value) return
  repayingNo.value = o.outTradeNo
  try {
    const data = await shopAPI.repayOrder(o.outTradeNo)
    submitPayForm(data.payForm)
  } catch (e) {
    // 401 / 业务错误由 axiosInstance 全局提示；此处仅兜底本地异常
    if (e?.message && !e?.response) {
      error.value = e.message
    }
    repayingNo.value = ''
  }
}

onMounted(() => {
  countdownTimer = setInterval(() => {
    now.value = Date.now()
  }, 1000)
  if (!getToken()) {
    router.replace({ path: '/login', query: { redirect: route.fullPath } })
    return
  }
  fetchOrders()
})

onUnmounted(() => {
  if (countdownTimer) clearInterval(countdownTimer)
})
</script>

<style scoped>
.shop-page {
  min-height: 72vh;
  padding: 24px 20px 60px;
}

.shop-wrap {
  max-width: 900px;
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

.shop-header-actions {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
}

/* ── 状态 ── */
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

/* ── 订单卡片 ── */
.shop-order-list {
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding-top: 18px;
}

.shop-order-card {
  background: var(--surface);
  border: 1px solid var(--border-strong);
  border-radius: 12px;
  overflow: hidden;
}

.shop-order-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 8px;
  padding: 12px 16px;
  background: var(--surface-2);
  border-bottom: 1px solid var(--border-soft);
}

.shop-order-no {
  font-size: 13px;
  font-weight: 600;
  color: var(--text-2);
  word-break: break-all;
}

/* 状态标签：浅/深双主题安全，全部走语义色令牌 */
.shop-status {
  display: inline-block;
  padding: 4px 12px;
  border-radius: 999px;
  font-size: 12.5px;
  font-weight: 700;
  white-space: nowrap;
}

.st-pending {
  background: var(--warn-soft);
  color: var(--warn-text);
}

.st-assign {
  background: var(--info-soft);
  color: var(--info);
}

.st-delivered {
  background: var(--success-soft);
  color: var(--success-text);
}

.st-restock {
  background: var(--danger-soft);
  color: var(--danger-text);
}

.st-cancelled {
  background: var(--surface-2);
  color: var(--text-3);
}

.shop-order-body {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 12px;
  padding: 16px;
}

.shop-order-info {
  min-width: 0;
  flex: 1;
}

.shop-order-product {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 15px;
  font-weight: 700;
  color: var(--text);
  word-break: break-word;
}

.shop-order-product i {
  color: var(--brand);
  flex: 0 0 auto;
}

.shop-order-meta {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px 16px;
  margin-top: 8px;
  font-size: 12.5px;
  color: var(--text-3);
}

.shop-order-amount {
  font-size: 16px;
  font-weight: 800;
  color: var(--danger);
}

.shop-countdown {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 2px 9px;
  border-radius: 999px;
  background: var(--info-soft);
  color: var(--info);
  font-size: 12.5px;
  font-weight: 700;
  white-space: nowrap;
}

.shop-countdown.is-urgent {
  background: var(--danger-soft);
  color: var(--danger-text);
}

.shop-order-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  flex: 0 0 auto;
}

.shop-order-detail-link {
  flex: 0 0 auto;
}

/* ── 按钮 ── */
.shop-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  min-height: 40px;
  padding: 8px 16px;
  border: 1px solid var(--border-strong);
  border-radius: 8px;
  background: var(--surface-2);
  color: var(--text);
  font-family: inherit;
  font-size: 13.5px;
  font-weight: 600;
  cursor: pointer;
  text-decoration: none;
  transition: all 0.15s ease;
}

.shop-btn:hover {
  border-color: var(--brand);
  color: var(--brand);
}

.shop-btn:disabled {
  opacity: 0.6;
  cursor: not-allowed;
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

/* ── 跳转支付遮罩 ── */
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
  .shop-header {
    align-items: flex-start;
  }
  .shop-title {
    font-size: 22px;
  }
}

@media (max-width: 480px) {
  .shop-page {
    padding: 14px 10px 40px;
  }
  .shop-order-body {
    align-items: stretch;
  }
  .shop-order-actions {
    width: 100%;
  }
  .shop-order-detail-link {
    width: 100%;
  }
}
</style>
