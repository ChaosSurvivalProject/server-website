<template>
  <section id="status" class="server-status" aria-label="实时服务状态">
    <img class="server-island" :src="island" width="1024" height="544" alt="" />

    <div class="status-heading">
      <h2>实时服务状态</h2>
      <span class="status-state" :class="state" role="status">
        {{ stateLabels[state] }}
      </span>
      <button
        type="button"
        class="refresh-status"
        :disabled="refreshing || state === 'loading'"
        aria-label="刷新服务器状态"
        title="立即刷新 · 每 30 秒自动更新"
        @click="refresh"
      >
        <span v-if="updatedAt">{{ updatedAt }}<span class="refresh-caption"> 更新</span></span>
        <span v-else class="refresh-caption">{{ state === 'error' ? '重新检测' : '每 30 秒更新' }}</span>
        <i class="fa-solid fa-rotate-right" :class="{ 'fa-spin': refreshing }" aria-hidden="true"></i>
      </button>
    </div>

    <dl class="server-metrics">
      <div>
        <dt>在线玩家</dt>
        <dd class="players">
          {{ players ?? '—' }}<small v-if="capacity">/{{ capacity }}</small>
        </dd>
      </div>
      <div>
        <dt>服务延迟</dt>
        <dd>{{ ping ?? '—' }}<small v-if="ping">ms</small></dd>
      </div>
      <div>
        <dt>{{ version ? '游戏版本' : '推荐版本' }}</dt>
        <dd :title="version ? stats.info.version : undefined">{{ version || recommendedVersion }}</dd>
      </div>
      <div>
        <dt>对抗阵营</dt>
        <dd>{{ factionCount }}</dd>
      </div>
    </dl>

    <div class="server-connect">
      <div class="server-endpoint">
        <div class="address-label">
          <i class="fa-solid fa-server" aria-hidden="true"></i>
          {{ server?.name ? `${server.name} · ` : '' }}服务器地址
        </div>
        <code v-if="address" class="server-address">{{ address }}</code>
        <span v-else>{{ state === 'loading' || refreshing ? '正在获取地址…' : '地址暂不可用' }}</span>
      </div>
      <button type="button" class="copy-address" :disabled="!address" @click="copyAddress">
        <i class="fa-solid" :class="copyResult === '已复制' ? 'fa-check' : 'fa-copy'" aria-hidden="true"></i>
        <span aria-live="polite">{{ copyResult || '复制地址' }}</span>
      </button>
    </div>
  </section>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, ref } from 'vue';
import { serverConfigAPI, serverMonitorAPI } from '../api/api.js';
import { copyText } from '../utils/clipboard.js';
import island from '../assets/images/server-island.webp';

defineProps({ recommendedVersion: String, factionCount: String });
const emit = defineEmits(['address-change']);
const server = ref(null);
const address = computed(() => {
  const s = server.value;
  return s?.display || (s?.address && s.port ? `${s.address}:${s.port}` : '');
});
const stateLabels = { loading: '检测中', online: '在线', offline: '离线', error: '状态未知' };
const stats = ref(null);
const state = computed(() => {
  if (!stats.value) return 'loading';
  const status = stats.value.status;
  return status === 'online' || status === 'offline' ? status : 'error';
});
const online = computed(() => state.value === 'online');
const version = computed(() => {
  // 保留代理返回的多版本信息（如 Requires MC 1.8 / 1.21），不只取第一个版本。
  if (!online.value) return '';
  const raw = stats.value.info?.version || '';
  return raw.match(/\d+\.\d+(?:\.\d+)?(?:\s*[/~-]\s*\d+\.\d+(?:\.\d+)?)?/)?.[0].replace(/\s/g, '');
});
const capacity = computed(() => online.value && stats.value.maxPlayers > 0 ? stats.value.maxPlayers : null);
const ping = computed(() => online.value && stats.value.ping > 0 ? stats.value.ping : null);
const players = computed(() => {
  if (!online.value) return null;
  const count = stats.value.onlinePlayers;
  // TCP 兜底时三个数字均为 0，不能误报空服；有真实监控数据时保留 0 人。
  return count > 0 || capacity.value || ping.value || stats.value.info?.version ? count : null;
});

const updatedAt = ref('');
const refreshing = ref(false);
const copyResult = ref('');
let pollTimer, copyTimer;
let disposed = false;

async function refresh() {
  if (refreshing.value || document.hidden) return;
  clearTimeout(pollTimer);
  refreshing.value = true;
  try {
    // 同一次查询的地址、名称和状态必须属于同一台主服。
    const { servers = [], primary } = await serverConfigAPI.getServers();
    if (disposed) return;
    const next = servers.find(s => s.id === primary) || servers[0];
    const previousId = server.value?.id;
    const previousAddress = address.value;
    server.value = next;
    if (next?.id !== previousId || address.value !== previousAddress) {
      stats.value = null;
      updatedAt.value = '';
      copyResult.value = '';
    }
    if (!next) {
      emit('address-change', '');
      stats.value = { status: 'error' };
      return;
    }
    emit('address-change', address.value);
    const result = await serverMonitorAPI.getServerInfo(next.id);
    if (disposed) return;
    stats.value = result || { status: 'error' };
    updatedAt.value = state.value === 'error' ? '' : new Date().toLocaleTimeString('zh-CN', { hour12: false });
  } catch {
    stats.value = { status: 'error' };
    updatedAt.value = '';
    if (!server.value) emit('address-change', '');
  } finally {
    refreshing.value = false;
    if (!disposed && !document.hidden) pollTimer = setTimeout(refresh, 30000);
  }
}

async function copyAddress() {
  try {
    await copyText(address.value);
    copyResult.value = '已复制';
  } catch {
    copyResult.value = '请手动复制';
  }
  clearTimeout(copyTimer);
  copyTimer = setTimeout(() => { copyResult.value = ''; }, 2000);
}

onMounted(() => {
  refresh();
  document.addEventListener('visibilitychange', refresh);
});
onBeforeUnmount(() => {
  disposed = true;
  clearTimeout(pollTimer);
  clearTimeout(copyTimer);
  document.removeEventListener('visibilitychange', refresh);
});
</script>

<style scoped>
/* 直接排在星空上：浮岛、状态和连接地址共用一条中轴，不另画卡片。 */
.server-status {
  min-width: 0;
  container-type: inline-size;
  scroll-margin-top: 80px;
  text-align: left;
  font-variant-numeric: tabular-nums;
}
.server-island {
  display: block;
  width: 100%;
  height: auto;
  margin: 0 auto 12px;
  background: radial-gradient(ellipse closest-side, color-mix(in srgb, var(--xq-mint) 19%, transparent), transparent);
  pointer-events: none;
}
.status-heading, .server-connect {
  display: flex;
  align-items: center;
  gap: 14px;
  min-height: 44px;
}
.status-heading { flex-wrap: wrap; row-gap: 0; margin-bottom: 10px; }
.status-heading h2 {
  font-size: clamp(20px, 1.8vw, 25px);
  font-weight: 750;
  line-height: 1.4;
  overflow-wrap: anywhere;
}
.status-state {
  display: inline-flex;
  align-items: center;
  gap: 9px;
  font-size: 14px;
  font-weight: 600;
  color: var(--xq-muted);
}
.status-state.online { color: color-mix(in srgb, var(--success) 40%, var(--xq-mint)); }
.status-state.offline { color: color-mix(in srgb, var(--danger) 60%, white); }
.status-state.error { color: color-mix(in srgb, var(--warn) 65%, white); }
.status-state::before {
  content: '';
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: currentColor;
  box-shadow: 0 0 0 4px color-mix(in srgb, currentColor 13%, transparent);
}
.status-state.online::before { animation: signal 2.4s ease-out infinite; }
@keyframes signal {
  from { box-shadow: 0 0 0 0 color-mix(in srgb, currentColor 55%, transparent); }
  75%, to { box-shadow: 0 0 0 8px transparent; }
}
.server-status button {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  min-height: 44px;
  margin-left: auto;
  flex-shrink: 0;
  color: var(--xq-glass-text);
  background: none;
  border: 0;
  font: inherit;
  font-size: 12px;
  cursor: pointer;
  transition: background .2s, color .2s;
}
.server-status button:disabled { cursor: default; }
.server-status .refresh-status:hover:not(:disabled) { color: var(--xq-mint); }
.server-metrics {
  display: grid;
  grid-template-columns: 1.6fr 1fr 1.35fr .85fr;
  align-items: stretch;
  padding: 21px 0;
  border-block: 1px solid var(--xq-glass-line);
  text-align: center;
}
.server-metrics > div {
  display: flex;
  flex-direction: column-reverse;
  justify-content: space-between;
  gap: 5px;
  padding: 0 3px;
  min-width: 0;
  overflow-wrap: anywhere;
}
.server-metrics > div + div { border-left: 1px solid var(--xq-glass-line); }
dt, small { color: var(--xq-muted); font: 400 clamp(11px, 2.9cqi, 13px)/1.5 var(--font-mc); }
dd {
  font: 700 clamp(16px, 5.35cqi, 28px)/1.3 var(--font-mono);
  letter-spacing: -0.04em;
}
small { display: inline-block; margin-left: 3px; letter-spacing: normal; }
.players { color: var(--xq-mint); }
.server-connect { margin-top: 16px; color: var(--xq-muted); font-size: 14px; }
.server-endpoint { min-width: 0; overflow-wrap: anywhere; }
.address-label { font-size: 12px; margin-bottom: 2px; }
.address-label i { margin-right: 4px; }
.server-address {
  font: 600 clamp(15px, 1.3vw, 18px)/1.5 var(--font-mono);
  color: var(--xq-mint);
  user-select: all;
}
.server-status .copy-address {
  min-width: 104px;
  padding: 0 12px;
  border: 1px solid color-mix(in srgb, var(--xq-mint) 34%, transparent);
  border-radius: 10px;
  background: color-mix(in srgb, var(--xq-mint) 8%, transparent);
  color: var(--xq-mint);
  font-size: 13px;
  font-weight: 600;
}
.copy-address:disabled { opacity: .5; }
.server-status .copy-address:hover:not(:disabled) {
  background: var(--xq-mint);
  color: var(--xq-ink);
}
@container (max-width: 420px) {
  .server-metrics { padding-block: 15px; }
  .server-connect { gap: 8px; margin-top: 12px; }
  .server-address { font-size: 14px; }
  .status-heading { gap: 0 12px; margin-bottom: 6px; }
  .status-heading h2 { font-size: 18px; }
  .status-state { font-size: 13px; }
  .server-status .copy-address { min-width: 86px; font-size: 12px; padding: 0 8px; }
}
@media (max-width: 920px) {
  .server-island { width: min(92%, 348px); margin-bottom: 4px; }
  .server-connect {
    margin-top: 0;
    padding: 8px 10px 8px 14px;
    border-radius: 14px;
    background: color-mix(in srgb, var(--xq-glass-line) 45%, transparent);
  }
  .server-metrics { border-bottom: 0; }
}
@media (max-width: 480px) {
  .server-island { max-width: min(260px, 30svh); }
  .status-heading { column-gap: 10px; margin-bottom: 2px; }
  .status-heading h2 { font-size: 17px; }
  .server-status .refresh-status { min-width: 44px; gap: 6px; }
  /* 在线人数含容量、版本号可能是区间，给这两列多留些宽度。 */
  .server-metrics { grid-template-columns: 1.7fr 1fr 1.4fr .9fr; padding-block: 13px; }
  .server-metrics > div { gap: 3px; }
  dt { font-size: 12px; }
}
@container (max-width: 310px) {
  .refresh-caption { display: none; }
  .server-metrics { grid-template-columns: 1fr 1fr; row-gap: 12px; }
  .server-metrics > div:nth-child(3) { border-left: 0; }
  .server-address { font-size: 13px; }
}
</style>
