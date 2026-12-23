export const USE_MOCK = false;
let csrf;
export class ApiError extends Error { constructor(m, status) { super(m); this.status = status; } }

export async function api(method, path, body) {
  const headers = {}, opt = { method, headers, credentials: 'same-origin' };
  if (method !== 'GET') {
    csrf ??= (await api('GET', 'csrf')).csrf_token;
    headers['X-CSRF-Token'] = csrf;
  }
  if (body instanceof FormData) opt.body = body;
  else if (body) { headers['Content-Type'] = 'application/json'; opt.body = JSON.stringify(body); }
  const r = await fetch('api/' + path, opt);
  if (!r.ok) {
    if (r.status === 403 || r.status === 401) csrf = undefined;
    throw new ApiError((await r.json().catch(() => ({}))).error || 'Request failed', r.status);
  }
  if (/auth\/(login|logout|mfa\/verify)/.test(path)) csrf = undefined;
  const isFile = /download$|^backup$/.test(path);
  return isFile ? { blob: await r.blob(), name: r.headers.get('Content-Disposition')?.match(/filename="?([^";]+)/)?.[1] } : r.json();
}
