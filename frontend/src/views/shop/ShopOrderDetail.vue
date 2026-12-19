<template>
  <div class="shop-page">
    <div class="shop-wrap">
      <router-link to="/shop/orders" class="shop-back">
        <i class="fa-solid fa-arrow-left"></i>返回我的订单
      </router-link>

      <!-- ── 支付返回提示（return_url 仅展示，不触发发货） ── -->
      <div v-if="isPayReturn" class="shop-return-banner">
        <i class="fa-solid fa-circle-info"></i>
        <div class="shop-return-text">
          <strong>支付已提交</strong>
          <p>
            支付已提交，请以订单实际状态为准；CDK 将在异步通知验签通过后发放（无需刷新页面也可稍后回来查看）
          </p>
        </div>
        <button type="button" class="shop-btn" :disabled="loading" @click="fetchOrder">
          <i class="fa-solid fa-rotate" :class="{ 'fa-spin': loading }"></i>刷新订单状态
        </button>
      </div>

      <!-- ── 加载中 ── -->
      <div v-if="loading && !order" class="shop-state">
        <i class="fa-solid fa-spinner fa-spin"></i>
        <span>订单加载中…</span>
      </div>

      <!-- ── 加载失败 / 不存在 ── -->
      <div v-else-if="error || !order" class="shop-state shop-state-error">
        <i class="fa-solid fa-triangle-exclamation"></i>
        <span class="shop-state-text">{{ error || '订单不存在或不属于你' }}</span>
        <router-link to="/shop/orders" class="shop-btn shop-btn-primary">返回我的订单</router-link>
      </div>

      <template v-else>
        <!-- ── 订单概览 ── -->
        <section class="shop-card shop-overview">
          <div class="shop-overview-head">
            <div>
              <h1 class="shop-title">订单详情</h1>
              <p class="shop-order-no">订单号：{{ order.outTradeNo }}</p>
            </div>
            <span class="shop-status" :class="statusClass">{{ statusText }}</span>
          </div>

          <dl class="shop-fields">
            <div class="shop-field">
              <dt>商品</dt>
              <dd>{{ order.productName || '—' }}</dd>
            </div>
            <div class="shop-field">
              <dt>订单金额</dt>
              <dd class="shop-amount">￥{{ order.amount }}</dd>
            </div>
            <div class="shop-field">
              <dt>支付方式</dt>
              <dd>{{ order.payType || '—' }}</dd>
            </div>
            <div class="shop-field">
              <dt>平台交易号</dt>
              <dd class="shop-field-break">{{ order.tradeNo || '—' }}</dd>
            </div>
            <div class="shop-field">
              <dt>支付时间</dt>
              <dd>{{ order.paidAt ? formatDateTime(order.paidAt) : '—' }}</dd>
            </div>
            <div class="shop-field">
              <dt>创建时间</dt>
              <dd>{{ formatDateTime(order.createTime) }}</dd>
            </div>
            <div class="shop-field">
              <dt>更新时间</dt>
              <dd>{{ formatDateTime(order.updateTime) }}</dd>
            </div>
          </dl>
        </section>

        <!-- ── 待支付：重新发起支付（沿用原订单号与订单金额） ── -->
        <section v-if="order.status === 'pending_payment'" class="shop-card shop-repay-card">
          <div>
            <h2 class="shop-section-title">等待支付</h2>
            <p class="shop-repay-hint">尚未收到支付通知，可重新发起支付；支付验签通过后 CDK 将自动发放。</p>
            <p v-if="order.expiresAt" class="shop-repay-countdown">
              <i class="fa-regular fa-clock"></i>
              订单有效期剩余
              <strong :class="{ 'is-urgent': isCountdownExpired(order.expiresAt, now) || remainingMs(order.expiresAt, now) < 60000 }">
                {{ isCountdownExpired(order.expiresAt, now) ? '00:00' : formatCountdown(order.expiresAt, now) }}
              </strong>
              <span>（{{ formatDateTime(order.expiresAt) }} 前，超时后订单自动取消）</span>
            </p>
          </div>
          <button
            type="button"
            class="shop-btn shop-btn-primary"
            :disabled="repaying || isCountdownExpired(order.expiresAt, now)"
            @click="repay"
          >
            <i class="fa-solid fa-credit-card"></i>
            {{ isCountdownExpired(order.expiresAt, now) ? '已超时' : repaying ? '正在跳转…' : '继续支付' }}
          </button>
        </section>

        <!-- ── 订单进度 ── -->
        <section class="shop-card">
          <h2 class="shop-section-title">订单进度</h2>
          <ol class="shop-timeline">
            <li
              v-for="(step, i) in steps"
              :key="step.title"
              class="shop-timeline-step"
              :class="`is-${step.state}`"
            >
              <span class="shop-timeline-dot">
                <i v-if="step.state === 'done'" class="fa-solid fa-check"></i>
                <i v-else-if="step.state === 'pending'" class="fa-solid fa-clock"></i>
                <span v-else>{{ i + 1 }}</span>
              </span>
              <div class="shop-timeline-text">
                <strong>{{ step.title }}</strong>
                <span>{{ step.desc }}</span>
              </div>
            </li>
          </ol>
        </section>

        <!-- ── CDK 兑换码（仅已发放时展示） ── -->
        <section v-if="order.cdkCode" class="shop-card shop-cdk-card">
          <h2 class="shop-section-title"><i class="fa-solid fa-key"></i>CDK 兑换码</h2>
          <p class="shop-cdk-hint">兑换码已发放，请在游戏内输入以领取奖励，请勿泄露给他人</p>
          <div class="shop-cdk-box">
            <code class="shop-cdk-code">{{ order.cdkCode }}</code>
            <button type="button" class="shop-btn shop-btn-primary shop-cdk-copy" @click="copyCdk">
              <i class="fa-solid" :class="copied ? 'fa-check' : 'fa-copy'"></i>
              {{ copied ? '已复制' : '复制' }}
            </button>
          </div>
        </section>

        <!-- ── 待补货提示 ── -->
        <div v-else-if="order.status === 'pending_restock'" class="shop-hint">
          <i class="fa-solid fa-clock"></i>
          <span>当前 CDK 库存不足，订单已进入待补货队列，管理员补货后将为你补发</span>
        </div>
      </template>

      <!-- ── 跳转支付遮罩 ── -->
      <div v-if="repaying" class="shop-pay-overlay" role="status" aria-live="polite">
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
import { ref, computed, onMounted, onUnmounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { shopAPI } from '../../api/api.js'
import { getToken } from '../../utils/auth.js'
import { formatDateTime } from '../../utils/date.js'
import { submitPayForm } from '../../utils/pay.js'
import { formatCountdown, isCountdownExpired, remainingMs } from '../../utils/countdown.js'

const props = defineProps({
  outTradeNo: { type: String, required: true }
})

const route = useRoute()
const router = useRouter()

const order = ref(null)
const loading = ref(true)
const error = ref('')
const copied = ref(false)
const repaying = ref(false)
const now = ref(Date.now())
let countdownTimer = null
let copyTimer = null

/** 支付返回页：return_url 回跳只展示，不触发发货 */
const isPayReturn = computed(() => route.query.pay_return === '1')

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

const statusText = computed(
  () => order.value?.statusText || STATUS_FALLBACK[order.value?.status] || '未知状态'
)
const statusClass = computed(() => STATUS_CLASS[order.value?.status] || 'st-cancelled')

/** 三段时间线：提交订单 → 支付成功 → CDK 发放 */
const steps = computed(() => {
  const o = order.value
  if (!o) return []
  const paid = ['paid_pending_assign', 'delivered', 'pending_restock'].includes(o.status)
  const delivered = o.status === 'delivered'
  const restock = o.status === 'pending_restock'
  const cancelled = o.status === 'cancelled'

  return [
    {
      title: '提交订单',
      desc: o.createTime ? formatDateTime(o.createTime) : '订单已创建',
      state: 'done'
    },
    {
      title: '支付成功',
      desc: cancelled
        ? '订单已取消'
        : paid
          ? (o.paidAt ? `支付时间 ${formatDateTime(o.paidAt)}` : '已完成支付')
          : '等待支付',
      state: cancelled ? 'idle' : paid ? 'done' : 'current'
    },
    {
      title: 'CDK 发放',
      desc: cancelled
        ? '订单已取消'
        : delivered
          ? 'CDK 已发放，请在订单页查看'
          : restock
            ? '库存不足，等待管理员补货后补发'
            : '支付成功后自动发放',
      state: cancelled ? 'idle' : delivered ? 'done' : restock ? 'pending' : 'idle'
    }
  ]
})

async function fetchOrder() {
  loading.value = true
  error.value = ''
  try {
    order.value = await shopAPI.getOrder(props.outTradeNo)
  } catch (e) {
    error.value = e?.message || '订单加载失败，请稍后重试'
    order.value = null
  } finally {
    loading.value = false
  }
}

/** 待支付订单重新发起支付：后端重签后提交隐藏表单到收银台 */
async function repay() {
  if (repaying.value) return
  repaying.value = true
  try {
    const data = await shopAPI.repayOrder(props.outTradeNo)
    submitPayForm(data.payForm)
  } catch (e) {
    // 401 / 业务错误由 axiosInstance 全局提示；此处仅兜底本地异常
    if (e?.message && !e?.response) {
      error.value = e.message
    }
    repaying.value = false
  }
}

/** 复制 CDK：优先用 clipboard API，非安全上下文回退 execCommand */
async function copyCdk() {
  const code = order.value?.cdkCode
  if (!code) return
  let ok = false
  try {
    if (navigator.clipboard?.writeText) {
      await navigator.clipboard.writeText(code)
      ok = true
    }
  } catch {
    ok = false
  }
  if (!ok) {
    try {
      const ta = document.createElement('textarea')
      ta.value = code
      ta.setAttribute('readonly', '')
      ta.style.position = 'fixed'
      ta.style.opacity = '0'
      document.body.appendChild(ta)
      ta.select()
      ok = document.execCommand('copy')
      document.body.removeChild(ta)
    } catch {
      ok = false
    }
  }
  if (ok) {
    copied.value = true
    clearTimeout(copyTimer)
    copyTimer = setTimeout(() => {
      copied.value = false
    }, 2000)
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
  fetchOrder()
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
  max-width: 820px;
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

/* ── 支付返回横幅 ── */
.shop-return-banner {
  display: flex;
  align-items: flex-start;
  flex-wrap: wrap;
  gap: 12px;
  padding: 14px 16px;
  margin-bottom: 16px;
  border: 1px solid var(--info);
  border-radius: 10px;
  background: var(--info-soft);
}

.shop-return-banner > i {
  flex: 0 0 auto;
  margin-top: 2px;
  color: var(--info);
  font-size: 17px;
}

.shop-return-text {
  flex: 1;
  min-width: 200px;
}

.shop-return-text strong {
  display: block;
  font-size: 14px;
  color: var(--text);
}

.shop-return-text p {
  margin-top: 4px;
  font-size: 13px;
  line-height: 1.6;
  color: var(--text-2);
  word-break: break-word;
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

/* ── 卡片 ── */
.shop-card {
  padding: 20px;
  margin-bottom: 16px;
  background: var(--surface);
  border: 1px solid var(--border-strong);
  border-radius: 12px;
}

.shop-overview-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 10px;
  padding-bottom: 14px;
  border-bottom: 1px solid var(--border-soft);
}

.shop-title {
  font-size: 22px;
  font-weight: 800;
  color: var(--text);
}

.shop-order-no {
  margin-top: 6px;
  font-size: 12.5px;
  color: var(--text-3);
  word-break: break-all;
}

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

/* ── 字段表 ── */
.shop-fields {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
  margin-top: 16px;
}

.shop-field {
  min-width: 0;
  padding: 10px 12px;
  background: var(--surface-2);
  border-radius: 8px;
}

.shop-field dt {
  font-size: 12px;
  font-weight: 600;
  color: var(--text-3);
  margin-bottom: 4px;
}

.shop-field dd {
  margin: 0;
  font-size: 14px;
  color: var(--text);
  word-break: break-word;
}

.shop-field-break {
  word-break: break-all;
}

.shop-amount {
  font-size: 17px;
  font-weight: 800;
  color: var(--danger);
}

/* ── 时间线 ── */
.shop-section-title {
  font-size: 15px;
  font-weight: 700;
  color: var(--text);
  padding-bottom: 10px;
  margin-bottom: 14px;
  border-bottom: 1px solid var(--border-soft);
}

.shop-section-title i {
  color: var(--brand);
  margin-right: 6px;
}

.shop-timeline {
  list-style: none;
  margin: 0;
  padding: 0;
}

.shop-timeline-step {
  position: relative;
  display: flex;
  align-items: flex-start;
  gap: 14px;
  padding-bottom: 20px;
}

.shop-timeline-step:last-child {
  padding-bottom: 0;
}

/* 连接线：除最后一步外，从上一个圆点底部延伸到下一个圆点 */
.shop-timeline-step:not(:last-child)::before {
  content: "";
  position: absolute;
  left: 13px;
  top: 28px;
  bottom: 0;
  width: 2px;
  background: var(--border-strong);
}

.shop-timeline-dot {
  position: relative;
  z-index: 1;
  flex: 0 0 auto;
  width: 28px;
  height: 28px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  border-radius: 50%;
  border: 2px solid var(--border-strong);
  background: var(--surface-2);
  color: var(--text-3);
  font-size: 12px;
  font-weight: 700;
}

.shop-timeline-step.is-done .shop-timeline-dot {
  border-color: var(--brand);
  background: var(--brand);
  color: var(--text-on-brand);
}

.shop-timeline-step.is-current .shop-timeline-dot {
  border-color: var(--warn);
  background: var(--warn-soft);
  color: var(--warn-text);
}

.shop-timeline-step.is-pending .shop-timeline-dot {
  border-color: var(--danger);
  background: var(--danger-soft);
  color: var(--danger-text);
}

.shop-timeline-text {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
  padding-top: 3px;
}

.shop-timeline-text strong {
  font-size: 14px;
  color: var(--text);
}

.shop-timeline-text span {
  font-size: 12.5px;
  line-height: 1.5;
  color: var(--text-2);
  word-break: break-word;
}

/* ── CDK ── */
.shop-cdk-hint {
  margin: -4px 0 14px;
  font-size: 13px;
  color: var(--text-2);
}

.shop-cdk-box {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
  padding: 14px;
  border: 2px dashed var(--brand);
  border-radius: 8px;
  background: var(--brand-tint);
}

.shop-cdk-code {
  flex: 1;
  min-width: 0;
  font-family: var(--font-mc);
  font-size: 16px;
  font-weight: 700;
  color: var(--text);
  /* 长码在窄屏换行，不出现横向滚动，也不被中途硬截断 */
  word-break: break-all;
  overflow-wrap: anywhere;
  user-select: all;
}

.shop-cdk-copy {
  flex: 0 0 auto;
}

.shop-hint {
  display: flex;
  align-items: flex-start;
  gap: 8px;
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

/* ── 待支付重付 ── */
.shop-repay-card {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 12px;
}

.shop-repay-hint {
  margin-top: 6px;
  font-size: 13px;
  color: var(--text-2);
  line-height: 1.6;
}

.shop-repay-countdown {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 8px;
  font-size: 13px;
  color: var(--text-2);
}

.shop-repay-countdown strong {
  font-size: 17px;
  color: var(--info);
  font-variant-numeric: tabular-nums;
}

.shop-repay-countdown strong.is-urgent {
  color: var(--danger-text);
}

.shop-repay-countdown span {
  font-size: 12px;
  color: var(--text-3);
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
  .shop-fields {
    grid-template-columns: 1fr;
  }
}

@media (max-width: 480px) {
  .shop-page {
    padding: 14px 10px 40px;
  }
  .shop-card {
    padding: 16px;
  }
  .shop-cdk-box {
    flex-direction: column;
    align-items: stretch;
  }
  .shop-cdk-copy {
    width: 100%;
  }
}
</style>
