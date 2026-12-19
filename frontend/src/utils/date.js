/**
 * 将 ISO 时间字符串中的 "T" 分隔符替换为空格，用于公告等页面展示。
 * 例：'2026-09-06T11:47:00' -> '2026-09-06 11:47:00'
 */
export function formatDateTime(timeStr) {
    if (!timeStr) return "";
    // 兼容带时区的 ISO（如商城订单 expiresAt '2026-12-19T19:19:24+08:00'）：
    // 去掉 T 与时区后缀，避免在「xxx 前」这类文案里冒出裸 +08:00 干扰阅读。
    return String(timeStr)
        .replace("T", " ")
        .replace(/(Z|[+-]\d{2}:?\d{2})$/, "")
        .trim();
}

export function formatHour(timeStr) {
    // 将时间字符串格式化为小时显示
    if (!timeStr) return '00:00';
    // 假设时间格式为 'YYYY-MM-DD HH:MM:SS'
    const parts = timeStr.split(' ');
    if (parts.length > 1) {
        const timePart = parts[1];
        // 只返回小时部分
        return timePart.split(':').slice(0, 2).join(':');
    }
    return '00:00';
}