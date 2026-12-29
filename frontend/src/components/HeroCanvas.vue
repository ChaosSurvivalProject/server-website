<template>
  <canvas ref="canvasEl" class="hero-canvas" aria-hidden="true"></canvas>
</template>

<script>
import { themeState } from '../utils/theme.js';

/**
 * HeroCanvas — 首屏星穹粒子画布
 *
 * 纯装饰层，不参与交互 / 不抢事件（pointer-events: none）。
 * 特性：
 *  - 三层视差星野（远景细星 / 中景亮星 / 近景星尘），缓慢漂移 + 呼吸闪烁
 *  - 星座连线：邻近亮星之间动态生成能量连线，随指针靠近点亮
 *  - 指针斥力场：鼠标拂过星野时星点被轻轻推开并回弹
 *  - 随机流星（带拖尾），营造「星穹」氛围
 *  - 鼠标视差：星层随指针轻微位移，形成纵深
 *  - 跟随全站浅 / 深主题调整亮度
 *  - 移动端降密度、 prefers-reduced-motion 只绘一帧、页面隐藏 / 画布离屏自动暂停
 *  - SSR 安全：所有 DOM / canvas 访问都在 mounted 之后
 */
export default {
  name: 'HeroCanvas',
  // 画布状态不参与模板渲染。避免每帧读写上百个粒子时触发 Vue 深层代理。
  created() {
    this.pointer = { x: 0, y: 0, tx: 0, ty: 0, px: 0, py: 0, active: false };
    this.meteors = [];
    this.nextMeteor = 1800;
    this.visible = false;
    this.running = false;
  },
  mounted() {
    const canvas = this.$refs.canvasEl;
    if (!canvas || !canvas.getContext) return;
    this.ctx = canvas.getContext('2d', { alpha: true });
    if (!this.ctx) return;

    this.motion = window.matchMedia('(prefers-reduced-motion: reduce)');
    this.motion.addEventListener?.('change', this.syncAnimation);
    document.addEventListener('visibilitychange', this.syncAnimation);
    if ('ResizeObserver' in window) {
      this.resizeObserver = new ResizeObserver(this.resize);
      this.resizeObserver.observe(canvas);
    } else {
      window.addEventListener('resize', this.resize);
      this.resize();
    }
    if ('IntersectionObserver' in window) {
      this.observer = new IntersectionObserver(([entry]) => {
        this.visible = entry.isIntersecting;
        this.syncAnimation();
      });
      this.observer.observe(canvas);
    } else {
      this.visible = true;
      this.syncAnimation();
    }
    this.$watch(() => themeState.resolved, this.syncAnimation);
  },
  beforeUnmount() {
    this.pause();
    this.motion?.removeEventListener?.('change', this.syncAnimation);
    document.removeEventListener('visibilitychange', this.syncAnimation);
    window.removeEventListener('resize', this.resize);
    this.resizeObserver?.disconnect();
    this.observer?.disconnect();
  },
  methods: {
    movePointer(x, y, px, py) {
      Object.assign(this.pointer, { px: x, py: y, tx: px * 2, ty: py * 2, active: true });
    },
    clearPointer() {
      Object.assign(this.pointer, { active: false, tx: 0, ty: 0 });
    },
    syncAnimation() {
      if (!this.$refs.canvasEl || !this.stars || document.hidden || !this.visible) {
        this.pause();
      } else if (this.motion.matches) {
        this.pause();
        this.draw(0);
      } else {
        this.start();
      }
    },
    resize() {
      const canvas = this.$refs.canvasEl;
      if (!canvas) return;
      const width = canvas.clientWidth;
      const height = canvas.clientHeight;
      if (!width || !height) return;
      // 限制高分屏全幅画布的像素量，避免每帧清空数百万个额外像素。
      const dpr = Math.min(window.devicePixelRatio || 1, 1.5, Math.sqrt(2500000 / (width * height)));
      if (this.width === width && this.height === height && this.dpr === dpr) return;
      this.width = width;
      this.height = height;
      this.dpr = dpr;
      this.isMobile = width <= 768;
      canvas.width = Math.round(width * dpr);
      canvas.height = Math.round(height * dpr);
      this.ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      this.seedStars();
      this.syncAnimation();
    },
    seedStars() {
      const area = this.width * this.height;
      const base = this.isMobile ? 60 : 150;
      const count = Math.min(Math.round((area / 1440000) * base), this.isMobile ? 90 : 220);
      this.stars = Array.from({ length: count }, () => {
        const layer = Math.random();
        const depth = layer < 0.55 ? 0.3 : layer < 0.85 ? 0.65 : 1;
        return {
          x: Math.random() * this.width,
          y: Math.random() * this.height,
          r: (0.5 + Math.random() * 1.5) * depth + (depth === 1 ? 0.6 : 0),
          depth,
          vx: (Math.random() - 0.5) * 0.12 * depth,
          vy: (-0.05 - Math.random() * 0.18) * depth,
          phase: Math.random() * Math.PI * 2,
          twinkle: 0.6 + Math.random() * 1.8,
          accent: Math.random() < 0.22,
          ox: 0,
          oy: 0
        };
      });
      this.nodes = this.stars.filter(s => s.depth >= 0.65);
    },
    spawnMeteor() {
      const fromLeft = Math.random() < 0.65;
      this.meteors.push({
        x: fromLeft ? Math.random() * this.width * 0.7 : this.width * (0.35 + Math.random() * 0.65),
        y: Math.random() * this.height * 0.4,
        vx: (fromLeft ? 1 : -1) * (7 + Math.random() * 5),
        vy: 3.5 + Math.random() * 3,
        len: 90 + Math.random() * 90,
        life: 0,
        maxLife: 55 + Math.random() * 25
      });
    },
    start() {
      if (this.running) return;
      this.running = true;
      this.lastTime = performance.now();
      const tick = (now) => {
        if (!this.running) return;
        // 星空只需约 30 fps，按实际时间步进，不随高刷屏加倍绘制。
        const elapsed = now - this.lastTime;
        if (elapsed >= 1000 / 30 - 1) {
          this.lastTime = now;
          this.draw(Math.min(elapsed / 16.67, 3));
        }
        this.raf = requestAnimationFrame(tick);
      };
      this.raf = requestAnimationFrame(tick);
    },
    pause() {
      this.running = false;
      if (this.raf) cancelAnimationFrame(this.raf);
      this.raf = 0;
    },
    draw(dt) {
      const ctx = this.ctx;
      if (!ctx) return;
      const w = this.width;
      const h = this.height;
      ctx.clearRect(0, 0, w, h);

      // 跟随速度和回弹系数按时间步长计算，一帧只算一次。
      const pointer = this.pointer;
      const follow = 1 - Math.pow(0.95, dt);
      const decay = Math.pow(0.92, dt);
      const brightness = themeState.resolved === 'dark' ? 1 : 0.8;
      pointer.x += (pointer.tx - pointer.x) * follow;
      pointer.y += (pointer.ty - pointer.y) * follow;

      const now = performance.now();
      const t = now * 0.001;

      // 指针斥力：星点被轻轻推开，再靠弹性回归原位
      for (const s of this.stars) {
        if (pointer.active && !this.isMobile) {
          const dx = s.x + s.ox - pointer.px;
          const dy = s.y + s.oy - pointer.py;
          const distanceSq = dx * dx + dy * dy;
          const radius = 135;
          if (distanceSq > 0.01 && distanceSq < radius * radius) {
            const dist = Math.sqrt(distanceSq);
            const force = (1 - dist / radius) * 2.6 * s.depth;
            s.ox += (dx / dist) * force * dt;
            s.oy += (dy / dist) * force * dt;
          }
        }
        s.ox *= decay;
        s.oy *= decay;
        s.x += s.vx * dt;
        s.y += s.vy * dt;
        if (s.y < -10) { s.y = h + 10; s.x = Math.random() * w; }
        if (s.x < -10) s.x = w + 10;
        if (s.x > w + 10) s.x = -10;
        s.px = s.x + s.ox + pointer.x * s.depth * 18;
        s.py = s.y + s.oy + pointer.y * s.depth * 12;
      }

      // 星座连线：近景亮星间生成能量网，靠近指针时点亮
      const nodes = this.nodes;
      const linkDist = this.isMobile ? 110 : 145;
      // 颜色保持不变，只改透明度，避免为每颗星每帧拼接、解析 CSS 色值。
      ctx.strokeStyle = '#6ee7b7';
      ctx.lineWidth = 0.7;
      for (let i = 0; i < nodes.length; i++) {
        const a = nodes[i];
        for (let j = i + 1; j < nodes.length; j++) {
          const b = nodes[j];
          const dx = a.px - b.px;
          const dy = a.py - b.py;
          const distanceSq = dx * dx + dy * dy;
          if (distanceSq > linkDist * linkDist) continue;
          const d = Math.sqrt(distanceSq);
          let strength = (1 - d / linkDist) * 0.16;
          if (pointer.active) {
            const midx = (a.px + b.px) / 2;
            const midy = (a.py + b.py) / 2;
            const pd = Math.hypot(midx - pointer.px, midy - pointer.py);
            if (pd < 230) strength += (1 - pd / 230) * 0.32;
          }
          ctx.globalAlpha = Math.min(strength, 0.5);
          ctx.beginPath();
          ctx.moveTo(a.px, a.py);
          ctx.lineTo(b.px, b.py);
          ctx.stroke();
        }
      }

      ctx.strokeStyle = '#bef2ff';
      for (const s of this.stars) {
        const px = s.px;
        const py = s.py;
        const alpha = (0.25 + 0.55 * (0.5 + 0.5 * Math.sin(t * s.twinkle + s.phase))) * brightness;

        ctx.beginPath();
        ctx.arc(px, py, s.r, 0, Math.PI * 2);
        ctx.globalAlpha = alpha;
        ctx.fillStyle = s.accent ? '#6ee7b7' : '#e2eeff';
        ctx.fill();

        // 近景亮星加十字星芒
        if (s.depth === 1 && s.r > 1.8 && alpha > 0.55) {
          ctx.globalAlpha = alpha * 0.5;
          ctx.beginPath();
          ctx.moveTo(px - s.r * 3.2, py);
          ctx.lineTo(px + s.r * 3.2, py);
          ctx.moveTo(px, py - s.r * 3.2);
          ctx.lineTo(px, py + s.r * 3.2);
          ctx.stroke();
        }
      }

      // 流星渐变自带透明度，不能沿用最后一颗星的 alpha。
      ctx.globalAlpha = 1;
      if (!this.isMobile && dt > 0) {
        this.nextMeteor -= dt * 16.67;
        if (this.nextMeteor <= 0) {
          this.spawnMeteor();
          this.nextMeteor = 2600 + Math.random() * 4200;
        }
      }
      for (let i = this.meteors.length - 1; i >= 0; i--) {
        const m = this.meteors[i];
        m.x += m.vx * dt;
        m.y += m.vy * dt;
        m.life += dt;
        const fade = Math.max(0, 1 - m.life / m.maxLife);
        const grad = ctx.createLinearGradient(m.x, m.y, m.x - m.vx * (m.len / 9), m.y - m.vy * (m.len / 9));
        grad.addColorStop(0, `rgba(167, 243, 208, ${(0.9 * fade).toFixed(3)})`);
        grad.addColorStop(0.35, `rgba(125, 211, 252, ${(0.45 * fade).toFixed(3)})`);
        grad.addColorStop(1, 'rgba(125, 211, 252, 0)');
        ctx.strokeStyle = grad;
        ctx.lineWidth = 1.8;
        ctx.lineCap = 'round';
        ctx.beginPath();
        ctx.moveTo(m.x, m.y);
        ctx.lineTo(m.x - m.vx * (m.len / 9), m.y - m.vy * (m.len / 9));
        ctx.stroke();
        if (m.life >= m.maxLife || m.x < -150 || m.x > w + 150 || m.y > h + 150) {
          this.meteors.splice(i, 1);
        }
      }
    }
  }
};
</script>

<style scoped>
.hero-canvas {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  display: block;
  pointer-events: none;
  z-index: 0;
}
</style>
