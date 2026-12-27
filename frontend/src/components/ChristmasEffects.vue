<template>
  <!-- 节日特效层：纯装饰，aria-hidden + pointer-events:none，不参与交互与读屏。
       总开关关闭时整个层不渲染；飘雪再受独立开关控制（关掉仍保留配色与祝福牌）。 -->
  <div v-if="festivalState.christmasEnabled" class="xmas-layer" aria-hidden="true">
    <canvas v-if="festivalState.christmasSnow" ref="snowCanvas" class="xmas-snow-canvas"></canvas>
    <div v-if="festivalState.christmasGreeting" class="xmas-greeting">
      <span class="xmas-greeting-icon">🎄</span>
      <span class="xmas-greeting-text">{{ festivalState.christmasGreeting }}</span>
    </div>
  </div>
</template>

<script>
import { festivalState } from "../utils/festival.js";

/** 飘雪密度上限：按视口宽度自适应，窄屏（手机）明显减少，避免掉帧 */
const MAX_FLAKES = 46;
const MIN_FLAKES = 18;

export default {
  name: "ChristmasEffects",
  setup() {
    return { festivalState };
  },
  data() {
    return {
      rafId: 0,
      lastTs: 0,
      width: 0,
      height: 0,
      dpr: 1,
      reducedMotion: false,
      _resizeTimer: 0,
    };
  },
  watch: {
    // 后台把总开关 / 飘雪单独开关切换时，画布随 v-if 销毁重建，这里跟着起停
    "festivalState.christmasSnow"() {
      this.syncSnow();
    },
    "festivalState.christmasEnabled"() {
      this.syncSnow();
    },
  },
  created() {
    // 雪花数组刻意不放 data：每帧都会改坐标，避免 100+ 个对象被 Vue 响应式代理
    this._flakes = [];
  },
  mounted() {
    this.reducedMotion =
      typeof window !== "undefined" &&
      window.matchMedia &&
      window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    this._onResize = () => {
      window.clearTimeout(this._resizeTimer);
      this._resizeTimer = window.setTimeout(() => this.resizeSnow(), 160);
    };
    this._onVisibility = () => {
      if (document.hidden) this.stopSnow();
      else if (this.festivalState.christmasEnabled && this.festivalState.christmasSnow) {
        this.startSnow();
      }
    };
    window.addEventListener("resize", this._onResize);
    document.addEventListener("visibilitychange", this._onVisibility);
    this.syncSnow();
  },
  beforeUnmount() {
    this.stopSnow();
    window.removeEventListener("resize", this._onResize);
    document.removeEventListener("visibilitychange", this._onVisibility);
    window.clearTimeout(this._resizeTimer);
  },
  methods: {
    /** 总开关 + 飘雪开关 → 画布起停（等 v-if 把 canvas 渲染出来再初始化尺寸） */
    syncSnow() {
      this.$nextTick(() => {
        const should =
          this.festivalState.christmasEnabled && this.festivalState.christmasSnow;
        if (should) this.startSnow();
        else this.stopSnow();
      });
    },

    /** 建立画布尺寸（按 DPR 缩放，最多 2 倍，兼顾清晰度与性能） */
    resizeSnow() {
      const canvas = this.$refs.snowCanvas;
      if (!canvas) return;
      const w = window.innerWidth;
      const h = window.innerHeight;
      this.dpr = Math.min(window.devicePixelRatio || 1, 2);
      this.width = w;
      this.height = h;
      canvas.width = Math.floor(w * this.dpr);
      canvas.height = Math.floor(h * this.dpr);
      canvas.style.width = w + "px";
      canvas.style.height = h + "px";
      const ctx = canvas.getContext("2d");
      if (ctx) ctx.setTransform(this.dpr, 0, 0, this.dpr, 0, 0);
      this.createFlakes();
    },

    createFlakes() {
      const target = Math.round(
        Math.min(MAX_FLAKES, Math.max(MIN_FLAKES, this.width / 12))
      );
      const flakes = [];
      for (let i = 0; i < target; i++) {
        flakes.push(this.makeFlake(true));
      }
      this._flakes = flakes;
    },

    makeFlake(initial) {
      const size = Math.random() * 1.9 + 0.7;
      return {
        x: Math.random() * this.width,
        // 初始化时纵向铺满，避免所有雪花同时从顶端落下
        y: initial ? Math.random() * this.height : -8,
        r: size,
        vy: size * 0.22 + Math.random() * 0.5,
        sway: Math.random() * 0.7 + 0.2,
        phase: Math.random() * Math.PI * 2,
        swaySpeed: Math.random() * 0.012 + 0.006,
        alpha: Math.random() * 0.28 + 0.22,
      };
    },

    startSnow() {
      const canvas = this.$refs.snowCanvas;
      if (!canvas) return;
      this.stopSnow();
      this.resizeSnow();
      const ctx = canvas.getContext("2d");
      if (!ctx) return;
      // 减少动效偏好：只静态铺一层雪，不做循环动画（避免前庭不适）
      if (this.reducedMotion) {
        this.drawFrame(ctx);
        return;
      }
      this.lastTs = 0;
      const loop = (ts) => {
        if (!this.lastTs) this.lastTs = ts;
        // dt 以 60fps 为基准归一，切后台回来不会瞬移
        const dt = Math.min((ts - this.lastTs) / 16.667, 3);
        this.lastTs = ts;
        this.stepFlakes(dt);
        this.drawFrame(ctx);
        this.rafId = window.requestAnimationFrame(loop);
      };
      this.rafId = window.requestAnimationFrame(loop);
    },

    stopSnow() {
      if (this.rafId) {
        window.cancelAnimationFrame(this.rafId);
        this.rafId = 0;
      }
      this.lastTs = 0;
    },

    stepFlakes(dt) {
      for (const f of this._flakes) {
        f.phase += f.swaySpeed * dt;
        f.x += Math.sin(f.phase) * f.sway * dt;
        f.y += f.vy * dt;
        if (f.y - f.r > this.height) {
          Object.assign(f, this.makeFlake(false));
          f.y = -f.r - Math.random() * 40;
        }
        if (f.x < -10) f.x = this.width + 10;
        else if (f.x > this.width + 10) f.x = -10;
      }
    },

    drawFrame(ctx) {
      ctx.clearRect(0, 0, this.width, this.height);
      // 浅色页面上纯白雪花几乎不可见：先铺一层冷灰蓝柔光再叠白色核心；
      // 深色主题把柔光换成白色光晕，两种主题下都能看清雪花层次。
      const dark =
        document.documentElement.getAttribute("data-theme") === "dark";
      for (const f of this._flakes) {
        ctx.globalAlpha = f.alpha * 0.28;
        ctx.fillStyle = dark ? "#ffffff" : "#8fb6e6";
        ctx.beginPath();
        ctx.arc(f.x, f.y, f.r * 1.9, 0, Math.PI * 2);
        ctx.fill();

        ctx.globalAlpha = f.alpha;
        ctx.fillStyle = "#ffffff";
        ctx.beginPath();
        ctx.arc(f.x, f.y, f.r, 0, Math.PI * 2);
        ctx.fill();
      }
      ctx.globalAlpha = 1;
    },
  },
};
</script>

<style scoped>
/* 特效层：盖在页面之上但不拦截任何点击（z-index 低于客服 10000 / 回到顶部 9999） */
.xmas-layer {
  position: fixed;
  inset: 0;
  z-index: 9997;
  pointer-events: none;
  overflow: hidden;
}

.xmas-snow-canvas {
  position: absolute;
  inset: 0;
  display: block;
  pointer-events: none;
}

/* 悬浮祝福牌：底部居中，避开右下角回到顶部 / 客服悬浮球 */
.xmas-greeting {
  position: fixed;
  left: 50%;
  bottom: 22px;
  transform: translateX(-50%);
  display: inline-flex;
  align-items: center;
  gap: 8px;
  max-width: calc(100vw - 180px);
  padding: 7px 16px;
  border-radius: 999px;
  border: 1px solid color-mix(in srgb, var(--xmas-gold, #f6c453) 65%, transparent);
  background: rgba(8, 14, 26, 0.88);
  -webkit-backdrop-filter: blur(14px);
  backdrop-filter: blur(14px);
  color: #f8fafc;
  font-size: 12px;
  line-height: 1.4;
  letter-spacing: 0.02em;
  box-shadow: 0 8px 26px rgba(0, 0, 0, 0.36),
    0 0 14px color-mix(in srgb, var(--xmas-gold, #f6c453) 22%, transparent);
  /* 祝福牌只做开场问候：约 9 秒后自动淡出，避免长期遮住页面正文 */
  animation: xmas-greeting-life 9s ease-in-out forwards;
}

.xmas-greeting-text {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.xmas-greeting-icon {
  flex-shrink: 0;
  font-size: 14px;
}

@keyframes xmas-greeting-life {
  0% {
    opacity: 0;
    transform: translate(-50%, 10px);
  }
  8% {
    opacity: 1;
    transform: translate(-50%, 0);
  }
  78% {
    opacity: 1;
    transform: translate(-50%, 0);
  }
  100% {
    opacity: 0;
    transform: translate(-50%, 6px);
    visibility: hidden;
  }
}

@media (max-width: 768px) {
  .xmas-greeting {
    bottom: 14px;
    max-width: calc(100vw - 110px);
    padding: 6px 12px;
    font-size: 12px;
  }
}

@media (prefers-reduced-motion: reduce) {
  .xmas-greeting {
    animation: none;
  }
}
</style>
