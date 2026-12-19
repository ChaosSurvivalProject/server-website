/**
 * 待支付订单倒计时工具（前端纯展示，权威仍是后端超时关闭）。
 *
 * 后端下发的 expiresAt 带 +08:00 绝对时区，浏览器按绝对时间计算，不受本机
 * 时区设置影响；倒计时归零只提示用户「已超时」，实际关闭由后端条件 UPDATE
 * 保证（列表/详情/重付接口查询时懒关闭 + 启动兜底 + cron）。
 */

/** 距到期剩余毫秒数（过期为 0） */
export function remainingMs(expiresAt, now = Date.now()) {
  if (!expiresAt) return 0
  const target = new Date(expiresAt).getTime()
  if (Number.isNaN(target)) return 0
  return Math.max(0, target - now)
}

/** 是否已到期（无 expiresAt 视为不适用，返回 false） */
export function isCountdownExpired(expiresAt, now = Date.now()) {
  return !!expiresAt && remainingMs(expiresAt, now) === 0
}

/** 格式化为 HH:MM:SS（不足 1 小时显示 MM:SS） */
export function formatCountdown(expiresAt, now = Date.now()) {
  const total = Math.floor(remainingMs(expiresAt, now) / 1000)
  const h = Math.floor(total / 3600)
  const m = Math.floor((total % 3600) / 60)
  const s = total % 60
  const pad = (n) => String(n).padStart(2, '0')
  return h > 0 ? `${pad(h)}:${pad(m)}:${pad(s)}` : `${pad(m)}:${pad(s)}`
}
