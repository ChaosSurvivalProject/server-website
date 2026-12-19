/**
 * 节日主题全局状态（当前：圣诞节）。
 *
 * 数据源：GET /api/site-config 的 data.festival 分区（后台「网站配置-节日主题」可开关）。
 * 落点：
 * - festivalState 供 <ChristmasEffects />（飘雪画布 / 彩灯 / 祝福牌）响应式消费；
 * - <html data-festival="christmas"> 供 assets/styles/christmas.css 切换全站节日皮肤。
 *
 * 默认关闭：接口未返回 / 请求失败时保持日常样式（不开天窗、也不会闪出节日皮肤）。
 * 服务端预渲染阶段没有 window，applyFestivalConfig 只在浏览器端被调用。
 */
import { reactive } from "vue";

export const festivalState = reactive({
  /** 圣诞节主题总开关（含配色皮肤与特效） */
  christmasEnabled: false,
  /** 飘雪特效开关（仅总开关开启时有效） */
  christmasSnow: true,
  /** 悬浮祝福语（空串 = 不渲染祝福牌） */
  christmasGreeting: "",
});

function applyDomFlag(enabled) {
  if (typeof document === "undefined") return;
  const root = document.documentElement;
  if (enabled) root.setAttribute("data-festival", "christmas");
  else root.removeAttribute("data-festival");
}

/**
 * 应用站点配置里的 festival 分区。
 * 兼容字段缺失：缺 christmasSnow 视为开；祝福语为空则隐藏祝福牌（后台可留空关闭）。
 */
export function applyFestivalConfig(festival) {
  const enabled = !!(festival && festival.christmasEnabled === true);
  festivalState.christmasEnabled = enabled;
  festivalState.christmasSnow =
    enabled && (festival.christmasSnow === undefined ? true : festival.christmasSnow === true);
  const greeting =
    festival && typeof festival.christmasGreeting === "string"
      ? festival.christmasGreeting.trim()
      : "";
  festivalState.christmasGreeting = greeting;
  applyDomFlag(enabled);
}
