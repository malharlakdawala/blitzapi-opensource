import React, { useEffect, useRef, useState } from "react";
import { api, download } from "./api.js";
import MultiSelect from "./MultiSelect.jsx";

const splitList = (s) => (s || "").split(/[\n,;]+/).map((x) => x.trim()).filter(Boolean);
const toggle = (arr, v) => (arr.includes(v) ? arr.filter((x) => x !== v) : [...arr, v]);

// small loading/error wrapper
function useRun() {
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const run = async (fn) => {
    setErr(""); setBusy(true);
    try { return await fn(); } catch (e) { setErr(String(e.message || e)); }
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
function ResultsTable({ title, columns, rows, toolbar, busy, empty }) {
  return (
    <div className="card">
      <div className="toolbar" style={{ marginBottom: 12 }}>
        <div className="toolbar-title">{title} {rows.length > 0 && <span className="hint">{rows.length} shown</span>}</div>
        <div className="toolbar-right">{toolbar}</div>
      </div>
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
                      {c.pill && r[c.key] ? <span className={`pill ${c.pillClass ? c.pillClass(r[c.key]) : "passed"}`}>{r[c.key]}</span>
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
    <button className="ghost sm" onClick={() => download("/api/export/csv", { body: { rows, columns: cols, tab }, filename: tab + ".csv" })}>⬇ CSV</button>
    <button className="ghost sm" onClick={() => download("/api/export/xlsx", { body: { rows, columns: cols, tab }, filename: tab + ".xlsx" })}>⬇ XLSX</button>
  </>
);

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
  const [f, setF] = useState({ industries: [], industries_exclude: [], employee_ranges: [], emp_min: "", emp_max: "",
    keywords: [], names: [], company_types: [], hq_countries: [], min_followers: "" });
  const set = (k, v) => setF((s) => ({ ...s, [k]: v }));
  const [rows, setRows] = useState([]);
  const [tam, setTam] = useState(null);
  const [sel, setSel] = useState([]);
  const filters = () => ({
    person: {},
    company: {
      industries: f.industries, industries_exclude: f.industries_exclude,
      employee_ranges: f.employee_ranges,
      employee_count: { min: f.emp_min ? +f.emp_min : null, max: f.emp_max ? +f.emp_max : null },
      keywords: f.keywords, names: f.names, types: f.company_types,
      hq_countries: f.hq_countries, min_followers: f.min_followers ? +f.min_followers : null,
    },
  });
  const cols = [
    { key: "name", label: "Company" }, { key: "industry", label: "Industry" },
    { key: "employees", label: "Employees" }, { key: "hq_country", label: "HQ" },
    { key: "website", label: "Website" }, { key: "linkedin_url", label: "LinkedIn", link: true },
  ];
  return (
    <div className="mode">
      <aside className="filters">
        <div className="grouphdr">Company filters</div>
        <label>Industries (include)</label>
        <MultiSelect options={enums?.industries || []} value={f.industries} onChange={(v) => set("industries", v)} placeholder="Search / paste industries…" />
        <label>Industries (exclude)</label>
        <MultiSelect options={enums?.industries || []} value={f.industries_exclude} onChange={(v) => set("industries_exclude", v)} placeholder="Exclude…" />
        <label>Company size (buckets)</label>
        <Chips options={enums?.employee_ranges} sel={f.employee_ranges} onT={(o) => set("employee_ranges", toggle(f.employee_ranges, o))} />
        <label>Exact size range</label>
        <div className="row">
          <input type="number" className="num" placeholder="min e.g. 10" value={f.emp_min} onChange={(e) => set("emp_min", e.target.value)} />
          <input type="number" className="num" placeholder="max e.g. 200" value={f.emp_max} onChange={(e) => set("emp_max", e.target.value)} />
        </div>
        <label>Keywords</label>
        <MultiSelect options={[]} value={f.keywords} onChange={(v) => set("keywords", v)} placeholder="fintech, payments…" />
        <label>Company name</label>
        <MultiSelect options={[]} value={f.names} onChange={(v) => set("names", v)} placeholder="Acme…" />
        <label>Company type</label>
        <Chips options={enums?.company_types} sel={f.company_types} onT={(o) => set("company_types", toggle(f.company_types, o))} />
        <label>HQ countries</label>
        <MultiSelect options={countryOpts} value={f.hq_countries} onChange={(v) => set("hq_countries", v)} placeholder="HQ country…" />
        <label>Min LinkedIn followers</label>
        <input type="number" className="num" placeholder="e.g. 1000" value={f.min_followers} onChange={(e) => set("min_followers", e.target.value)} />
      </aside>
      <main>
        {err && <div className="err">{err}</div>}
        {tam != null && <div className="card"><div className="tam">TAM: <b>{tam.total_results.toLocaleString()}</b> companies match</div>
          {tam.industries_unmatched?.length > 0 && <div className="warn">⚠ not recognized: {tam.industries_unmatched.join(", ")}</div>}</div>}
        <ResultsTable title="Companies" columns={cols} rows={rows} busy={busy}
          toolbar={<>
            <button className="primary" disabled={busy} onClick={() => run(async () => setTam(await api.countCompanies(filters())))}>📊 Check TAM</button>
            <button className="run" disabled={busy} onClick={() => run(async () => { const r = await api.searchCompanies(filters(), 50); setRows(r.companies || []); })}>Search companies</button>
            <ExportBtns rows={rows} cols={cols.map((c) => c.key)} tab="companies" />
            {rows.length > 0 && <button className="ghost sm" onClick={() => onSendToWaterfall(rows.map((r) => r.linkedin_url).filter(Boolean))}>🌊 Send to Waterfall</button>}
          </>} />
      </main>
    </div>
  );
}

// ---------------------------------------------------------------- Company Staff
export function StaffTab({ enums, countryOpts }) {
  const { busy, err, run } = useRun();
  const [company, setCompany] = useState("");
  const [levels, setLevels] = useState([]);
  const [functions, setFunctions] = useState([]);
  const [countries, setCountries] = useState([]);
  const [page, setPage] = useState(1);
  const [rows, setRows] = useState([]);
  const [meta, setMeta] = useState(null);
  const fetchPage = (p) => run(async () => {
    const r = await api.employeeFinder({
      company_linkedin_url: company.startsWith("http") ? company.trim() : "",
      domain: company.startsWith("http") ? "" : company.trim(),
      job_levels: levels, job_functions: functions, countries, page: p,
    });
    setRows(r.results || []); setMeta(r); setPage(p);
  });
  const cols = [
    { key: "full_name", label: "Name" }, { key: "title", label: "Title" },
    { key: "job_level", label: "Seniority" }, { key: "job_function", label: "Function" },
    { key: "country", label: "Country" }, { key: "linkedin_url", label: "LinkedIn", link: true },
  ];
  return (
    <div className="mode">
      <aside className="filters">
        <div className="grouphdr">Company Staff (employee finder)</div>
        <label>Company LinkedIn URL or domain</label>
        <input value={company} onChange={(e) => setCompany(e.target.value)} placeholder="linkedin.com/company/acme  OR  acme.com" />
        <label>Seniority</label>
        <Chips options={enums?.job_levels} sel={levels} onT={(o) => setLevels(toggle(levels, o))} />
        <label>Function</label>
        <Chips options={enums?.job_functions} sel={functions} onT={(o) => setFunctions(toggle(functions, o))} />
        <label>Countries</label>
        <MultiSelect options={countryOpts} value={countries} onChange={setCountries} placeholder="Country…" />
      </aside>
      <main>
        {err && <div className="err">{err}</div>}
        {meta?.error && <div className="warn">{meta.error}</div>}
        <ResultsTable title="Staff" columns={cols} rows={rows} busy={busy}
          empty="Enter a company and Search."
          toolbar={<>
            <button className="run" disabled={busy || !company.trim()} onClick={() => fetchPage(1)}>Search</button>
            {meta && <span className="hint">page {meta.page}{meta.total_pages ? ` / ${meta.total_pages}` : ""}</span>}
            {meta && (meta.total_pages ? page < meta.total_pages : rows.length > 0) &&
              <button className="ghost sm" disabled={busy} onClick={() => fetchPage(page + 1)}>Next →</button>}
            <ExportBtns rows={rows} cols={cols.map((c) => c.key)} tab="staff" />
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
  const [tiers, setTiers] = useState([{ include: [], exclude: [], headline: false }]);
  const [rows, setRows] = useState([]);
  useEffect(() => { if (seed && seed.length) setUrls(seed.join("\n")); }, [seed]);
  const setTier = (i, patch) => setTiers((t) => t.map((x, j) => (j === i ? { ...x, ...patch } : x)));
  const cols = [
    { key: "company", label: "Company" }, { key: "full_name", label: "Name" }, { key: "title", label: "Title" },
    { key: "icp_tier", label: "Tier", pill: true, pillClass: () => "manual_review" },
    { key: "ranking", label: "Rank" }, { key: "linkedin_url", label: "LinkedIn", link: true },
  ];
  const go = () => run(async () => {
    const r = await api.waterfall({
      company_linkedin_urls: splitList(urls),
      cascade: tiers.map((t) => ({ include_title: t.include, exclude_title: t.exclude, include_headline_search: t.headline })),
      max_results: +maxPer || 3,
    });
    setRows(r.results || []);
  });
  return (
    <div className="mode">
      <aside className="filters">
        <div className="grouphdr">Waterfall ICP</div>
        <label>Target company LinkedIn URLs <span className="hint">one per line</span></label>
        <textarea rows={4} value={urls} onChange={(e) => setUrls(e.target.value)} placeholder="https://linkedin.com/company/acme" />
        <label>Max matches per company</label>
        <input type="number" min={1} max={10} className="num" value={maxPer} onChange={(e) => setMaxPer(e.target.value)} />
        <div className="grouphdr">Title cascade <span className="hint">tier order = priority</span></div>
        {tiers.map((t, i) => (
          <div className="sec" key={i} style={{ marginBottom: 8 }}>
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
      </aside>
      <main>
        {err && <div className="err">{err}</div>}
        <ResultsTable title="Waterfall results" columns={cols} rows={rows} busy={busy}
          empty="Add target companies + a cascade, then Run."
          toolbar={<>
            <button className="run" disabled={busy || !splitList(urls).length} onClick={go}>🌊 Run waterfall</button>
            <ExportBtns rows={rows} cols={cols.map((c) => c.key)} tab="waterfall" />
          </>} />
      </main>
    </div>
  );
}

// ---------------------------------------------------------------- Lookups
export function LookupsTab() {
  const { busy, err, run } = useRun();
  const [kinds, setKinds] = useState([]);
  const [kind, setKind] = useState("");
  const [params, setParams] = useState({});
  const [result, setResult] = useState(null);
  useEffect(() => { api.lookupKinds().then((r) => setKinds(r.kinds || [])).catch(() => {}); }, []);
  const cur = kinds.find((k) => k.kind === kind);
  const go = () => run(async () => setResult(await api.lookup(kind, params)));
  return (
    <div className="mode">
      <aside className="filters">
        <div className="grouphdr">Lookups <span className="hint">one-off enrichment</span></div>
        <div className="chips">
          {kinds.map((k) => (
            <button key={k.kind} className={kind === k.kind ? "chip on" : "chip"}
              onClick={() => { setKind(k.kind); setParams({}); setResult(null); }}>{k.kind}</button>
          ))}
        </div>
        {cur && (
          <div style={{ marginTop: 12 }}>
            {cur.params.map((p) => (
              <div key={p}>
                <label>{p.replace(/_/g, " ")}</label>
                <input value={params[p] || ""} onChange={(e) => setParams({ ...params, [p]: e.target.value })} placeholder={p} />
              </div>
            ))}
            <button className="run" style={{ marginTop: 12 }} disabled={busy || cur.params.some((p) => !params[p])} onClick={go}>Run lookup</button>
          </div>
        )}
      </aside>
      <main>
        {err && <div className="err">{err}</div>}
        {!kind && <div className="empty">Pick a lookup tool on the left.</div>}
        {result && (
          <div className="card">
            <div className="jobhdr">Result <span className="hint">{result.kind}</span></div>
            <pre className="jsonbox">{JSON.stringify(result.result, null, 2)}</pre>
          </div>
        )}
      </main>
    </div>
  );
}
