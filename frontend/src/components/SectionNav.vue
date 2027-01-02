<template>
  <nav class="section-nav" v-show="showNav">
    <div class="section-nav-inner">
      <div class="nav-title">目录</div>
      <ul class="nav-list">
        <li
          v-for="item in sections"
          :key="item.id"
          class="nav-item"
          :class="{ active: activeSection === item.id }"
        >
          <a :href="'#' + item.id" @click.prevent="scrollTo(item.id)">
            <span class="nav-dot"></span>
            <span class="nav-label">{{ item.label }}</span>
          </a>
        </li>
      </ul>
    </div>
  </nav>
</template>

<script>
export default {
  name: "SectionNav",
  data() {
    return {
      showNav: false,
      activeSection: "home-hero",
      sections: [
        { id: "home-hero", label: "首页" },
        { id: "status", label: "服务状态" },
        { id: "factions", label: "阵营对抗" },
        { id: "features", label: "特色功能" },
        { id: "join-us", label: "加入方式" },
        { id: "forum", label: "玩家社区" },
      ],
    };
  },
  mounted() {
    window.addEventListener("scroll", this.handleScroll);
    this.handleScroll();
  },
  beforeUnmount() {
    window.removeEventListener("scroll", this.handleScroll);
  },
  methods: {
    handleScroll() {
      const scrollY = window.scrollY;
      // 超过首屏后显示导航
      this.showNav = scrollY > 300;

      // 找到当前可见的 section
      for (let i = this.sections.length - 1; i >= 0; i--) {
        const el = document.getElementById(this.sections[i].id);
        if (el) {
          const rect = el.getBoundingClientRect();
          if (rect.top <= 200) {
            this.activeSection = this.sections[i].id;
            break;
          }
        }
      }
    },
    scrollTo(id) {
      const el = document.getElementById(id);
      if (el) {
        el.scrollIntoView({ behavior: "smooth" });
      }
    },
  },
};
</script>

<style scoped>
.section-nav {
  position: fixed;
  right: 30px;
  top: 50%;
  transform: translateY(-50%);
  z-index: 1000;
  transition: opacity 0.3s ease;
}

.section-nav-inner {
  background: rgba(10, 17, 32, 0.78);
  -webkit-backdrop-filter: blur(18px) saturate(140%);
  backdrop-filter: blur(18px) saturate(140%);
  border: 1px solid color-mix(in srgb, var(--brand) 25%, rgba(255, 255, 255, 0.12));
  box-shadow: 0 16px 44px rgba(0, 0, 0, 0.28), inset 0 1px 0 rgba(255, 255, 255, 0.08);
  padding: 14px 14px 12px;
  border-radius: 16px;
  min-width: 132px;
}

.nav-title {
  font-size: 10px;
  font-weight: 800;
  letter-spacing: 2px;
  color: #6ee7b7;
  margin-bottom: 10px;
  padding-bottom: 8px;
  border-bottom: 1px solid rgba(255, 255, 255, 0.1);
  text-align: center;
}

.nav-list {
  list-style: none;
  padding: 0;
  margin: 0;
}

.nav-item {
  margin-bottom: 3px;
}

.nav-item:last-child {
  margin-bottom: 0;
}

.nav-item a {
  position: relative;
  display: flex;
  align-items: center;
  gap: 9px;
  padding: 7px 10px;
  text-decoration: none;
  color: rgba(226, 232, 240, 0.66);
  font-size: 12px;
  font-weight: 500;
  border-radius: 9px;
  transition: all 0.25s cubic-bezier(0.2, 0.8, 0.2, 1);
  cursor: pointer;
}

.nav-item a:hover {
  color: #fff;
  background: rgba(255, 255, 255, 0.07);
}

.nav-item.active a {
  color: #fff;
  font-weight: 700;
  background: color-mix(in srgb, var(--brand) 22%, transparent);
  box-shadow: inset 2px 0 0 var(--brand), 0 0 16px color-mix(in srgb, var(--brand) 18%, transparent);
}

.nav-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  border: 1px solid rgba(255, 255, 255, 0.38);
  background: transparent;
  flex-shrink: 0;
  transition: all 0.25s ease;
}

.nav-item.active .nav-dot {
  border-color: #6ee7b7;
  background: #6ee7b7;
  box-shadow: 0 0 8px #6ee7b7;
}

.nav-item a:hover .nav-dot {
  border-color: #6ee7b7;
}

.nav-label {
  white-space: nowrap;
}

/* 响应式 */
@media (max-width: 1200px) {
  .section-nav {
    right: 10px;
  }
  .section-nav-inner {
    padding: 12px 14px;
    min-width: 100px;
  }
  .nav-item a {
    font-size: 12px;
    padding: 4px 6px;
  }
}

@media (max-width: 768px) {
  .section-nav {
    display: none !important;
  }
}
</style>
