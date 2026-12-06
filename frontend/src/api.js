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
    let body = null;
    try {
      body = await response.json();
      if (typeof body.detail === "string") detail = body.detail;
      else if (Array.isArray(body.detail)) detail = body.detail.map((item) => item.msg).join(", ");
      else if (body.detail?.message) detail = body.detail.message;
    } catch {
      // Keep the status text when the server did not return JSON.
    }
    const error = new Error(detail);
    error.status = response.status;
    error.detail = body?.detail;
    throw error;
  }
  if (response.status === 204) return null;
  return response.json();
}

export async function apiDownload(path) {
  const response = await fetch(`${API}${path}`);
  if (!response.ok) {
    let detail = `HTTP ${response.status}`;
    try {
      const body = await response.json();
      detail = body.detail?.message || body.detail || detail;
    } catch {
      // Keep the status text when the server did not return JSON.
    }
    const error = new Error(detail);
    error.status = response.status;
    throw error;
  }
  const disposition = response.headers.get("content-disposition") || "";
  const match = disposition.match(/filename="([^"]+)"/);
  return {
    blob: await response.blob(),
    filename: match ? match[1] : "shramik-saathi-pack.json",
  };
}

export const staffHeaders = (key, extra = {}) => ({
  "X-Staff-Key": key,
  ...extra,
});
