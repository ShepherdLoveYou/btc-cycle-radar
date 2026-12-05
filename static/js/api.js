/** fetch 封装 + 统一错误 + toast。 */

export class ApiError extends Error {
  constructor(type, message, detail, status) {
    super(message || type || 'request failed');
    this.type = type || 'Error';
    this.detail = detail || null;
    this.status = status || 0;
  }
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
  return request(url, { method: 'GET' });
}

export function postJson(url, payload) {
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
