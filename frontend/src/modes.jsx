import React, { useEffect, useRef, useState } from "react";
import { api, download } from "./api.js";
import { toast, cleanErr } from "./toast.jsx";
import MultiSelect from "./MultiSelect.jsx";
import Sec from "./Sec.jsx";

const splitList = (s) => (s || "").split(/[\n\r,;\t]+/).map((x) => x.trim()).filter(Boolean);
const toggle = (arr, v) => (arr.includes(v) ? arr.filter((x) => x !== v) : [...arr, v]);

// small loading/error wrapper
function useRun() {
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const run = async (fn) => {
    setErr(""); setBusy(true);
    try { return await fn(); } catch (e) { const m = cleanErr(e); setErr(m); toast(m, "error"); }
    finally { setBusy(false); }
  };
  return { busy, err, setErr, run };
}

function Chips({ options, sel, onT }) {
  return (
    <div className="chips">
      {(options || []).map((o) => (
        <button key={o} className={sel.includes(o) ? "chip on" : "chip"} onClick={() => onT(o)}>{o}</button>
      ))}
    </div>
  );
}

// generic results table with a right-aligned toolbar
function ResultsTable({ title, subtitle, columns, rows, toolbar, busy, empty, hideCount }) {
  return (
    <div className="card">
      <div className="toolbar" style={{ marginBottom: subtitle ? 4 : 12 }}>
        <div className="toolbar-title">{title} {!hideCount && rows.length > 0 && <span className="hint">{rows.length} shown</span>}</div>
        <div className="toolbar-right">{toolbar}</div>
      </div>
      {subtitle && <div className="hint" style={{ marginBottom: 12 }}>{subtitle}</div>}
      {busy && rows.length === 0 && <div className="skeleton-rows"><span /><span /><span /></div>}
      {!busy && rows.length === 0 && <div className="muted">{empty || "No results yet — run a search."}</div>}
      {rows.length > 0 && (
        <div style={{ overflowX: "auto" }}>
          <table>
            <thead><tr>{columns.map((c) => <th key={c.key}>{c.label}</th>)}</tr></thead>
            <tbody>
              {rows.map((r, i) => (
                <tr key={i}>
                  {columns.map((c) => (
                    <td key={c.key}>
                      {c.render ? c.render(r)
                        : c.pill && r[c.key] ? <span className={`pill ${c.pillClass ? c.pillClass(r[c.key]) : "passed"}`}>{r[c.key]}</span>
                        : c.link && r[c.key] ? <a href={r[c.key]} target="_blank" rel="noreferrer">open ↗</a>
                        : (r[c.key] ?? "")}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

const ExportBtns = ({ rows, cols, tab }) => rows.length > 0 && (
  <>
    <button className="ghost sm" onClick={() => download("/api/export/csv", { body: { rows, columns: cols, tab }, filename: tab + ".csv" }).then(() => toast(`Exported ${rows.length} rows to CSV`, "success")).catch((e) => toast(String(e.message || e), "error"))}>⬇ CSV</button>
    <button className="ghost sm" onClick={() => download("/api/export/xlsx", { body: { rows, columns: cols, tab }, filename: tab + ".xlsx" }).then(() => toast(`Exported ${rows.length} rows to XLSX`, "success")).catch((e) => toast(String(e.message || e), "error"))}>⬇ XLSX</button>
  </>
);

// CRM-ready export presets (Phase 6) — remaps the same rows to Instantly/Smartlead/HubSpot/Salesforce's
// expected import columns via `?profile=` on the existing export endpoints.
export const EXPORT_PROFILES = [
  { value: "instantly", label: "Instantly" },
  { value: "smartlead", label: "Smartlead" },
  { value: "hubspot", label: "HubSpot" },
  { value: "salesforce", label: "Salesforce" },
];

export const ExportProfileMenu = ({ rows, cols, tab }) => rows.length > 0 && (
  <select className="ghost sm" defaultValue="" onChange={(e) => {
    const profile = e.target.value;
    e.target.value = "";
    if (!profile) return;
    download(`/api/export/csv?profile=${profile}`, { body: { rows, columns: cols, tab }, filename: `${tab}-${profile}.csv` })
      .then(() => toast(`Exported ${rows.length} rows for ${profile}`, "success"))
      .catch((err) => toast(String(err.message || err), "error"));
  }}>
    <option value="">Export for…</option>
    {EXPORT_PROFILES.map((p) => <option key={p.value} value={p.value}>{p.label}</option>)}
  </select>
);

// Shared per-row enrichment (People preview / Staff / Waterfall). Each call spends a Blitz credit;
// only rows missing that field are touched. Mutates a copy and calls setRows progressively.
async function enrichPersonRows(rows, setRows, kind) {
  const next = [...rows]; let done = 0;
  for (const r of next) {
    if (!r.linkedin_url) continue;
    if (kind === "email" && r.email) continue;
    if (kind === "phone" && r.phone) continue;
    try {
      const { result: d = {} } = await api.lookup(kind, { person_linkedin_url: r.linkedin_url });
      if (kind === "email") { if (d.found && d.email) { r.email = d.email; r.email_status = "verified"; } else r.email_status = "not_found"; }
      else { if (d.found && d.phone) { r.phone = d.phone; r.phone_status = "found"; } else r.phone_status = "not_found"; }
      done++; setRows([...next]);
    } catch { /* skip one row */ }
  }
  toast(`Enriched ${done} ${kind}${done === 1 ? "" : "s"}`, "success");
  return done;
}
async function enrichCompanyForRows(rows, setRows) {
  const next = [...rows];
  const urls = [...new Set(next.filter((r) => r.company_linkedin_url && !r.industry).map((r) => r.company_linkedin_url))];
  let done = 0;
  for (const url of urls) {
    try {
      const { result: c = {} } = await api.lookup("company", { company_linkedin_url: url });
      const industry = c.industry || (c.industries && c.industries[0]) || "";
      const size = c.employee_count ?? c.company_size ?? c.size ?? c.employees ?? "";
      next.forEach((r) => { if (r.company_linkedin_url === url) { r.industry = industry; r.company_size = size; } });
      done++; setRows([...next]);
    } catch { /* skip */ }
  }
  toast(`Company info added for ${done}/${urls.length}`, "success");
  return done;
}

// ---------------------------------------------------------------- People live preview
// "Search people" quick view: preview matches, enrich per-row (email/phone/company),
// export CSV/XLSX. Additive — the bulk pull-to-Sheets flow in App.jsx is untouched.
const PREVIEW_COLS = [
  { key: "full_name", label: "Name", render: (r) => (
    <span className="namecell" title={r.headline || ""}>
      {r.profile_picture_url
        ? <img className="avatar" src={r.profile_picture_url} loading="lazy" alt="" onError={(e) => { e.target.style.visibility = "hidden"; }} />
        : <span className="avatar avatar-blank" />}
      <b>{r.full_name}</b>
    </span>
  ) },
  { key: "title", label: "Title" },
  { key: "time_in_role", label: "Tenure", render: (r) => (
    r.time_in_role
      ? <span>{r.time_in_role}{r.tenure_status === "unknown" ? <span className="pill miss"> no start date</span> : ""}</span>
      : <span className="muted">—</span>
  ) },
  { key: "company", label: "Company" },
  { key: "email", label: "Email" },
  { key: "phone", label: "Phone" },
  { key: "location", label: "Location" },
  { key: "icp_status", label: "ICP", pill: true, pillClass: (v) => v },
  { key: "linkedin_url", label: "LinkedIn", link: true },
];
const PREVIEW_EXPORT_COLS = [
  "first_name", "last_name", "full_name", "title", "company", "company_domain", "industry",
  "company_size", "email", "email_status", "phone", "phone_status", "city", "country",
  "linkedin_url", "company_linkedin_url", "headline", "icp_status",
];

export const PeoplePreview = React.forwardRef(function PeoplePreview({ buildFilters }, ref) {
  const { busy, err, run } = useRun();
  const [rows, setRows] = useState([]);
  const [limit, setLimit] = useState(25);
  const [note, setNote] = useState("");
  const [total, setTotal] = useState(0);
  const [blocked, setBlocked] = useState(0);
  // Build the "N leads loaded of M matching · X with email" header from the current rows.
  const mkNote = (rws) => {
    const withEmail = rws.filter((l) => l.email).length;
    return `${rws.length.toLocaleString()} leads loaded${total ? ` of ${total.toLocaleString()} matching` : ""}${withEmail ? ` · ${withEmail} with email` : ""}${blocked ? ` · ${blocked} blocked (DNC)` : ""}`;
  };

  const norm = (leads) => (leads || []).map((l) => ({
    ...l,
    location: [l.city, l.country].filter(Boolean).join(", "),
    email: l.email || "", phone: l.phone || "", industry: l.industry || "",
  }));

  const doSearch = (lim) => run(async () => {
    const res = await api.search(buildFilters(), lim);
    let leads = norm(res.leads);
    let blk = 0;
    try {                      // apply the shared suppression list's domains to the preview too
      const d = await api.getDnc();
      const dom = new Set((d.domains || []).map((x) => String(x).toLowerCase()));
      const before = leads.length;
      leads = leads.filter((l) => !dom.has(String(l.company_domain || "").toLowerCase()));
      blk = before - leads.length;
    } catch { /* suppression fetch failed — show all rather than hide */ }
    const tot = res.total_results || 0;
    setRows(leads); setTotal(tot); setBlocked(blk);
    const withEmail = leads.filter((l) => l.email).length;
    setNote(`${leads.length.toLocaleString()} leads loaded${tot ? ` of ${tot.toLocaleString()} matching` : ""}${withEmail ? ` · ${withEmail} with email` : ""}${blk ? ` · ${blk} blocked (DNC)` : ""}`);
  });

  // Triggered by the top-toolbar "Preview matches" button so both action buttons stay pinned up there.
  React.useImperativeHandle(ref, () => ({ preview: () => { setLimit(25); doSearch(25); } }));

  // Per-row enrich, only rows missing that field (each call spends a Blitz credit).
  const enrich = (kind) => run(async () => {
    const next = [...rows]; let done = 0, found = 0;
    for (const r of next) {
      if (!r.linkedin_url) continue;
      if (kind === "email" && r.email) continue;
      if (kind === "phone" && r.phone) continue;
      try {
        const { result: d = {} } = await api.lookup(kind, { person_linkedin_url: r.linkedin_url });
        if (kind === "email") { if (d.found && d.email) { r.email = d.email; r.email_status = "verified"; found++; } else r.email_status = "not_found"; }
        else { if (d.found && d.phone) { r.phone = d.phone; r.phone_status = "found"; found++; } else r.phone_status = "not_found"; }
        done++; setRows([...next]);
      } catch { /* skip this row, keep going */ }
    }
    setNote(mkNote(next));   // refresh "· N with email" in the header
    toast(`Enriched ${found} ${kind}${found === 1 ? "" : "s"} (checked ${done})`, found ? "success" : "info");
  });

  const enrichCompany = () => run(async () => {
    const next = [...rows];
    const urls = [...new Set(next.filter((r) => r.company_linkedin_url && !r.industry).map((r) => r.company_linkedin_url))];
    let done = 0;
    for (const url of urls) {
      try {
        const { result: c = {} } = await api.lookup("company", { company_linkedin_url: url });
        const industry = c.industry || (c.industries && c.industries[0]) || "";
        const size = c.employee_count ?? c.company_size ?? c.size ?? c.employees ?? "";
        next.forEach((r) => { if (r.company_linkedin_url === url) { r.industry = industry; r.company_size = size; } });
        done++; setRows([...next]);
      } catch { /* skip */ }
    }
    toast(`Company info added for ${done}/${urls.length} compan${urls.length === 1 ? "y" : "ies"}`, done ? "success" : "info");
  });

  const toolbar = (
    <>
      <button className="ghost sm" disabled={busy || !rows.length} onClick={() => enrich("email")}>✉ Enrich emails</button>
      <button className="ghost sm" disabled={busy || !rows.length} onClick={() => enrich("phone")}>📞 Enrich phones</button>
      <button className="ghost sm" disabled={busy || !rows.length} onClick={enrichCompany}>🏢 Enrich company</button>
      {rows.length >= limit && <button className="ghost sm" disabled={busy} onClick={() => { const l = limit + 25; setLimit(l); doSearch(l); }}>Load more</button>}
      <ExportBtns rows={rows} cols={PREVIEW_EXPORT_COLS} tab="people-preview" />
      <ExportProfileMenu rows={rows} cols={PREVIEW_EXPORT_COLS} tab="people-preview" />
    </>
  );

  return (
    <div className="preview-wrap">
      {err && <div className="err">{err}</div>}
      {(rows.length > 0 || busy) && (
        <ResultsTable title={note || "Preview — live sample"} hideCount subtitle="A quick sample to sanity-check your filters. Nothing is saved yet — click 🚀 Run pull to collect, verify emails & export the whole audience."
          columns={PREVIEW_COLS} rows={rows} toolbar={toolbar} busy={busy}
          empty="No matches — adjust filters and preview again." />
      )}
    </div>
  );
});

// Blitz returns remaining_credits as a number OR the string "unlimited" — never Number() it blindly.
function fmtCredits(c) {
  if (c == null) return null;
  if (c === "unlimited" || c === "∞" || c === Infinity) return "∞";
  const n = Number(c);
  return Number.isFinite(n) ? n.toLocaleString() : String(c);
}

export function CreditsBadge() {
  const [a, setA] = useState(null);
  useEffect(() => {
    let alive = true;
    const load = () => api.account().then((r) => alive && setA(r)).catch(() => alive && setA({ api_key_ok: false }));
    load();
    const t = setInterval(load, 60000); // keep the balance fresh after credit-spending actions
    return () => { alive = false; clearInterval(t); };
  }, []);
  if (!a) return null;
  const ok = a.api_key_ok;
  const credits = ok ? fmtCredits(a.credits) : null;
  return (
    <span className={`credits ${ok ? "ok" : "bad"}`}
      title={ok ? `Blitz API connected${a.max_rps ? ` · ${a.max_rps} req/s` : ""}` : "Blitz API key invalid or missing"}>
      <span className="credits-dot" />
      <span className="credits-plan">{a.plan || "Blitz"}</span>
      <span className="credits-val">{ok ? (credits != null ? `${credits} credits` : "connected") : "disconnected"}</span>
    </span>
  );
}

// ---------------------------------------------------------------- Companies
export function CompaniesTab({ enums, countryOpts, onSendToWaterfall }) {
  const { busy, err, run } = useRun();
  const EMPTY_CO = { industries: [], industries_exclude: [], employee_ranges: [], emp_min: "", emp_max: "",
    keywords: [], keywords_exclude: [], names: [], names_exclude: [], company_types: [], founded_min: "", founded_max: "",
    hq_countries: [], hq_states: [], hq_cities: [], hq_sales_regions: [], hq_continents: [], min_followers: "",
    revenue_min: "", revenue_max: "", traffic_min: "", traffic_max: "", adspend_min: "", adspend_max: "",
    naics: [], naics_exclude: [], sic: [], sic_exclude: [],
    funding_types: [], funding_types_exclude: [], funding_min: "", funding_max: "", funding_year_min: "", funding_year_max: "",
    lead_investors: [], lead_investors_exclude: [] };
  const [f, setF] = useState(EMPTY_CO);
  const set = (k, v) => setF((s) => ({ ...s, [k]: v }));
  const [rows, setRows] = useState([]);
  const [tam, setTam] = useState(null);
  const [limit, setLimit] = useState(50);
  const nn = (x) => (x ? +x : null);
  const filters = () => ({
    person: {},
    company: {
      industries: f.industries, industries_exclude: f.industries_exclude,
      employee_ranges: f.employee_ranges,
      employee_count: { min: nn(f.emp_min), max: nn(f.emp_max) },
      founded_year: { min: nn(f.founded_min), max: nn(f.founded_max) },
      keywords: f.keywords, keywords_exclude: f.keywords_exclude,
      names: f.names, names_exclude: f.names_exclude, types: f.company_types,
      hq_countries: f.hq_countries, hq_states: f.hq_states, hq_cities: f.hq_cities,
      hq_sales_regions: f.hq_sales_regions, hq_continents: f.hq_continents,
      min_followers: nn(f.min_followers),
      revenue: { min: nn(f.revenue_min), max: nn(f.revenue_max) },
      web_traffic: { min: nn(f.traffic_min), max: nn(f.traffic_max) },
      ad_spend: { min: nn(f.adspend_min), max: nn(f.adspend_max) },
      naics_codes: f.naics, naics_exclude: f.naics_exclude,
      sic_codes: f.sic, sic_exclude: f.sic_exclude,
      funding_types: f.funding_types, funding_types_exclude: f.funding_types_exclude,
      total_funding: { min: nn(f.funding_min), max: nn(f.funding_max) },
      last_funding_year: { min: nn(f.funding_year_min), max: nn(f.funding_year_max) },
      lead_investors: f.lead_investors, lead_investors_exclude: f.lead_investors_exclude,
    },
  });
  const doSearch = (lim) => run(async () => {
    const r = await api.searchCompanies(filters(), lim);
    // Show the size BRACKET (what the filter matches) + the actual LinkedIn headcount, so a "51-200"
    // filter result showing 741 on LI isn't mistaken for the filter being ignored.
    setRows((r.companies || []).map((c) => ({
      ...c,
      size_label: c.size ? `${c.size}${c.employees ? ` · ${Number(c.employees).toLocaleString()} on LI` : ""}` : (c.employees ? `${Number(c.employees).toLocaleString()} on LI` : "—"),
    })));
  });
  const cols = [
    { key: "name", label: "Company" }, { key: "industry", label: "Industry" },
    { key: "size_label", label: "Company size" }, { key: "hq_country", label: "HQ" },
    { key: "website", label: "Website" }, { key: "linkedin_url", label: "LinkedIn", link: true },
  ];
  return (
    <div className="mode">
      <aside className="filters">
        <div className="grouphdr grouphdr-row">Company filters
          <button type="button" className="clear-link" onClick={() => { setF(EMPTY_CO); setTam(null); setRows([]); }}>Clear all</button>
        </div>
        <Sec title="🏭 Industry &amp; keywords" open={true}>
          <label>Industries (include)</label>
          <MultiSelect strict options={enums?.industries || []} value={f.industries} onChange={(v) => set("industries", v)} placeholder="Search / paste industries…" />
          <label>Industries (exclude)</label>
          <MultiSelect strict options={enums?.industries || []} value={f.industries_exclude} onChange={(v) => set("industries_exclude", v)} placeholder="Exclude…" />
          <label>Keywords (include)</label>
          <MultiSelect options={[]} value={f.keywords} onChange={(v) => set("keywords", v)} placeholder="fintech, payments…" />
          <label>Keywords (exclude)</label>
          <MultiSelect options={[]} value={f.keywords_exclude} onChange={(v) => set("keywords_exclude", v)} placeholder="exclude…" />
        </Sec>
        <Sec title="🏢 Size, type &amp; founded">
          <label>LinkedIn size bracket <span className="hint">matches Blitz Prospector</span></label>
          <Chips options={enums?.employee_ranges} sel={f.employee_ranges} onT={(o) => set("employee_ranges", toggle(f.employee_ranges, o))} />
          <label>Exact headcount <span className="hint">stricter — actual employee count</span></label>
          <div className="row">
            <input type="number" className="num" placeholder="min e.g. 10" value={f.emp_min} onChange={(e) => set("emp_min", e.target.value)} />
            <input type="number" className="num" placeholder="max e.g. 200" value={f.emp_max} onChange={(e) => set("emp_max", e.target.value)} />
          </div>
          {f.employee_ranges.length > 0 && (f.emp_min || f.emp_max) && (
            <div className="warn">⚠ Using both narrows to these brackets <b>and</b> headcount {f.emp_min || "?"}–{f.emp_max || "?"} — fewer than either alone.</div>
          )}
          <label>Company type</label>
          <Chips options={enums?.company_types} sel={f.company_types} onT={(o) => set("company_types", toggle(f.company_types, o))} />
          <label>Founded year</label>
          <div className="row">
            <input type="number" className="num" placeholder="from e.g. 2010" value={f.founded_min} onChange={(e) => set("founded_min", e.target.value)} />
            <input type="number" className="num" placeholder="to e.g. 2024" value={f.founded_max} onChange={(e) => set("founded_max", e.target.value)} />
          </div>
        </Sec>
        <Sec title="🏷 Company name" open={true}>
          <label>Company name (include)</label>
          <MultiSelect options={[]} value={f.names} onChange={(v) => set("names", v)} placeholder="Acme…" />
          <label>Company name (exclude)</label>
          <MultiSelect options={[]} value={f.names_exclude} onChange={(v) => set("names_exclude", v)} placeholder="exclude…" />
        </Sec>
        <Sec title="🏙 HQ location">
          <label>HQ countries</label>
          <MultiSelect strict options={countryOpts} value={f.hq_countries} onChange={(v) => set("hq_countries", v)} placeholder="HQ country…" />
          <label>HQ states / provinces</label>
          <MultiSelect options={[]} value={f.hq_states} onChange={(v) => set("hq_states", v)} placeholder="California, Ontario…" />
          <label>HQ cities</label>
          <MultiSelect options={[]} value={f.hq_cities} onChange={(v) => set("hq_cities", v)} placeholder="Amsterdam…" />
          <label>HQ sales regions</label>
          <Chips options={enums?.sales_regions} sel={f.hq_sales_regions} onT={(o) => set("hq_sales_regions", toggle(f.hq_sales_regions, o))} />
          <label>Continents</label>
          <Chips options={enums?.continents} sel={f.hq_continents} onT={(o) => set("hq_continents", toggle(f.hq_continents, o))} />
        </Sec>
        <Sec title="📶 Reach">
          <label>Min LinkedIn followers</label>
          <input type="number" className="num" placeholder="e.g. 1000" value={f.min_followers} onChange={(e) => set("min_followers", e.target.value)} />
        </Sec>
        <Sec title="💰 Revenue, funding &amp; spend">
          <label>Annual revenue ($) <span className="hint">min / max</span></label>
          <div className="row"><input type="number" className="num" placeholder="min" value={f.revenue_min} onChange={(e) => set("revenue_min", e.target.value)} /><input type="number" className="num" placeholder="max" value={f.revenue_max} onChange={(e) => set("revenue_max", e.target.value)} /></div>
          <label>Total funding raised ($)</label>
          <div className="row"><input type="number" className="num" placeholder="min" value={f.funding_min} onChange={(e) => set("funding_min", e.target.value)} /><input type="number" className="num" placeholder="max" value={f.funding_max} onChange={(e) => set("funding_max", e.target.value)} /></div>
          <label>Funding stage <span className="hint">last round type</span></label>
          <MultiSelect strict options={enums?.funding_types || []} value={f.funding_types} onChange={(v) => set("funding_types", v)} placeholder="Seed, Series A…" />
          <label>Funding stage — exclude</label>
          <MultiSelect strict options={enums?.funding_types || []} value={f.funding_types_exclude} onChange={(v) => set("funding_types_exclude", v)} placeholder="…" />
          <label>Last funding year</label>
          <div className="row"><input type="number" className="num" placeholder="from" value={f.funding_year_min} onChange={(e) => set("funding_year_min", e.target.value)} /><input type="number" className="num" placeholder="to" value={f.funding_year_max} onChange={(e) => set("funding_year_max", e.target.value)} /></div>
          <label>Lead investors — include</label>
          <MultiSelect options={[]} value={f.lead_investors} onChange={(v) => set("lead_investors", v)} placeholder="Sequoia, a16z…" />
          <label>Lead investors — exclude</label>
          <MultiSelect options={[]} value={f.lead_investors_exclude} onChange={(v) => set("lead_investors_exclude", v)} placeholder="…" />
          <label>Estimated ad spend ($/mo)</label>
          <div className="row"><input type="number" className="num" placeholder="min" value={f.adspend_min} onChange={(e) => set("adspend_min", e.target.value)} /><input type="number" className="num" placeholder="max" value={f.adspend_max} onChange={(e) => set("adspend_max", e.target.value)} /></div>
        </Sec>
        <Sec title="📈 Traffic &amp; industry codes">
          <label>Estimated web traffic (visits/mo) <span className="hint">min / max</span></label>
          <div className="row"><input type="number" className="num" placeholder="min e.g. 50000" value={f.traffic_min} onChange={(e) => set("traffic_min", e.target.value)} /><input type="number" className="num" placeholder="max" value={f.traffic_max} onChange={(e) => set("traffic_max", e.target.value)} /></div>
          <label>NAICS codes — include <span className="hint">e.g. 541511</span></label>
          <MultiSelect options={[]} value={f.naics} onChange={(v) => set("naics", v)} placeholder="541511, 511210…" />
          <label>NAICS codes — exclude</label>
          <MultiSelect options={[]} value={f.naics_exclude} onChange={(v) => set("naics_exclude", v)} placeholder="…" />
          <label>SIC codes — include <span className="hint">e.g. 7372</span></label>
          <MultiSelect options={[]} value={f.sic} onChange={(v) => set("sic", v)} placeholder="7372, 7389…" />
          <label>SIC codes — exclude</label>
          <MultiSelect options={[]} value={f.sic_exclude} onChange={(v) => set("sic_exclude", v)} placeholder="…" />
        </Sec>
      </aside>
      <main>
        <div className="pagehead">
          <div className="pagehead-title">Companies</div>
          <div className="pagehead-sub">Search companies directly by industry, size, keywords, HQ and type.</div>
        </div>
        {err && <div className="err">{err}</div>}
        {tam != null && <div className="card">
          <div className="tam"><b>{tam.total_results.toLocaleString()}</b> companies match your filters <span className="hint">(your total audience — “TAM”)</span></div>
          {tam.industries_unmatched?.length > 0 && (
            <div className="warn">{tam.industries_unmatched.length} not in Blitz's list yet: {tam.industries_unmatched.join(", ")}. Pick the closest match from the dropdown so it filters correctly.</div>
          )}
          {tam.industries_matched?.length > 0 && (
            <div className="okmsg">✓ {tam.industries_matched.length} industr{tam.industries_matched.length === 1 ? "y" : "ies"} applied to the count.</div>
          )}
        </div>}
        <ResultsTable title="Companies" columns={cols} rows={rows} busy={busy}
          toolbar={<>
            <button className="ghost sm" disabled={busy} onClick={() => run(async () => setTam(await api.countCompanies(filters())))}>📊 Check TAM</button>
            <button className="ghost sm" disabled={busy} onClick={() => { setLimit(50); doSearch(50); }}>Search companies</button>
            {rows.length >= limit && <button className="ghost sm" disabled={busy} onClick={() => { const l = limit + 50; setLimit(l); doSearch(l); }}>Load more</button>}
            <ExportBtns rows={rows} cols={cols.map((c) => c.key)} tab="companies" />
            <ExportProfileMenu rows={rows} cols={cols.map((c) => c.key)} tab="companies" />
            {rows.length > 0 && <button className="ghost sm" onClick={() => onSendToWaterfall(rows.map((r) => r.linkedin_url).filter(Boolean))}>🌊 Send to Waterfall</button>}
          </>} />
      </main>
    </div>
  );
}

// ---------------------------------------------------------------- Company Staff
export function StaffTab({ enums, countryOpts }) {
  const { busy, err, run } = useRun();
  const [company, setCompany] = useState([]);   // single-value CHIP (URL or domain), not free text
  const cv = (company[0] || "").trim();           // the current company value
  const [resolveMsg, setResolveMsg] = useState(null);   // { ok, text } — verify the domain resolves before searching
  const [levels, setLevels] = useState([]);
  const [functions, setFunctions] = useState([]);
  const [countries, setCountries] = useState([]);
  const [regions, setRegions] = useState([]);
  const [minConn, setMinConn] = useState("");
  const resolveDomain = () => run(async () => {
    const q = cv;
    if (!q) return;
    if (q.startsWith("http")) { setResolveMsg({ ok: true, text: "✓ Already a LinkedIn URL — ready to search." }); return; }
    const r = await api.resolveDomains([q]);
    const url = (r.company_linkedin_urls || [])[0];
    if (url) { setCompany([url]); setResolveMsg({ ok: true, text: `✓ ${q} → ${url}` }); return; }
    // No direct match — fall back to the best name-suggestion (with evidence to verify), like People.
    const sug = (r.suggestions || [])[0];
    if (sug && sug.company_linkedin_url) {
      setCompany([sug.company_linkedin_url]);
      setResolveMsg({ ok: true, review: true, url: sug.company_linkedin_url,
        text: `⚠ No direct match — best guess by name: ${sug.company_name || "?"}${sug.website ? ` · website on file: ${sug.website}` : ""}. Verify it's the right company, then Search.` });
      return;
    }
    setResolveMsg({ ok: false, text: `✗ Couldn't resolve “${q}” to a company. Check the domain, or paste the LinkedIn URL directly.` });
  });
  const [page, setPage] = useState(1);
  const [rows, setRows] = useState([]);
  const [meta, setMeta] = useState(null);
  const fetchPage = (p, append = false) => run(async () => {
    // Suppression pre-check: if this company's domain is on the shared do-not-contact list, block the search.
    if (!cv.startsWith("http") && cv) {
      const dom = cv.toLowerCase();
      try {
        const d = await api.getDnc();
        if ((d.domains || []).map((x) => String(x).toLowerCase()).includes(dom)) {
          toast(`${dom} is on the do-not-contact list — search blocked.`, "error");
          return;
        }
      } catch { /* suppression list unavailable — proceed */ }
    }
    const r = await api.employeeFinder({
      company_linkedin_url: cv.startsWith("http") ? cv : "",
      domain: cv.startsWith("http") ? "" : cv,
      job_levels: levels, job_functions: functions, countries,
      sales_regions: regions, min_connections: minConn ? +minConn : null, page: p,
    });
    // Load more ACCUMULATES (like People/Companies) instead of replacing the page.
    setRows((prev) => append ? [...prev, ...(r.results || [])] : (r.results || []));
    setMeta(r); setPage(p);
  });
  // Seniority/Function are Blitz INPUT filters, not returned on employee-finder rows — so no columns for them.
  const cols = [
    { key: "full_name", label: "Name" }, { key: "title", label: "Title" },
    { key: "email", label: "Email" }, { key: "industry", label: "Industry" },
    { key: "country", label: "Country" }, { key: "linkedin_url", label: "LinkedIn", link: true },
  ];
  return (
    <div className="mode">
      <aside className="filters">
        <div className="grouphdr grouphdr-row">Company Staff (employee finder)
          <button type="button" className="clear-link" onClick={() => { setCompany([]); setResolveMsg(null); setLevels([]); setFunctions([]); setCountries([]); setRegions([]); setMinConn(""); setRows([]); setMeta(null); }}>Clear all</button>
        </div>
        <Sec title="🏢 Company" open={true}>
          <label>Company LinkedIn URL or domain</label>
          <MultiSelect options={[]} value={company} onChange={(v) => { setCompany(v.slice(-1)); setResolveMsg(null); }} placeholder="linkedin.com/company/acme  OR  acme.com" />
          <button className="ghost sm" style={{ marginTop: 8 }} disabled={busy || !cv} onClick={resolveDomain}>Resolve domain → company</button>
          {resolveMsg && <div className={resolveMsg.review ? "warn" : resolveMsg.ok ? "okmsg" : "warn"} style={{ marginTop: 6, wordBreak: "break-all" }}>{resolveMsg.text}
            {resolveMsg.review && resolveMsg.url && <> <a href={resolveMsg.url} target="_blank" rel="noreferrer">verify ↗</a></>}</div>}
        </Sec>
        <Sec title="🔍 Who to find" open={true}>
          <label>Seniority</label>
          <Chips options={enums?.job_levels} sel={levels} onT={(o) => setLevels(toggle(levels, o))} />
          <label>Function</label>
          <Chips options={enums?.job_functions} sel={functions} onT={(o) => setFunctions(toggle(functions, o))} />
        </Sec>
        <Sec title="📍 Location &amp; reach">
          <label>Countries</label>
          <MultiSelect strict options={countryOpts} value={countries} onChange={setCountries} placeholder="Country…" />
          <label>Sales regions</label>
          <Chips options={enums?.sales_regions} sel={regions} onT={(o) => setRegions(toggle(regions, o))} />
          <label>Min connections</label>
          <input type="number" className="num" placeholder="e.g. 500" value={minConn} onChange={(e) => setMinConn(e.target.value)} />
        </Sec>
      </aside>
      <main>
        <div className="pagehead">
          <div className="pagehead-title">Company Staff</div>
          <div className="pagehead-sub">Find people at a specific company (employee finder).</div>
        </div>
        {err && <div className="err">{err}</div>}
        {meta?.error && <div className="warn">{meta.error}</div>}
        <ResultsTable title="Staff" columns={cols} rows={rows} busy={busy}
          empty="Enter a company and Search."
          toolbar={<>
            <button className="ghost sm" disabled={busy || !cv} onClick={() => fetchPage(1)}>Search</button>
            {meta && <span className="hint">{rows.length} loaded{meta.total_pages ? ` · page ${meta.page} / ${meta.total_pages}` : ""}</span>}
            {meta && (meta.total_pages ? page < meta.total_pages : (meta.results || []).length > 0) &&
              <button className="ghost sm" disabled={busy} onClick={() => fetchPage(page + 1, true)}>Load more</button>}
            <button className="ghost sm" disabled={busy || !rows.length} onClick={() => run(() => enrichPersonRows(rows, setRows, "email"))}>✉ Enrich emails</button>
            <button className="ghost sm" disabled={busy || !rows.length} onClick={() => run(() => enrichCompanyForRows(rows, setRows))}>🏢 Enrich company</button>
            <ExportBtns rows={rows} cols={cols.map((c) => c.key)} tab="staff" />
            <ExportProfileMenu rows={rows} cols={cols.map((c) => c.key)} tab="staff" />
          </>} />
      </main>
    </div>
  );
}

// ---------------------------------------------------------------- Waterfall ICP
export function WaterfallTab({ seed }) {
  const { busy, err, run } = useRun();
  const [urls, setUrls] = useState("");
  const [maxPer, setMaxPer] = useState(3);
  const [enforceCurrent, setEnforceCurrent] = useState(true);
  const [autoEmail, setAutoEmail] = useState(true);
  const [autoCompany, setAutoCompany] = useState(true);
  const [tiers, setTiers] = useState([{ include: [], exclude: [], headline: false }]);
  const [rows, setRows] = useState([]);
  const [stale, setStale] = useState(0);
  useEffect(() => { if (seed && seed.length) setUrls(seed.join("\n")); }, [seed]);
  const setTier = (i, patch) => setTiers((t) => t.map((x, j) => (j === i ? { ...x, ...patch } : x)));
  const cols = [
    { key: "company", label: "Company" }, { key: "full_name", label: "Name" }, { key: "title", label: "Title" },
    { key: "icp_tier", label: "Tier", pill: true, pillClass: () => "manual_review" },
    { key: "title_match", label: "Role", pill: true, pillClass: (v) => (v === "current" ? "passed" : "failed") },
    { key: "ranking", label: "Rank" }, { key: "email", label: "Email" },
    { key: "industry", label: "Industry" }, { key: "company_size", label: "Size" },
    { key: "linkedin_url", label: "LinkedIn", link: true },
  ];
  const go = () => run(async () => {
    const r = await api.waterfall({
      company_linkedin_urls: splitList(urls),
      cascade: tiers.map((t) => ({ include_title: t.include, exclude_title: t.exclude, include_headline_search: t.headline })),
      max_results: +maxPer || 3, enforce_current: enforceCurrent,
    });
    const rws = r.results || [];
    setRows(rws); setStale(r.stale || 0);
    if (autoEmail && rws.length) await enrichPersonRows(rws, setRows, "email");       // auto-enrich
    if (autoCompany && rws.length) await enrichCompanyForRows(rws, setRows);
  });
  return (
    <div className="mode">
      <aside className="filters">
        <div className="grouphdr grouphdr-row">Waterfall ICP
          <button type="button" className="clear-link" onClick={() => { setUrls(""); setMaxPer(3); setEnforceCurrent(true); setAutoEmail(true); setAutoCompany(true); setTiers([{ include: [], exclude: [], headline: false }]); setRows([]); setStale(0); }}>Clear all</button>
        </div>
        <p className="lookup-desc" style={{ margin: "0 0 6px" }}>Finds the best decision-maker per company using an ordered title cascade: <b>tier 1 first</b>, falling through to lower tiers if nobody matches.</p>
        <Sec title="🏢 Target companies" open={true}>
          <label>Target company LinkedIn URLs <span className="hint">one per line — runs the cascade for each</span></label>
          <textarea rows={4} value={urls} onChange={(e) => setUrls(e.target.value)} placeholder="https://linkedin.com/company/acme" />
          <label>Max matches per company</label>
          <input type="number" min={1} max={10} className="num" value={maxPer} onChange={(e) => setMaxPer(e.target.value)} />
        </Sec>
        <Sec title="🪜 Title cascade" note="tier 1 = highest priority" open={true}>
          {tiers.map((t, i) => (
            <div className="sec tier" key={i} style={{ marginBottom: 8 }}>
              <div className="secsum" style={{ cursor: "default" }}>Tier {i + 1}
                {tiers.length > 1 && <span className="secnote" style={{ cursor: "pointer" }} onClick={() => setTiers(tiers.filter((_, j) => j !== i))}>remove ✕</span>}</div>
              <div className="secbody">
                <label>Include titles</label>
                <MultiSelect options={[]} value={t.include} onChange={(v) => setTier(i, { include: v })} placeholder="CMO, VP Marketing…" />
                <label>Exclude titles</label>
                <MultiSelect options={[]} value={t.exclude} onChange={(v) => setTier(i, { exclude: v })} placeholder="assistant…" />
                <label className="check"><input type="checkbox" checked={t.headline} onChange={(e) => setTier(i, { headline: e.target.checked })} /> Also search headline</label>
              </div>
            </div>
          ))}
          <button className="ghost sm" onClick={() => setTiers([...tiers, { include: [], exclude: [], headline: false }])}>+ Add tier</button>
        </Sec>
        <Sec title="⚙ On run" open={true}>
          <label className="check"><input type="checkbox" checked={autoEmail} onChange={(e) => setAutoEmail(e.target.checked)} /> Enrich verified emails</label>
          <label className="check"><input type="checkbox" checked={autoCompany} onChange={(e) => setAutoCompany(e.target.checked)} /> Add industry + exact company size</label>
          <label className="check"><input type="checkbox" checked={enforceCurrent} onChange={(e) => setEnforceCurrent(e.target.checked)} /> Only current role <span className="hint">drops a match based on a past, not current, title</span></label>
        </Sec>
      </aside>
      <main>
        <div className="pagehead">
          <div className="pagehead-title">Waterfall ICP</div>
          <div className="pagehead-sub">Tiered decision-maker cascade across a company list.</div>
        </div>
        {err && <div className="err">{err}</div>}
        {enforceCurrent && stale > 0 && <div className="warn">⚠ {stale} contact(s) matched only a <b>past</b> role (flagged “past” below) — verify before using.</div>}
        <ResultsTable title="Waterfall results" columns={cols} rows={rows} busy={busy}
          empty="Add target companies + a cascade, then Run."
          toolbar={<>
            <button className="ghost sm" disabled={busy || !splitList(urls).length} onClick={go}>🌊 Run waterfall</button>
            <button className="ghost sm" disabled={busy || !rows.length} onClick={() => run(() => enrichPersonRows(rows, setRows, "email"))}>✉ Enrich emails</button>
            <button className="ghost sm" disabled={busy || !rows.length} onClick={() => run(() => enrichCompanyForRows(rows, setRows))}>🏢 Enrich company</button>
            <ExportBtns rows={rows} cols={cols.map((c) => c.key)} tab="waterfall" />
            <ExportProfileMenu rows={rows} cols={cols.map((c) => c.key)} tab="waterfall" />
          </>} />
      </main>
    </div>
  );
}

// ---------------------------------------------------------------- Lookups
// One card per tool. Most have a single action; Domain ⇄ LinkedIn has two (both directions),
// mirroring Blitz Prospector — two inputs + two buttons, one shared result.
const LOOKUP_CARDS = [
  { icon: "✉", title: "Email finder", desc: "LinkedIn profile → validated work email. 1 credit on success.",
    actions: [{ kind: "email", field: { key: "person_linkedin_url", placeholder: "https://www.linkedin.com/in/…" }, cta: "Find email" }] },
  { icon: "📞", title: "Phone finder", desc: "LinkedIn profile → mobile / direct phone (US). ~5 credits on success.",
    actions: [{ kind: "phone", field: { key: "person_linkedin_url", placeholder: "https://www.linkedin.com/in/…" }, cta: "Find phone" }] },
  { icon: "🔁", title: "Reverse email", desc: "Work email → full person profile.",
    actions: [{ kind: "email-to-person", field: { key: "email", placeholder: "jane@acme.com" }, cta: "Identify person" }] },
  { icon: "🔁", title: "Reverse phone", desc: "Phone number → full person profile.",
    actions: [{ kind: "phone-to-person", field: { key: "phone", placeholder: "+14155551234" }, cta: "Identify person" }] },
  { icon: "🏢", title: "Company enrichment", desc: "Company LinkedIn URL → full firmographics.",
    actions: [{ kind: "company", field: { key: "company_linkedin_url", placeholder: "https://www.linkedin.com/company/…" }, cta: "Enrich company" }] },
  { icon: "🌐", title: "Domain ⇄ LinkedIn", desc: "Resolve either direction.",
    actions: [
      { kind: "domain-to-linkedin", field: { key: "domain", placeholder: "acme.com" }, cta: "Domain → LinkedIn" },
      { kind: "linkedin-to-domain", field: { key: "company_linkedin_url", placeholder: "https://www.linkedin.com/company/…" }, cta: "LinkedIn → domain" },
    ] },
  { icon: "🗺", title: "Headcount by country", desc: "Company LinkedIn URL → employee split by country.",
    actions: [{ kind: "company-distribution-by-country", field: { key: "company_linkedin_url", placeholder: "https://www.linkedin.com/company/…" }, cta: "Get distribution" }] },
  { icon: "🏛", title: "Headcount by department", desc: "Company LinkedIn URL → employee split by department.",
    actions: [{ kind: "company-distribution-by-department", field: { key: "company_linkedin_url", placeholder: "https://www.linkedin.com/company/…" }, cta: "Get distribution" }] },
];

function LookupCard({ card }) {
  const { busy, err, run } = useRun();
  const [params, setParams] = useState({});
  const [result, setResult] = useState(null);
  const go = (a) => run(async () => setResult(await api.lookup(a.kind, { [a.field.key]: (params[a.field.key] || "").trim() })));
  return (
    <div className="card lookup-card">
      <h3 className="lookup-title">{card.icon} {card.title}</h3>
      <p className="lookup-desc">{card.desc}</p>
      {card.actions.map((a) => {
        const val = params[a.field.key] || "";
        const canGo = !!val.trim();
        return (
          <div className="lookup-action" key={a.kind}>
            <input value={val} placeholder={a.field.placeholder}
              onChange={(e) => setParams({ ...params, [a.field.key]: e.target.value })}
              onKeyDown={(e) => { if (e.key === "Enter" && canGo && !busy) go(a); }} />
            <button className="run sm" disabled={busy || !canGo} onClick={() => go(a)}>{busy ? "Looking up…" : a.cta}</button>
          </div>
        );
      })}
      {err && <div className="err">{err}</div>}
      {result && <pre className="jsonbox lookup-out">{JSON.stringify(result.result, null, 2)}</pre>}
    </div>
  );
}

export function LookupsTab() {
  return (
    <div className="lookups">
      <div className="pagehead">
        <div className="pagehead-title">Lookups</div>
        <div className="pagehead-sub">One-off enrichment — each tool runs on its own.</div>
      </div>
      <div className="lookup-grid">
        {LOOKUP_CARDS.map((c) => <LookupCard key={c.title} card={c} />)}
      </div>
    </div>
  );
}

// ---------------------------------------------------------------- Pulls: in-app leads table
// Browse a run's routed leads (GET /api/jobs/{id}/leads) without downloading the workbook — the
// rows are already mapped to the export's canonical column names.
const RUN_LEADS_COLS = [
  { key: "First Name", label: "First" }, { key: "Last Name", label: "Last" },
  { key: "Title", label: "Title" }, { key: "Company Name", label: "Company" },
  { key: "Email", label: "Email" }, { key: "Phone Number", label: "Phone" },
  { key: "Location", label: "Location" },
  { key: "_tab", label: "Bucket", pill: true, pillClass: (v) => (v === "Sendable" ? "passed" : "manual_review") },
  { key: "Person Linkedin Url", label: "LinkedIn", link: true },
];
const RUN_LEADS_PAGE = 100;

export function RunLeadsTable({ jobId }) {
  const [rows, setRows] = useState([]);
  const [total, setTotal] = useState(0);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");

  const load = (offset) => {
    setBusy(true); setErr("");
    api.jobLeads(jobId, offset, RUN_LEADS_PAGE)
      .then((r) => { setTotal(r.total); setRows((prev) => (offset === 0 ? r.leads : [...prev, ...r.leads])); })
      .catch((e) => setErr(cleanErr(e)))
      .finally(() => setBusy(false));
  };
  useEffect(() => { load(0); }, [jobId]);

  return (
    <div style={{ marginTop: 8 }}>
      {err && <div className="err">{err}</div>}
      <ResultsTable title="Leads" columns={RUN_LEADS_COLS} rows={rows} busy={busy}
        empty="No leads yet — check back once the pull has delivered some."
        toolbar={<>
          {rows.length < total && (
            <button className="ghost sm" disabled={busy} onClick={() => load(rows.length)}>
              {busy ? "Loading…" : `Load more (${rows.length}/${total})`}
            </button>
          )}
          <ExportBtns rows={rows} cols={RUN_LEADS_COLS.map((c) => c.key)} tab="run-leads" />
          <ExportProfileMenu rows={rows} cols={RUN_LEADS_COLS.map((c) => c.key)} tab="run-leads" />
        </>} />
    </div>
  );
}
