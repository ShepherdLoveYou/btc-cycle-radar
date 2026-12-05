/** fetch 封装 + 静态快照适配 + 统一错误 + toast。 */

export class ApiError extends Error {
  constructor(type, message, detail, status) {
    super(message || type || 'request failed');
    this.type = type || 'Error';
    this.detail = detail || null;
    this.status = status || 0;
  }
}

/** 静态快照由 export_static.py 注入；动态站点下恒为 false。 */
export const STATIC = Boolean(window.BTC_RADAR_STATIC);

const RANGES = new Set(['1y', '3y', 'all']);

/** 与后端 export_static.py::_safe_stem 保持一致的文件名规范化。 */
function fileStem(value) {
  let decoded = String(value || '');
  try {
    decoded = decodeURIComponent(decoded);
  } catch (error) {
    /* 非法转义序列：按原值处理 */
  }
  return decoded.replace(/[^A-Za-z0-9_-]/g, '_');
}

/**
 * API URL → 静态 JSON 相对路径的路由表。
 * 有序匹配 pathname；range 由 URLSearchParams 统一提取，避免重复规则。
 */
const STATIC_RULES = [
  [/^\/api\/v1\/i18n\/(zh|en)$/, (m) => `data/i18n_${m[1]}.json`],
  [/^\/api\/v1\/live-price$/, () => 'data/live-price.json'],
  [/^\/api\/v1\/overview\/chart$/, (_m, range) => `data/chart_${range}.json`],
  [/^\/api\/v1\/indicators$/, () => 'data/indicators.json'],
  [/^\/api\/v1\/indicators\/([^/]+)\/series$/, (m, range) => `data/indicator_${fileStem(m[1])}_series_${range}.json`],
  [/^\/api\/v1\/indicators\/([^/]+)$/, (m) => `data/indicator_${fileStem(m[1])}.json`],
  [/^\/api\/v1\/snapshot$/, () => 'data/snapshot.json'],
  [/^\/api\/v1\/stage$/, () => 'data/stage.json'],
  [/^\/api\/v1\/sources$/, () => 'data/sources.json'],
  [/^\/api\/v1\/config$/, () => 'data/config.json'],
];

/** 把 API URL 映射为静态文件路径；所有页面同在站点根，相对路径一致。 */
function staticPath(rawUrl) {
  const parsed = new URL(rawUrl, window.location.href);
  const range = parsed.searchParams.get('range') || 'all';
  if (!RANGES.has(range)) {
    throw new ApiError('StaticRouteNotFound', `unsupported static range: ${range}`, null, 404);
  }
  for (const [pattern, build] of STATIC_RULES) {
    const match = pattern.exec(parsed.pathname);
    if (match) return build(match, range);
  }
  throw new ApiError('StaticRouteNotFound', `no static snapshot for ${parsed.pathname}`, null, 404);
}

/** 详情页链接：动态站点用路由 URL，静态站点用预生成的 HTML 文件。 */
export function detailHref(indicatorId) {
  const id = String(indicatorId || '');
  return STATIC ? `indicator_${fileStem(id)}.html` : `/indicator/${encodeURIComponent(id)}`;
}

async function request(url, options = {}) {
  const response = await fetch(url, {
    headers: { Accept: 'application/json', ...(options.body ? { 'Content-Type': 'application/json' } : {}) },
    ...options,
  });
  let body = null;
  try {
    body = await response.json();
  } catch (error) {
    body = null;
  }
  if (!response.ok) {
    const error = body && body.error ? body.error : {};
    throw new ApiError(error.type, error.message, error.detail, response.status);
  }
  return body;
}

export function getJson(url) {
  return request(STATIC ? staticPath(url) : url, { method: 'GET' });
}

export function postJson(url, payload) {
  if (STATIC) {
    // 静态快照只读；返回 rejected promise 让调用方走统一的 catch 分支。
    return Promise.reject(
      new ApiError('StaticReadOnly', '静态快照为只读模式，无法提交配置变更。', null, 405),
    );
  }
  return request(url, { method: 'POST', body: payload ? JSON.stringify(payload) : undefined });
}

let toastTimer = null;

export function showToast(message, isError = false) {
  const node = document.getElementById('toast');
  if (!node) return;
  node.textContent = message;
  node.classList.toggle('toast--error', Boolean(isError));
  node.hidden = false;
  if (toastTimer) window.clearTimeout(toastTimer);
  toastTimer = window.setTimeout(() => {
    node.hidden = true;
  }, 4200);
}
