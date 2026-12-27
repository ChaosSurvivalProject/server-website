<template>
  <a href="#top" class="back-to-top" :class="{ visible: isVisible }" @click.prevent="scrollToTop" aria-label="回到顶部">
    <svg class="back-to-top-ring" viewBox="0 0 48 48" aria-hidden="true">
      <circle class="ring-track" cx="24" cy="24" r="21"></circle>
      <circle class="ring-fill" cx="24" cy="24" r="21" :style="{ strokeDashoffset: 132 - 132 * progress }"></circle>
    </svg>
    <i class="fa-solid fa-arrow-up"></i>
  </a>
</template>

<script>
export default {
  name: 'BackToTop',
  data() {
    return {
      isVisible: false,
      progress: 0
    }
  },
  mounted() {
    // 监听页面滚动事件
    window.addEventListener('scroll', this.handleScroll)
    // 初始化页面加载时检查按钮状态
    this.checkVisibility()
  },
  beforeUnmount() {
    // 移除事件监听
    window.removeEventListener('scroll', this.handleScroll)
  },
  methods: {
    handleScroll() {
      this.checkVisibility()
    },
    checkVisibility() {
      // 当页面滚动超过300px时显示按钮
      this.isVisible = window.scrollY > 300
      const max = document.documentElement.scrollHeight - window.innerHeight
      this.progress = max > 0 ? Math.min(1, Math.max(0, window.scrollY / max)) : 0
    },
    scrollToTop() {
      // 平滑滚动到顶部
      window.scrollTo({
        top: 0,
        behavior: 'smooth'
      })
    }
  }
}
</script>

<style scoped>
.back-to-top {
  position: fixed;
  bottom: 28px;
  right: 28px;
  width: 48px;
  height: 48px;
  background: rgba(10, 17, 32, 0.84);
  -webkit-backdrop-filter: blur(14px);
  backdrop-filter: blur(14px);
  color: #e2e8f0;
  border: 1px solid color-mix(in srgb, var(--brand) 34%, rgba(255, 255, 255, 0.12));
  border-radius: 50%;
  font-size: 16px;
  cursor: pointer;
  display: flex;
  align-items: center;
  justify-content: center;
  opacity: 0;
  visibility: hidden;
  transform: translateY(12px) scale(0.9);
  transition: opacity 0.3s ease, transform 0.35s cubic-bezier(0.2, 0.8, 0.2, 1), visibility 0.3s ease, color 0.25s ease, box-shadow 0.3s ease;
  z-index: 9999;
  text-decoration: none;
  touch-action: manipulation;
  box-shadow: 0 10px 30px rgba(0, 0, 0, 0.28);
}

.back-to-top.visible {
  opacity: 1;
  visibility: visible;
  transform: translateY(0) scale(1);
}

.back-to-top:hover {
  color: #6ee7b7;
  transform: translateY(-4px) scale(1.06);
  box-shadow: 0 14px 34px rgba(0, 0, 0, 0.36), 0 0 22px color-mix(in srgb, var(--brand) 32%, transparent);
}

.back-to-top:active {
  transform: translateY(0) scale(0.98);
}

.back-to-top-ring {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  transform: rotate(-90deg);
  pointer-events: none;
}
.ring-track {
  fill: none;
  stroke: rgba(255, 255, 255, 0.1);
  stroke-width: 2;
}
.ring-fill {
  fill: none;
  stroke: var(--brand);
  stroke-width: 2.5;
  stroke-linecap: round;
  stroke-dasharray: 132;
  transition: stroke-dashoffset 0.12s linear;
  filter: drop-shadow(0 0 4px color-mix(in srgb, var(--brand) 60%, transparent));
}

/* 响应式设计 */
@media (max-width: 768px) {
  .back-to-top {
    width: 42px;
    height: 42px;
    bottom: 18px;
    right: 18px;
    font-size: 14px;
  }
}
</style>