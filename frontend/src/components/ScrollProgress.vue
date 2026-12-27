<template>
  <div class="scroll-progress" aria-hidden="true">
    <div class="scroll-progress-bar" :style="{ transform: `scaleX(${progress})` }"></div>
  </div>
</template>

<script>
/** 顶部阅读进度条：随滚动平滑推进，渐变品牌色 + 发光末端。SSR 安全。 */
export default {
  name: 'ScrollProgress',
  data() {
    return { progress: 0 };
  },
  mounted() {
    this.onScroll = () => {
      const doc = document.documentElement;
      const max = doc.scrollHeight - window.innerHeight;
      this.progress = max > 0 ? Math.min(1, Math.max(0, window.scrollY / max)) : 0;
    };
    window.addEventListener('scroll', this.onScroll, { passive: true });
    window.addEventListener('resize', this.onScroll, { passive: true });
    this.onScroll();
  },
  beforeUnmount() {
    window.removeEventListener('scroll', this.onScroll);
    window.removeEventListener('resize', this.onScroll);
  }
};
</script>

<style scoped>
.scroll-progress {
  position: fixed;
  top: 0;
  left: 0;
  right: 0;
  height: 3px;
  z-index: 2000;
  pointer-events: none;
  background: transparent;
}
.scroll-progress-bar {
  height: 100%;
  width: 100%;
  transform-origin: left center;
  background: linear-gradient(90deg, var(--brand), #22d3ee 55%, #a78bfa);
  box-shadow: 0 0 12px color-mix(in srgb, var(--brand) 70%, transparent);
  transition: transform 0.08s linear;
}
</style>
