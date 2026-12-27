<template>
  <canvas ref="canvasEl" class="hero-canvas" aria-hidden="true"></canvas>
</template>

<script>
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
 *  - 自动读取 <html data-theme> 与 --brand 令牌，浅 / 深双主题即时适配
 *  - 移动端降密度、 prefers-reduced-motion 只绘一帧、页面隐藏 / 画布离屏自动暂停
 *  - SSR 安全：所有 DOM / canvas 访问都在 mounted 之后
 */
export default {
  name: 'HeroCanvas',
  data() {
    return {
      width: 0,
      height: 0,
      dpr: 1,
      stars: [],
      meteors: [],
      pointer: { x: 0, y: 0, tx: 0, ty: 0, px: -9999, py: -9999, active: false },
      accent: '#4caf50',
      dark: false,
      raf: 0,
      running: false,
      visible: true,
      lastTime: 0,
      nextMeteor: 1800
    };
  },
  mounted() {
    const canvas = this.$refs.canvasEl;
    if (!canvas || !canvas.getContext) return;
    this.ctx = canvas.getContext('2d', { alpha: true });
    if (!this.ctx) return;

    this.reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    this.isMobile = window.innerWidth <= 768;

    this.syncTheme();
    this.resize();
    this.seedStars();

    this.onResize = () => {
      this.isMobile = window.innerWidth <= 768;
      this.resize();
      this.seedStars();
    };
    this.onPointerMove = (e) => {
      const rect = canvas.getBoundingClientRect();
      this.pointer.tx = ((e.clientX - rect.left) / Math.max(rect.width, 1) - 0.5) * 2;
      this.pointer.ty = ((e.clientY - rect.top) / Math.max(rect.height, 1) - 0.5) * 2;
      this.pointer.px = e.clientX - rect.left;
      this.pointer.py = e.clientY - rect.top;
      this.pointer.active = true;
    };
    this.onPointerLeave = () => {
      this.pointer.active = false;
      this.pointer.tx = 0;
      this.pointer.ty = 0;
    };
    this.onVisibility = () => {
      if (document.hidden) this.pause();
      else if (this.visible) this.start();
    };
    this.onThemeChange = () => {
      this.syncTheme();
      if (this.reduced) this.draw(0);
    };

    window.addEventListener('resize', this.onResize, { passive: true });
    window.addEventListener('pointermove', this.onPointerMove, { passive: true });
    canvas.parentElement.addEventListener('pointerleave', this.onPointerLeave, { passive: true });
    document.addEventListener('visibilitychange', this.onVisibility);

    this.observer = new IntersectionObserver((entries) => {
      this.visible = !!(entries[0] && entries[0].isIntersecting);
      if (this.visible && !document.hidden) this.start();
      else this.pause();
    }, { threshold: 0 });
    this.observer.observe(canvas);

    this.themeObserver = new MutationObserver(this.onThemeChange);
    this.themeObserver.observe(document.documentElement, {
      attributes: true,
      attributeFilter: ['data-theme', 'style']
    });

    if (this.reduced) this.draw(0);
    else this.start();
  },
  beforeUnmount() {
    this.pause();
    window.removeEventListener('resize', this.onResize);
    window.removeEventListener('pointermove', this.onPointerMove);
    if (this.$refs.canvasEl && this.$refs.canvasEl.parentElement) {
      this.$refs.canvasEl.parentElement.removeEventListener('pointerleave', this.onPointerLeave);
    }
    document.removeEventListener('visibilitychange', this.onVisibility);
    if (this.observer) this.observer.disconnect();
    if (this.themeObserver) this.themeObserver.disconnect();
  },
  methods: {
    syncTheme() {
      const root = document.documentElement;
      this.dark = root.getAttribute('data-theme') === 'dark';
      const brand = getComputedStyle(root).getPropertyValue('--brand').trim();
      this.accent = brand || (this.dark ? '#66bb6a' : '#4caf50');
    },
    resize() {
      const canvas = this.$refs.canvasEl;
      const rect = canvas.parentElement.getBoundingClientRect();
      this.width = Math.max(rect.width, 320);
      this.height = Math.max(rect.height, 400);
      this.dpr = Math.min(window.devicePixelRatio || 1, 2);
      canvas.width = Math.round(this.width * this.dpr);
      canvas.height = Math.round(this.height * this.dpr);
      this.ctx.setTransform(this.dpr, 0, 0, this.dpr, 0, 0);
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
          accent: Math.random() < 0.22
        };
      });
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
      if (this.running || this.reduced) return;
      this.running = true;
      this.lastTime = performance.now();
      const tick = (now) => {
        if (!this.running) return;
        const dt = Math.min((now - this.lastTime) / 16.67, 3);
        this.lastTime = now;
        this.draw(dt);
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

      // 指针平滑跟随
      this.pointer.x += (this.pointer.tx - this.pointer.x) * 0.05;
      this.pointer.y += (this.pointer.ty - this.pointer.y) * 0.05;

      const now = performance.now();
      const t = now * 0.001;

      // 指针斥力：星点被轻轻推开，再靠弹性回归原位
      for (const s of this.stars) {
        if (s.ox === undefined) s.ox = 0;
        if (s.oy === undefined) s.oy = 0;
        if (this.pointer.active && !this.isMobile) {
          const dx = s.x + s.ox - this.pointer.px;
          const dy = s.y + s.oy - this.pointer.py;
          const dist = Math.hypot(dx, dy);
          const radius = 135;
          if (dist > 0.1 && dist < radius) {
            const force = (1 - dist / radius) * 2.6 * s.depth;
            s.ox += (dx / dist) * force * dt;
            s.oy += (dy / dist) * force * dt;
          }
        }
        s.ox *= Math.pow(0.92, dt);
        s.oy *= Math.pow(0.92, dt);
        s.x += s.vx * dt;
        s.y += s.vy * dt;
        if (s.y < -10) { s.y = h + 10; s.x = Math.random() * w; }
        if (s.x < -10) s.x = w + 10;
        if (s.x > w + 10) s.x = -10;
        s.px = s.x + s.ox + this.pointer.x * s.depth * 18;
        s.py = s.y + s.oy + this.pointer.y * s.depth * 12;
      }

      // 星座连线：近景亮星间生成能量网，靠近指针时点亮
      const nodes = this.stars.filter((s) => s.depth >= 0.65);
      const linkDist = this.isMobile ? 110 : 145;
      ctx.lineWidth = 0.7;
      for (let i = 0; i < nodes.length; i++) {
        const a = nodes[i];
        for (let j = i + 1; j < nodes.length; j++) {
          const b = nodes[j];
          const d = Math.hypot(a.px - b.px, a.py - b.py);
          if (d > linkDist) continue;
          let strength = (1 - d / linkDist) * 0.16;
          if (this.pointer.active) {
            const midx = (a.px + b.px) / 2;
            const midy = (a.py + b.py) / 2;
            const pd = Math.hypot(midx - this.pointer.px, midy - this.pointer.py);
            if (pd < 230) strength += (1 - pd / 230) * 0.32;
          }
          ctx.strokeStyle = `rgba(110, 231, 183, ${Math.min(strength, 0.5).toFixed(3)})`;
          ctx.beginPath();
          ctx.moveTo(a.px, a.py);
          ctx.lineTo(b.px, b.py);
          ctx.stroke();
        }
      }

      for (const s of this.stars) {
        const px = s.px;
        const py = s.py;
        const alpha = (0.25 + 0.55 * (0.5 + 0.5 * Math.sin(t * s.twinkle + s.phase))) * (this.dark ? 1 : 0.8);

        ctx.beginPath();
        ctx.arc(px, py, s.r, 0, Math.PI * 2);
        ctx.fillStyle = s.accent
          ? `rgba(110, 231, 183, ${alpha.toFixed(3)})`
          : `rgba(226, 238, 255, ${alpha.toFixed(3)})`;
        ctx.fill();

        // 近景亮星加十字星芒
        if (s.depth === 1 && s.r > 1.8 && alpha > 0.55) {
          ctx.strokeStyle = `rgba(190, 242, 255, ${(alpha * 0.5).toFixed(3)})`;
          ctx.lineWidth = 0.7;
          ctx.beginPath();
          ctx.moveTo(px - s.r * 3.2, py);
          ctx.lineTo(px + s.r * 3.2, py);
          ctx.moveTo(px, py - s.r * 3.2);
          ctx.lineTo(px, py + s.r * 3.2);
          ctx.stroke();
        }
      }

      // 流星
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
