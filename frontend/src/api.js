// Same-origin /api works for FastAPI and the Vite dev proxy. Split deployments
// (Vercel frontend + Render backend) set VITE_API_BASE to the backend URL.
const API = (import.meta.env.VITE_API_BASE || "/api").replace(/\/$/, "");

export async function api(path, options = {}) {
  const opts = { ...options };
  const headers = { ...(opts.headers || {}) };
  if (opts.body && !(opts.body instanceof FormData)) {
    headers["Content-Type"] = "application/json";
    opts.body = JSON.stringify(opts.body);
  }
  opts.headers = headers;

  const response = await fetch(`${API}${path}`, opts);
  if (!response.ok) {
    let detail = `HTTP ${response.status}`;
    try {
      const body = await response.json();
      if (typeof body.detail === "string") detail = body.detail;
      else if (Array.isArray(body.detail)) detail = body.detail.map((item) => item.msg).join(", ");
    } catch {
      // Keep the status text when the server did not return JSON.
    }
    const error = new Error(detail);
    error.status = response.status;
    throw error;
  }
  if (response.status === 204) return null;
  return response.json();
}

export const staffHeaders = (key, extra = {}) => ({
  "X-Staff-Key": key,
  ...extra,
});
