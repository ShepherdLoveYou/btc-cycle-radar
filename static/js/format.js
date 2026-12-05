/** 数值 / 日期格式化（精度规则见架构 §7.5）。 */

const LOCALES = { zh: 'zh-CN', en: 'en-US' };

function locale(lang) {
  return LOCALES[lang] || LOCALES.zh;
}

export function isMissing(value) {
  return value === null || value === undefined || Number.isNaN(Number(value));
}

export function formatNumber(value, meta = {}, lang = 'zh', naLabel = 'N/A') {
  if (isMissing(value)) return naLabel;
  const number = Number(value);
  const unit = meta.unit || 'ratio';
  const precision = Number.isInteger(meta.precision) ? meta.precision : 2;
  if (unit === 'usd') {
    const digits = number >= 1000 ? 0 : 2;
    return `$${new Intl.NumberFormat(locale(lang), {
      minimumFractionDigits: digits,
      maximumFractionDigits: digits,
    }).format(number)}`;
  }
  if (unit === 'percent') {
    return `${(number * 100).toFixed(0)}%`;
  }
  return new Intl.NumberFormat(locale(lang), {
    minimumFractionDigits: precision,
    maximumFractionDigits: precision,
  }).format(number);
}

export function formatPercentile(value, naLabel = 'N/A') {
  if (isMissing(value)) return naLabel;
  return `${Math.round(Number(value) * 100)}%`;
}

export function formatSigned(value, digits = 2, naLabel = 'N/A') {
  if (isMissing(value)) return naLabel;
  const number = Number(value);
  const text = number.toFixed(digits);
  return number > 0 ? `+${text}` : text;
}

export function formatVote(value, naLabel = 'N/A') {
  if (isMissing(value)) return naLabel;
  const number = Number(value);
  return number > 0 ? `+${number}` : String(number);
}

export function formatDate(value, naLabel = '—') {
  if (!value) return naLabel;
  return String(value).slice(0, 10);
}

export function formatDateTime(value, lang = 'zh', naLabel = '—') {
  if (!value) return naLabel;
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return String(value);
  return new Intl.DateTimeFormat(locale(lang), {
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    timeZone: 'UTC',
    hour12: false,
  }).format(date);
}

export function formatWindow(window, daysLabel, naLabel = '—') {
  if (!window || !window.start || !window.end) return naLabel;
  return `${window.start} → ${window.end} (${window.days} ${daysLabel})`;
}
