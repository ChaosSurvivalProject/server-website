<template>
  <div v-if="visible && !dismissed" class="site-banner" role="region" aria-label="站点公告横幅">
    <div class="site-banner-inner">
      <i class="fa-solid fa-bullhorn site-banner-icon" aria-hidden="true"></i>
      <span class="site-banner-text">
        <template v-for="(part, i) in cleanText.split(' · ')" :key="i">
          <span v-if="i" class="site-banner-sep"> · </span>
          <span class="site-banner-part">{{ part }}</span>
        </template>
      </span>
      <a
        v-if="config.linkUrl"
        :href="config.linkUrl"
        class="site-banner-link"
        :target="config.linkUrl.startsWith('/') ? undefined : '_blank'"
        :rel="config.linkUrl.startsWith('/') ? undefined : 'noopener'"
      >
        {{ config.linkText || '查看详情' }}
        <i class="fa-solid fa-arrow-right"></i>
      </a>
    </div>
    <button
      type="button"
      class="site-banner-close"
      aria-label="关闭横幅"
      title="关闭横幅"
      @click="dismiss"
    >
      <i class="fa-solid fa-xmark"></i>
    </button>
  </div>
</template>

<script>
/**
 * SiteBanner — 页面最顶部的全宽公告横幅（位于导航栏之上）
 * - 文案 / 链接来自后台「网站配置」banner.*，与首页原配置同源
 * - 手动关闭后按文案持久化到 localStorage；若后台换了新文案则自动重新出现
 * - 深色自包含配色，浅/深主题下均保持可读，不抢主题引擎调色权
 */
const STORAGE_KEY = 'XQ_banner_dismissed';

export default {
  name: 'SiteBanner',
  props: {
    config: {
      type: Object,
      default: () => ({
        enabled: false,
        text: '',
        linkText: '',
        linkUrl: ''
      })
    }
  },
  data() {
    return { dismissed: false };
  },
  computed: {
    visible() {
      return !!(this.config && this.config.enabled && (this.config.text || this.config.linkUrl));
    },
    cleanText() {
      return String(this.config.text || '').replace(/^[🔔📢\s]+/, '').trim();
    },
    fingerprint() {
      return `${this.cleanText}|${this.config.linkUrl || ''}`;
    }
  },
  watch: {
    fingerprint: 'syncDismissed'
  },
  mounted() {
    this.syncDismissed();
  },
  methods: {
    syncDismissed() {
      try {
        this.dismissed = localStorage.getItem(STORAGE_KEY) === this.fingerprint;
      } catch (e) {
        this.dismissed = false;
      }
    },
    dismiss() {
      this.dismissed = true;
      try {
        localStorage.setItem(STORAGE_KEY, this.fingerprint);
      } catch (e) {
        // 隐私模式 / 存储不可用时，仅本次会话关闭
      }
    }
  }
};
</script>

<style scoped>
.site-banner {
  position: relative;
  width: 100%;
  min-height: 42px;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 8px 52px 8px 16px;
  background-image: linear-gradient(
    95deg,
    #1e1b4b 0%,
    color-mix(in srgb, var(--accent-purple) 70%, #312e81) 52%,
    #1e3a8a 100%
  );
  color: #f8fafc;
  box-shadow: 0 2px 14px rgba(15, 23, 42, 0.24), inset 0 1px 0 rgba(255, 255, 255, 0.12);
  font-size: 13px;
  line-height: 1.5;
  z-index: 1001;
}

.site-banner-inner {
  display: flex;
  align-items: center;
  justify-content: center;
  flex-wrap: wrap;
  gap: 8px;
  text-align: center;
  max-width: 1200px;
}

.site-banner-icon {
  color: #fcd34d;
  font-size: 13px;
  flex-shrink: 0;
}

.site-banner-text {
  font-weight: 500;
  letter-spacing: 0.2px;
}

.site-banner-link {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 2px 12px;
  border-radius: 999px;
  background: rgba(255, 255, 255, 0.16);
  border: 1px solid rgba(255, 255, 255, 0.28);
  color: #fff;
  font-weight: 700;
  text-decoration: none;
  white-space: nowrap;
  transition: background-color 0.2s ease, transform 0.2s ease;
}
.site-banner-link:hover {
  background: rgba(255, 255, 255, 0.28);
  transform: translateY(-1px);
}
.site-banner-link i {
  font-size: 11px;
}

.site-banner-close {
  position: absolute;
  right: 14px;
  top: 50%;
  transform: translateY(-50%);
  width: 28px;
  height: 28px;
  border: none;
  border-radius: 8px;
  background: rgba(255, 255, 255, 0.1);
  color: rgba(255, 255, 255, 0.82);
  font-size: 14px;
  cursor: pointer;
  display: flex;
  align-items: center;
  justify-content: center;
  transition: background-color 0.2s ease, color 0.2s ease;
}
.site-banner-close:hover {
  background: rgba(255, 255, 255, 0.24);
  color: #fff;
}

@media (max-width: 768px) {
  .site-banner {
    padding: 5px 48px 5px 16px;
    font-size: 12px;
    min-height: 54px;
  }
  .site-banner-inner {
    flex-wrap: nowrap;
    gap: 10px;
    text-align: left;
  }
  .site-banner-text {
    word-break: keep-all;
    overflow-wrap: anywhere;
  }
  .site-banner-link {
    flex-shrink: 0;
    min-height: 44px;
    padding: 0;
    border: 0;
    background: none;
  }
  .site-banner-close {
    right: 2px;
    width: 44px;
    height: 44px;
    background: none;
  }
}

@media (max-width: 520px) {
  .site-banner-inner { width: 100%; justify-content: space-between; }
  .site-banner-icon, .site-banner-sep { display: none; }
  .site-banner-part { display: block; }
  .site-banner-part:first-child { font-weight: 700; }
}
@media (max-width: 360px) {
  .site-banner { padding-inline: 12px 44px; }
  .site-banner-inner { gap: 6px; }
  .site-banner-text { letter-spacing: normal; }
  .site-banner-link { text-decoration: underline; text-underline-offset: 3px; }
  .site-banner-link i { display: none; }
  .site-banner-close { right: 0; }
}
</style>
