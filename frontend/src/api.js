// The access token lives in sessionStorage: it is gone when the tab closes and is never
// written to a cookie, so it is not sent to other sites.
const TOKEN_KEY = "fa_access_token";

export const getToken = () => sessionStorage.getItem(TOKEN_KEY);
export const setToken = (t) => sessionStorage.setItem(TOKEN_KEY, t);
export const clearToken = () => sessionStorage.removeItem(TOKEN_KEY);

// Errors carry the server's detail text (if any) and the HTTP status; the UI turns them
// into translated messages, so this module holds no user-facing text.
export class ApiError extends Error {
  constructor(status, detail) {
    super(detail || `HTTP ${status}`);
    this.status = status;
    this.detail = detail;
  }
}
export class UnauthorizedError extends ApiError {}

async function request(path, options = {}) {
  const res = await fetch(path, {
    ...options,
    headers: { ...(options.headers || {}), Authorization: `Bearer ${getToken() || ""}` },
    cache: "no-store",
  });
  const body = await res.json().catch(() => ({}));
  if (res.status === 401) {
    clearToken();
    throw new UnauthorizedError(res.status, body.detail);
  }
  if (!res.ok) throw new ApiError(res.status, body.detail);
  return body;
}

export const getCompanies = () => request("/api/companies");
export const getFinancials = (ticker) => request(`/api/financials/${encodeURIComponent(ticker)}`);
export const analyze = (question) =>
  request("/api/analyze", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ question }),
  });
