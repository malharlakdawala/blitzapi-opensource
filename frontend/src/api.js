const BASE = import.meta.env.VITE_API_BASE || "http://localhost:8000";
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
    body: body ? JSON.stringify(body) : undefined,
  });
  if (!res.ok) throw new Error(`${res.status}: ${(await res.text()).slice(0, 200)}`);
  return res.json();
}

export const api = {
  health: () => req("/health"),
  enums: () => req("/api/enums"),
  blocklists: () => req("/api/blocklists"),
  parse: (text) => req("/api/parse", "POST", { text }),
  count: (filters) => req("/api/count", "POST", filters),
  validateIndustries: (values) => req("/api/industries/validate", "POST", values),
  search: (filters, limit = 25) => req(`/api/search?limit=${limit}`, "POST", filters),
  startJob: (cfg) => req("/api/jobs", "POST", cfg),
  jobStatus: (id) => req(`/api/jobs/${id}`),
  cancelJob: (id) => req(`/api/jobs/${id}/cancel`, "POST"),
  listJobs: () => req("/api/jobs"),
  listPresets: () => req("/api/presets"),
  getPreset: (n) => req(`/api/presets/${encodeURIComponent(n)}`),
  savePreset: (n, filters) => req(`/api/presets/${encodeURIComponent(n)}`, "PUT", filters),
  deletePreset: (n) => req(`/api/presets/${encodeURIComponent(n)}`, "DELETE"),
  resolveDomains: (domains) => req("/api/domains/resolve", "POST", { domains }),
  clients: () => req("/api/clients"),
  createClient: (name) => req("/api/clients", "POST", { name }),
  getDnc: (c) => req(`/api/clients/${encodeURIComponent(c)}/dnc`),
  addDnc: (c, entries) => req(`/api/clients/${encodeURIComponent(c)}/dnc`, "POST", { entries }),
};

export const ENUMS = {
  job_levels: ["C-Team", "VP", "Director", "Manager", "Staff", "Other"],
  employee_ranges: ["1-10", "11-50", "51-200", "201-500", "501-1000", "1001-5000", "5001-10000", "10001+"],
  job_functions: [
    "Advertising & Marketing", "Finance & Accounting", "Sales & Business Development",
    "Information Technology", "Operations", "Human Resources", "Engineering", "Legal",
    "General Business & Management", "Customer/Client Service",
  ],
};
