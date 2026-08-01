// Same-origin ("") is correct for the default single-container Docker deploy, where this bundle is
// served by the same FastAPI process it's calling. `vite dev` has no such origin to be relative to,
// so it defaults to the local backend port instead. A separately-hosted frontend (e.g. Cloudflare
// Pages/Workers) sets VITE_API_BASE explicitly at build time, which always wins.
const BASE = import.meta.env.VITE_API_BASE ?? (import.meta.env.DEV ? "http://localhost:8000" : "");
const KEY = import.meta.env.VITE_API_KEY || "";

async function req(path, method = "GET", body) {
  // Only send Content-Type when there's a body — a GET with Content-Type:application/json is a
  // "non-simple" request that forces a CORS preflight (OPTIONS) on every call.
  const headers = {};
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (KEY) headers["X-API-Key"] = KEY;
  const res = await fetch(`${BASE}${path}`, {
    method,
    headers,
    credentials: "include", // send/receive the session cookie even when BASE is cross-origin
    body: body ? JSON.stringify(body) : undefined,
  });
  if (!res.ok) throw new Error(`${res.status}: ${(await res.text()).slice(0, 200)}`);
  return res.json();
}

export const api = {
  health: () => req("/health"),
  enums: () => req("/api/enums"),
  parse: (text) => req("/api/parse", "POST", { text }),
  count: (filters) => req("/api/count", "POST", filters),
  validateIndustries: (values) => req("/api/industries/validate", "POST", values),
  search: (filters, limit = 25) => req(`/api/search?limit=${limit}`, "POST", filters),
  startJob: (cfg) => req("/api/jobs", "POST", cfg),
  jobStatus: (id) => req(`/api/jobs/${id}`),
  cancelJob: (id) => req(`/api/jobs/${id}/cancel`, "POST"),
  resumeJob: (id) => req(`/api/jobs/${id}/resume`, "POST"),
  listJobs: () => req("/api/jobs"),
  listPresets: () => req("/api/presets"),
  getPreset: (n) => req(`/api/presets/one?name=${encodeURIComponent(n)}`),
  savePreset: (n, filters) => req(`/api/presets?name=${encodeURIComponent(n)}`, "PUT", filters),
  deletePreset: (n) => req(`/api/presets?name=${encodeURIComponent(n)}`, "DELETE"),
  resolveDomains: (domains) => req("/api/domains/resolve", "POST", { domains }),
  // ---- suppression (global do-not-contact list — one shared list per deployment) ----
  getDnc: () => req("/api/suppression"),
  addDnc: (entries) => req("/api/suppression", "POST", { entries }),
  clearDnc: () => req("/api/suppression", "DELETE"),
  // ---- jobs: in-app leads table ----
  jobLeads: (id, offset = 0, limit = 100) => req(`/api/jobs/${id}/leads?offset=${offset}&limit=${limit}`),
  // ---- admin: runtime settings ----
  getSettings: () => req("/api/settings"),
  updateSettings: (values) => req("/api/settings", "POST", values),
  // ---- feature-parity additions ----
  account: () => req("/api/account"),
  searchCompanies: (filters, limit = 25) => req(`/api/search/companies?limit=${limit}`, "POST", filters),
  countCompanies: (filters) => req("/api/count/companies", "POST", filters),
  employeeFinder: (payload) => req("/api/search/employee-finder", "POST", payload),
  waterfall: (payload) => req("/api/search/waterfall-icp", "POST", payload),
  lookupKinds: () => req("/api/lookups"),
  lookup: (kind, params) => req(`/api/lookups/${kind}`, "POST", { params }),
  estimateTitleMatch: (filters) => req("/api/estimate/title-match", "POST", filters),
  estimateTenure: (filters, days = 365) => req(`/api/estimate/tenure?tenure_max_days=${days}`, "POST", filters),
  // ---- auth ----
  bootstrapNeeded: () => req("/api/auth/bootstrap-needed"),
  bootstrap: (username, password) => req("/api/auth/bootstrap", "POST", { username, password }),
  login: (username, password) => req("/api/auth/login", "POST", { username, password }),
  logout: () => req("/api/auth/logout", "POST"),
  me: () => req("/api/auth/me"),
  // ---- admin: user management ----
  listUsers: () => req("/api/users"),
  createUser: (username, password, role = "member") => req("/api/users", "POST", { username, password, role }),
  deactivateUser: (id) => req(`/api/users/${id}/deactivate`, "POST"),
  activateUser: (id) => req(`/api/users/${id}/activate`, "POST"),
  resetUserPassword: (id, password) => req(`/api/users/${id}/reset-password`, "POST", { password }),
  setUserRole: (id, role) => req(`/api/users/${id}/role`, "POST", { role }),
};

// Trigger a browser download from a blob. The anchor MUST be in the DOM before .click() (Firefox +
// some Chrome cases silently ignore a detached anchor), and the object URL must NOT be revoked until
// after the download has actually started — revoking immediately cancels it.
function saveBlob(blob, filename) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url; a.download = filename; a.rel = "noopener"; a.style.display = "none";
  document.body.appendChild(a);
  a.click();
  setTimeout(() => { a.remove(); URL.revokeObjectURL(url); }, 1500);
}

// Blob download (CSV/XLSX) — req() only does JSON, so exports need their own fetch.
export async function download(path, { body, filename = "export" } = {}) {
  const headers = { "Content-Type": "application/json" };
  if (KEY) headers["X-API-Key"] = KEY;
  const res = await fetch(`${BASE}${path}`, { method: "POST", headers, credentials: "include", body: JSON.stringify(body || {}) });
  if (!res.ok) throw new Error(`${res.status}: ${(await res.text()).slice(0, 200)}`);
  saveBlob(await res.blob(), filename);
}

// GET blob download (per-run workbook) — a plain <a href> can't send the X-API-Key header, so fetch it.
export async function downloadGet(path, filename = "download") {
  const headers = {};
  if (KEY) headers["X-API-Key"] = KEY;
  const res = await fetch(`${BASE}${path}`, { headers, credentials: "include" });
  if (!res.ok) throw new Error(`${res.status}: ${(await res.text()).slice(0, 200)}`);
  saveBlob(await res.blob(), filename);
}

export const ENUMS = {
  job_levels: ["C-Team", "VP", "Director", "Manager", "Staff", "Other"],
  employee_ranges: ["1-10", "11-50", "51-200", "201-500", "501-1000", "1001-5000", "5001-10000", "10001+"],
  job_functions: [
    "Advertising & Marketing", "Finance & Accounting", "Sales & Business Development",
    "Information Technology", "Operations", "Human Resources", "Engineering", "Legal",
    "General Business & Management", "Customer/Client Service",
  ],
};
