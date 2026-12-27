/**
 * v-reveal 滚动入场指令 + 数字滚动辅助
 *
 * 用法：<h2 v-reveal> … </h2> 或 <div v-reveal="120"> … </div>（数字为延迟 ms）
 * 元素进入视口时加 .is-revealed，由全局样式驱动 transform / opacity 过渡；
 * 只触发一次，避免反复抖动。SSR 安全，prefers-reduced-motion 下直接可见。
 */
let observer = null;

function getObserver() {
  if (typeof window === 'undefined' || !('IntersectionObserver' in window)) return null;
  if (!observer) {
    observer = new IntersectionObserver((entries) => {
      for (const entry of entries) {
        if (entry.isIntersecting) {
          entry.target.classList.add('is-revealed');
          if (observer) observer.unobserve(entry.target);
        }
      }
    }, { threshold: 0.08, rootMargin: '0px 0px -30px 0px' });
  }
  return observer;
}

export const revealDirective = {
  mounted(el, binding) {
    if (typeof window === 'undefined') return;
    const reduced = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    el.classList.add('reveal-item');
    if (reduced || !('IntersectionObserver' in window)) {
      el.classList.add('is-revealed');
      return;
    }
    const delay = Number(binding.value);
    if (Number.isFinite(delay) && delay > 0) {
      el.style.setProperty('--reveal-delay', `${delay}ms`);
    }
    // 首屏元素不依赖 IntersectionObserver 回调（某些浏览器/嵌入环境下可能延迟），
    // 直接在下一帧标记入场，保证首屏统计与视频卡始终可见并保留错峰动画。
    const rect = el.getBoundingClientRect();
    if (rect.top < window.innerHeight * 0.95) {
      requestAnimationFrame(() => el.classList.add('is-revealed'));
      return;
    }
    const ob = getObserver();
    if (ob) ob.observe(el);
    else el.classList.add('is-revealed');
  },
  unmounted(el) {
    if (observer) observer.unobserve(el);
  }
};

/**
 * v-magnetic 磁吸按钮指令：光标靠近时按钮轻微吸附，离开弹性回位。
 * 只在精确指针设备（has:hover）+ 非减少动效下启用；移动端零开销。
 */
export const magneticDirective = {
  mounted(el) {
    if (typeof window === 'undefined') return;
    const fine = window.matchMedia && window.matchMedia('(hover: hover) and (pointer: fine)').matches;
    const reduced = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    if (!fine || reduced) return;
    el.classList.add('magnetic-btn');
    const strength = 0.22;
    el.addEventListener('pointermove', (e) => {
      const r = el.getBoundingClientRect();
      const dx = (e.clientX - (r.left + r.width / 2)) * strength;
      const dy = (e.clientY - (r.top + r.height / 2)) * strength;
      el.style.transform = `translate3d(${dx.toFixed(1)}px, ${dy.toFixed(1)}px, 0)`;
    });
    el.addEventListener('pointerleave', () => {
      el.style.transform = '';
    });
  }
};

/**
 * 数字滚动：从 0（或当前值）动画到目标值，返回取消函数。
 * 目标非数字时直接写入文本，不做动画。
 */
export function animateNumber(el, target, duration = 1300, suffix = '') {
  if (!el) return () => {};
  if (target === null || target === undefined || target === '') {
    el.textContent = '—';
    return () => {};
  }
  const num = Number(target);
  if (!Number.isFinite(num)) {
    el.textContent = target == null ? '—' : String(target);
    return () => {};
  }
  const reduced = typeof window !== 'undefined' && window.matchMedia &&
    window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  if (reduced) {
    el.textContent = `${num}${suffix}`;
    return () => {};
  }
  const start = performance.now();
  let raf = 0;
  const step = (now) => {
    const p = Math.min(1, (now - start) / duration);
    const eased = 1 - Math.pow(1 - p, 3);
    el.textContent = `${Math.round(num * eased)}${suffix}`;
    if (p < 1) raf = requestAnimationFrame(step);
  };
  raf = requestAnimationFrame(step);
  return () => cancelAnimationFrame(raf);
}
