import React, { useEffect, useRef, useState } from "react";
import { api, downloadGet } from "./api.js";
import { toast, Toaster, cleanErr } from "./toast.jsx";
import MultiSelect from "./MultiSelect.jsx";
import Sec from "./Sec.jsx";
import { CreditsBadge, CompaniesTab, StaffTab, WaterfallTab, LookupsTab, PeoplePreview } from "./modes.jsx";

const splitList = (s) => (s || "").split(/[\n\r,;\t]+/).map((x) => x.trim()).filter(Boolean);
const toggle = (arr, v) => (arr.includes(v) ? arr.filter((x) => x !== v) : [...arr, v]);

// Collapsible filter section — MODULE-LEVEL (not inside App) with its own open state, so a re-render
// (e.g. adding a chip) can't remount it and snap it shut. Body stays mounted (hidden) so the
// MultiSelect inside keeps its typed text + selections.

const TABS = [
  { id: "people", label: "People" },
  { id: "companies", label: "Companies" },
  { id: "staff", label: "Company Staff" },
  { id: "waterfall", label: "Waterfall ICP" },
  { id: "lookups", label: "Lookups" },
  { id: "pulls", label: "Pulls" },
];
const COMING = {
  companies: "Search companies directly by industry, size, keywords, HQ and type.",
  staff: "Find people at a specific company (employee finder).",
  waterfall: "Tiered decision-maker cascade across a company list (Waterfall ICP).",
  lookups: "One-off enrichment — a LinkedIn URL or domain → company / email details.",
};

const num = (v) => { const n = parseInt(v, 10); return Number.isFinite(n) ? n : null; };

const empty = {
  // person
  titles: [], titles_exclude: [], titles_exact: false, include_headline: false,
  countries: [], countries_exclude: [], cities: [], continents: [], sales_regions: [],
  min_connections: "", job_levels: [], job_functions: [],
  education: [], education_exclude: [],
  // company
  industries: [], industries_exclude: [], keywords: [], keywords_exclude: [],
  names: [], names_exclude: [], employee_ranges: [], company_types: [], company_types_exclude: [],
  emp_min: "", emp_max: "", founded_min: "", founded_max: "", min_followers: "", web_traffic_tier: "",
  hq_countries: [], hq_states: [], hq_cities: [], hq_sales_regions: [], hq_continents: [],
  // Blitz new filters
  revenue_min: "", revenue_max: "", traffic_min: "", traffic_max: "", adspend_min: "", adspend_max: "",
  naics: [], naics_exclude: [], sic: [], sic_exclude: [],
  funding_types: [], funding_types_exclude: [], funding_min: "", funding_max: "", funding_year_min: "", funding_year_max: "",
  lead_investors: [], lead_investors_exclude: [],
  domains: [], company_urls: [], only_current_role: true,
};

export default function App({ user, onLogout, onOpenAdmin }) {
  // Restore the last filter set so a browser refresh doesn't wipe titles/location/etc. (a refresh to
  // clear the domain boxes would otherwise lose everything). Merged over `empty` so new fields default.
  const [f, setF] = useState(() => {
    try { const s = localStorage.getItem("icp_filters"); if (s) return { ...empty, ...JSON.parse(s) }; } catch { /* private mode / bad json */ }
    return empty;
  });
  const [enums, setEnums] = useState(null);
  const [goal, setGoal] = useState(100);
  const [maxPerCompany, setMaxPerCompany] = useState(0);   // 0 = unlimited (no per-company cap)
  const [campaign, setCampaign] = useState("");
  const [client, setClient] = useState("");
  const [clients, setClients] = useState([]);
  const [clientHint, setClientHint] = useState("");
  const [dncOpen, setDncOpen] = useState(false);
  const [dnc, setDnc] = useState({ emails: [], domains: [] });
  const [dncInput, setDncInput] = useState("");
  const [manageOpen, setManageOpen] = useState(false);
  const [newClientName, setNewClientName] = useState("");
  const addClientInline = () => run("client", async () => {
    const n = newClientName.trim();
    if (!n) return;
    await api.createClient(n); await loadClients(); setNewClientName("");
    toast(`Client "${n}" added`, "success");
  });
  const deleteClientFn = (name) => run("client", async () => {
    if (!window.confirm(`Remove client "${name}"? Its do-not-contact list is deleted too. (Used-lead history is kept.)`)) return;
    await api.deleteClient(name); await loadClients();
    if (client === name) setClient("");
    toast(`Client "${name}" removed`, "info");
  });
  const [editClient, setEditClient] = useState(null);   // client name being renamed
  const [editName, setEditName] = useState("");
  const renameClientFn = () => run("client", async () => {
    const nn = editName.trim();
    if (!nn) return;
    if (nn === editClient) { setEditClient(null); return; }
    const r = await api.renameClient(editClient, nn);
    if (r.error) { toast(r.error, "error"); return; }
    await loadClients();
    if (client === editClient) setClient(nn);
    setEditClient(null); toast(`Renamed to "${nn}"`, "success");
  });
  const loadClients = () => api.clients().then((r) => setClients((r.clients || []).map((c) => c.name))).catch(() => {});
  const [blkConn, setBlkConn] = useState({ sheet: "", tab: "" });   // pending picker selection
  const [blkSaved, setBlkSaved] = useState("");                     // tab actually connected (server-side); "" = none
  const [blkPreview, setBlkPreview] = useState(null);   // { ok, count, emails, sample, error }
  const [blkTabs, setBlkTabs] = useState(null);         // null=not loaded yet, []=loaded/empty
  const [blkTabsErr, setBlkTabsErr] = useState("");
  // Load the tab names for the sheet the user has entered (blank = the shared block-list sheet) so
  // the picker is a real dropdown, not a guess-the-name text box.
  const loadBlkTabs = (sheet) => run("blktabs", async () => {
    setBlkTabsErr(""); setBlkTabs(null);
    try {
      const r = await api.blocklists(sheet || "");
      if (!r.configured) { setBlkTabsErr("Google service account not configured."); setBlkTabs([]); return; }
      setBlkTabs(r.tabs || []);
      if (!(r.tabs || []).length) setBlkTabsErr("No tabs found in that sheet (check the link / sharing).");
    } catch (e) { setBlkTabsErr("Couldn't open that sheet — check the link and that it's shared."); setBlkTabs([]); }
  });
  const openDnc = () => run("dnc", async () => {
    if (!client) { setClientHint("Pick a client first — the DNC list is per client."); return; }
    setDnc(await api.getDnc(client));
    let conn = { sheet: "", tab: "" };
    try { conn = await api.getClientBlocklist(client); } catch { /* none */ }
    setBlkConn(conn); setBlkSaved(conn.tab || ""); setBlkPreview(null); setBlkTabs(null); setBlkTabsErr(""); setDncOpen(true);
    if (conn.tab) {
      // already connected — fill the count/preview in the background (validate, don't re-store)
      api.setClientBlocklist(client, conn.sheet, conn.tab).then((r) => setBlkPreview(r)).catch(() => {});
    } else {
      loadBlkTabs("");   // pre-load the shared sheet's tabs so the dropdown is ready immediately
    }
  });
  // Explicit connect — only fires on button click; picking a tab in the dropdown never submits.
  const connectBlk = () => run("blk", async () => {
    if (!blkConn.tab.trim()) return;
    const r = await api.setClientBlocklist(client, blkConn.sheet, blkConn.tab);
    setBlkPreview(r);
    if (r.ok) { setBlkSaved(blkConn.tab); toast(`Connected — ${r.count.toLocaleString()} domains${r.emails ? ` + ${r.emails} emails` : ""} from "${blkConn.tab}"`, "success"); }
    else toast(r.error || "Couldn't connect to that tab", "error");
  });
  const disconnectBlk = () => run("blk", async () => {
    await api.setClientBlocklist(client, "", "");
    setBlkConn({ sheet: "", tab: "" }); setBlkSaved(""); setBlkPreview(null); setBlkTabs(null); setBlkTabsErr("");
    loadBlkTabs("");
    toast("Block-list sheet disconnected", "info");
  });
  const addDnc = () => run("dnc", async () => {
    if (!dncInput.trim()) return;
    const d = await api.addDnc(client, splitList(dncInput)); setDnc(d); setDncInput("");
    toast(`DNC updated — ${d.emails.length} emails · ${d.domains.length} domains`, "success");
  });
  const clearDnc = () => run("dnc", async () => {
    if (!window.confirm(`Clear the entire DNC list for ${client}?`)) return;
    setDnc(await api.clearDnc(client));
    toast("DNC list cleared", "success");
  });
  const [health, setHealth] = useState(null);
  const [waking, setWaking] = useState(false);
  const [tam, setTam] = useState(null);
  const [busy, setBusy] = useState("");
  const [job, setJob] = useState(null);
  const [tab, setTab] = useState("people");
  const [waterfallSeed, setWaterfallSeed] = useState([]);   // Companies → Waterfall handoff
  const [indWarn, setIndWarn] = useState([]);   // industry values that won't map to Blitz (live)
  const [runs, setRuns] = useState([]);
  const loadRuns = () => api.listJobs().then((r) => setRuns(r.jobs || [])).catch(() => {});
  const [presets, setPresets] = useState([]);
  const [presetName, setPresetName] = useState("");
  const [selectedPreset, setSelectedPreset] = useState("");
  const [presetHint, setPresetHint] = useState("");
  const [resolvedUrls, setResolvedUrls] = useState([]);
  const [suggestions, setSuggestions] = useState([]);   // likely brand matches to confirm (name matches core, website differs)
  const [confirmedSug, setConfirmedSug] = useState([]); // domains the user EXPLICITLY confirmed in the review modal (opt-in — nothing used until ticked)
  const [sugModalOpen, setSugModalOpen] = useState(false);
  const [modalPick, setModalPick] = useState([]);       // domains ticked inside the review modal (temp)
  const [unresolved, setUnresolved] = useState([]);
  const [resolveInfo, setResolveInfo] = useState(null);   // structured resolve summary { matched, total, byDomain, byName }
  const [blk, setBlk] = useState({ configured: false, tabs: [] });
  const [selBlk, setSelBlk] = useState([]);
  const [blkLoaded, setBlkLoaded] = useState(null);   // # domains loaded for the selected tabs (verify it works)
  useEffect(() => {
    if (!selBlk.length) { setBlkLoaded(null); return; }
    let alive = true;
    setBlkLoaded("…");
    api.blocklistPreview(selBlk).then((r) => alive && setBlkLoaded(r.count)).catch(() => alive && setBlkLoaded(null));
    return () => { alive = false; };
  }, [selBlk]);
  const [adv, setAdv] = useState(false);
  const [forcefit, setForcefit] = useState([]);
  const [spMap, setSpMap] = useState("");
  const [spFallback, setSpFallback] = useState("");
  const [enrichCompany, setEnrichCompany] = useState(true);
  const [enrichPhones, setEnrichPhones] = useState(false);
  const [skipUsed, setSkipUsed] = useState(false);
  const [enforceTenure, setEnforceTenure] = useState(false);
  const [tenureDays, setTenureDays] = useState(365);
  const [estimate, setEstimate] = useState(null);
  const previewRef = useRef(null);   // lets the top-toolbar "Preview matches" button trigger the preview below
  const [err, setErr] = useState("");

  const parseSpMap = (s) => {
    const m = {};
    (s || "").split(/\n/).forEach((line) => {
      const idx = line.search(/[=:]/);
      if (idx > 0) { const k = line.slice(0, idx).trim(); const v = line.slice(idx + 1).trim(); if (k && v) m[k] = v; }
    });
    return m;
  };

  const set = (k, v) => setF((p) => ({ ...p, [k]: v }));

  useEffect(() => {
    let cancelled = false;
    (async () => {
      // The backend (Render free tier) sleeps when idle and can take ~50s to wake — retry the
      // health check with backoff and show a "waking up" banner instead of a scary error.
      for (let i = 0; i < 10 && !cancelled; i++) {
        try {
          const h = await api.health();
          if (cancelled) return;
          setHealth(h); setWaking(false); setErr("");
          api.enums().then(setEnums).catch(() => {});
          return;
        } catch (e) {
          if (cancelled) return;
          setWaking(true);
          await new Promise((r) => setTimeout(r, 6000));
        }
      }
      if (!cancelled) { setWaking(false); setErr("Backend not reachable at " + (import.meta.env.VITE_API_BASE || "http://localhost:8000") + " — it may still be starting; refresh in a minute."); }
    })();
    api.blocklists().then(setBlk).catch(() => {});
    loadRuns();
    loadClients();
    api.listPresets().then((r) => setPresets(r.presets)).catch(() => {});
    // Re-attach the run window only to a run THIS browser started (saved in localStorage) — so a pull
    // that someone else kicked off on the shared backend doesn't pop up on your screen unprompted.
    // (Other people's runs still appear in the Pulls tab history.)
    (async () => {
      let saved = null;
      try { saved = localStorage.getItem("activeJobId"); } catch { /* private mode */ }
      if (!saved || cancelled) return;
      try {
        const m = await api.jobStatus(saved);
        if (cancelled || !m) return;
        setJob(m);
        if (["queued", "running", "cancelling"].includes(m.status)) watchJob(saved);
      } catch { /* the saved job is gone — nothing to re-attach */ }
    })();
    return () => { cancelled = true; };
  }, []);

  // Persist the filter set on every change, so a refresh restores it (see the lazy init above).
  useEffect(() => {
    try { localStorage.setItem("icp_filters", JSON.stringify(f)); } catch { /* private mode / quota */ }
  }, [f]);

  // Pulls tab: refresh the run list the moment you open it, then keep it live-updating every few
  // seconds — so the latest pull and its counts appear without a manual browser refresh.
  useEffect(() => {
    if (tab !== "pulls") return undefined;
    loadRuns();
    const t = setInterval(loadRuns, 4000);
    return () => clearInterval(t);
  }, [tab]);

  // Live industry validation — flag any include/exclude value that won't map to Blitz (never a silent
  // drop). Debounced; uses the backend's exact resolve() so aliases don't produce false warnings.
  useEffect(() => {
    const vals = [...f.industries, ...f.industries_exclude];
    if (vals.length === 0) { setIndWarn([]); return; }
    const t = setTimeout(() => {
      api.validateIndustries(vals).then((r) => setIndWarn(r.unmatched || [])).catch(() => {});
    }, 350);
    return () => clearTimeout(t);
  }, [f.industries, f.industries_exclude]);

  const countryOpts = (enums?.countries || []).map((c) => ({ value: c.code, label: `${c.name} (${c.code})` }));

  // Pre-TAM filter check: catch anything that won't reach Blitz (so the count reflects the real query).
  const _validCodes = new Set((enums?.countries || []).map((c) => c.code));
  const _badCountries = enums ? f.countries.filter((c) => !_validCodes.has((c || "").toUpperCase())) : [];
  const _badHq = enums ? f.hq_countries.filter((c) => !_validCodes.has((c || "").toUpperCase())) : [];
  const filterIssues = [
    ...(indWarn.length ? [`${indWarn.length} industry value(s) NOT recognized — won't be applied: ${indWarn.join(", ")}`] : []),
    ..._badCountries.length ? [`Invalid person country code(s): ${_badCountries.join(", ")}`] : [],
    ..._badHq.length ? [`Invalid HQ country code(s): ${_badHq.join(", ")}`] : [],
  ];

  function buildFilters() {
    return {
      person: {
        titles: f.titles, titles_exclude: f.titles_exclude, titles_exact: f.titles_exact,
        include_headline: f.include_headline,
        countries: f.countries, countries_exclude: f.countries_exclude, cities: f.cities,
        continents: f.continents, sales_regions: f.sales_regions,
        job_levels: f.job_levels, job_functions: f.job_functions,
        min_connections: num(f.min_connections),
        education: f.education, education_exclude: f.education_exclude,
      },
      company: {
        employee_ranges: f.employee_ranges,
        employee_count: { min: num(f.emp_min), max: num(f.emp_max) },
        founded_year: { min: num(f.founded_min), max: num(f.founded_max) },
        industries: f.industries, industries_exclude: f.industries_exclude,
        keywords: f.keywords, keywords_exclude: f.keywords_exclude,
        names: f.names, names_exclude: f.names_exclude,
        types: f.company_types, types_exclude: f.company_types_exclude,
        web_traffic_tier: f.web_traffic_tier, min_followers: num(f.min_followers),
        revenue: { min: num(f.revenue_min), max: num(f.revenue_max) },
        web_traffic: { min: num(f.traffic_min), max: num(f.traffic_max) },
        ad_spend: { min: num(f.adspend_min), max: num(f.adspend_max) },
        naics_codes: f.naics, naics_exclude: f.naics_exclude,
        sic_codes: f.sic, sic_exclude: f.sic_exclude,
        funding_types: f.funding_types, funding_types_exclude: f.funding_types_exclude,
        total_funding: { min: num(f.funding_min), max: num(f.funding_max) },
        last_funding_year: { min: num(f.funding_year_min), max: num(f.funding_year_max) },
        lead_investors: f.lead_investors, lead_investors_exclude: f.lead_investors_exclude,
        // Domain/company mode ONLY when the domain or company-URL boxes are actually populated.
        // Resolved companies live in React state and used to attach to EVERY run even after the box
        // was cleared — silently turning a title search into a whole-company staff pull. Gate on
        // active input so a leftover resolve can't hijack a titles+countries search.
        linkedin_urls: (f.domains.length || f.company_urls.length)
          ? [...resolvedUrls, ...acceptedSug.map((s) => s.company_linkedin_url), ...f.company_urls]
          : [],
        hq_countries: f.hq_countries, hq_states: f.hq_states, hq_cities: f.hq_cities,
        hq_sales_regions: f.hq_sales_regions, hq_continents: f.hq_continents,
      },
      only_current_role: f.only_current_role,
    };
  }

  async function run(label, fn) {
    setErr(""); setBusy(label);
    try { return await fn(); }
    catch (e) { const m = cleanErr(e); setErr(m); toast(m, "error"); }
    finally { setBusy(""); }
  }

  const checkTam = () => run("tam", async () => {
    // Company/website mode: pasted domains only apply AFTER they're resolved. Without resolving, the
    // count silently ignores them and shows the title-only number (a confusingly large total). Warn.
    if (f.domains.length > 0 && (resolvedUrls.length + acceptedSug.length) === 0) {
      toast("Resolve your website domains first (Resolve domains → companies) — until then the count ignores them.", "info");
    }
    setTam(await api.count(buildFilters()));
  });

  const resolveDomains = () => run("domains", async () => {
    const r = await api.resolveDomains(f.domains);
    setResolvedUrls(r.company_linkedin_urls);
    setSuggestions(r.suggestions || []);
    setConfirmedSug([]);                      // opt-in: nothing from the "to review" bucket is used until confirmed
    setUnresolved(r.unresolved || []);
    const m = r.by_method || {};
    // Structured summary shown in a box under the field — not a plain error line.
    setResolveInfo({ matched: r.matched, total: r.total, byDomain: m.domain_to_linkedin || 0, byName: m.name_search || 0 });
  });
  const acceptedSug = suggestions.filter((s) => confirmedSug.includes(s.domain));

  // Poll a job's status into the run window. Reused by startPull AND by the on-load re-attach
  // (below) so the window survives a browser refresh — the run lives on the server, not the tab.
  const watchJob = (job_id) => {
    const poll = setInterval(async () => {
      try {
        const m = await api.jobStatus(job_id);
        setJob(m);
        if (["done", "error", "cancelled"].includes(m.status)) {
          clearInterval(poll); loadRuns();
          const sendable = m.counts?.Sendable ?? 0;
          if (m.status === "done") toast(`Pull complete — ${sendable.toLocaleString()} sendable. Download the workbook to keep a copy.`, "success");
          else if (m.status === "error") toast(`Pull errored: ${m.error || "see run card"}`, "error");
          else toast("Pull cancelled — delivered leads were kept.", "info");
        }
      } catch { /* transient (e.g. cold start) — keep polling */ }
    }, 3000);
  };

  // goalOverride lets "Extract full pool" run with the goal maxed (50000) so the pull never early-stops
  // at a sendable target — it fetches until Blitz's matching pool is exhausted (stop_reason=pool_exhausted).
  const startPull = (goalOverride) => run("pull", async () => {
    const g = Math.min(50000, Math.max(1, Number(goalOverride ?? goal) || 0));
    // Social proof + force-fit are optional — when empty, the Social Proof column is just blank.
    const { job_id } = await api.startJob({
      filters: buildFilters(), goal: g, campaign_name: campaign,
      max_per_company: Number(maxPerCompany) || 0,
      client, client_blocklists: selBlk, enrich_colleagues: true,
      reveal_emails: true, enrich_company: enrichCompany,   // always on — verified email is the core deliverable
      forcefit_industries: forcefit, social_proof_map: parseSpMap(spMap), social_proof_fallback: spFallback,
      enrich_phones: enrichPhones, enforce_tenure: enforceTenure, tenure_max_days: Number(tenureDays) || 365,
      skip_used: skipUsed,
    });
    try { localStorage.setItem("activeJobId", job_id); } catch { /* private mode */ }
    setJob({ id: job_id, status: "queued" });
    watchJob(job_id);
    toast(goalOverride ? "Full-pool extraction started — runs until every match is pulled 🚀"
                       : `Pull started — ${g.toLocaleString()} leads · runs on the server`, "success");
  });

  const stopPull = () => run("stop", async () => {
    if (!job?.id) return;
    await api.cancelJob(job.id);
    setJob((j) => ({ ...j, status: "cancelling" }));   // reflect immediately; poll confirms "cancelled"
  });

  const savePreset = () => run("preset", async () => {
    if (!presetName.trim()) { setPresetHint("Type a name in the box above, then Save."); return; }
    await api.savePreset(presetName, buildFilters());
    setPresets((await api.listPresets()).presets);
    setPresetHint("");
    toast(`Preset "${presetName}" saved`, "success");
  });

  const loadPreset = (name) => run("preset", async () => {
    if (!name) return;
    const p = await api.getPreset(name);
    const pc = p.company, pp = p.person;
    const s = (x) => x == null ? "" : String(x);
    setF({
      ...empty,
      titles: pp.titles || [], titles_exclude: pp.titles_exclude || [], titles_exact: !!pp.titles_exact,
      include_headline: !!pp.include_headline, countries: pp.countries || [],
      countries_exclude: pp.countries_exclude || [], cities: pp.cities || [],
      continents: pp.continents || [], sales_regions: pp.sales_regions || [],
      min_connections: s(pp.min_connections), job_levels: pp.job_levels || [], job_functions: pp.job_functions || [],
      industries: pc.industries || [], industries_exclude: pc.industries_exclude || [],
      keywords: pc.keywords || [], keywords_exclude: pc.keywords_exclude || [],
      names: pc.names || [], names_exclude: pc.names_exclude || [],
      employee_ranges: pc.employee_ranges || [], company_types: pc.types || [],
      company_types_exclude: pc.types_exclude || [],
      emp_min: s(pc.employee_count?.min), emp_max: s(pc.employee_count?.max),
      founded_min: s(pc.founded_year?.min), founded_max: s(pc.founded_year?.max),
      min_followers: s(pc.min_followers), web_traffic_tier: pc.web_traffic_tier || "",
      hq_countries: pc.hq_countries || [], hq_states: pc.hq_states || [], hq_cities: pc.hq_cities || [],
      hq_sales_regions: pc.hq_sales_regions || [], hq_continents: pc.hq_continents || [],
      education: pp.education || [], education_exclude: pp.education_exclude || [],
      revenue_min: s(pc.revenue?.min), revenue_max: s(pc.revenue?.max),
      traffic_min: s(pc.web_traffic?.min), traffic_max: s(pc.web_traffic?.max),
      adspend_min: s(pc.ad_spend?.min), adspend_max: s(pc.ad_spend?.max),
      naics: pc.naics_codes || [], naics_exclude: pc.naics_exclude || [],
      sic: pc.sic_codes || [], sic_exclude: pc.sic_exclude || [],
      funding_types: pc.funding_types || [], funding_types_exclude: pc.funding_types_exclude || [],
      funding_min: s(pc.total_funding?.min), funding_max: s(pc.total_funding?.max),
      funding_year_min: s(pc.last_funding_year?.min), funding_year_max: s(pc.last_funding_year?.max),
      lead_investors: pc.lead_investors || [], lead_investors_exclude: pc.lead_investors_exclude || [],
      only_current_role: p.only_current_role,
    });
    setSelectedPreset(name);
    toast(`Preset "${name}" loaded`, "success");
  });

  const deletePreset = (name) => run("preset", async () => {
    if (!name) { setPresetHint("↑ Pick a preset from the list first, then delete."); return; }
    if (!window.confirm(`Delete preset "${name}"? This can't be undone.`)) return;
    await api.deletePreset(name);
    setPresets((await api.listPresets()).presets);
    if (selectedPreset === name) setSelectedPreset("");
    toast(`Preset "${name}" deleted`, "success");
  });

  const Chips = ({ options, sel, onT }) => (
    <div className="chips">{(options || []).map((o) => (
      <button key={o} className={sel.includes(o) ? "chip on" : "chip"} onClick={() => onT(o)}>{o}</button>
    ))}</div>
  );
  const numF = (k, ph) => (
    <input type="number" className="num" placeholder={ph} value={f[k]} onChange={(e) => set(k, e.target.value)} />
  );

  return (
    <div className="app">
      <Toaster />
      <header>
        <div className="brand">⚡ ICP Prospector <span>Sales Boutique</span></div>
        <div className="topfields">
          <span className="clientwrap">
            <select className="clientsel" value={client} title="Active client — DNC + used-lead memory are tracked per client"
              onChange={(e) => { const v = e.target.value; setClientHint(""); if (v === "__manage") { setNewClientName(""); setEditClient(null); setManageOpen(true); } else setClient(v); }}>
              <option value="">No client</option>
              {clients.map((c) => <option key={c} value={c}>{c}</option>)}
              {client && !clients.includes(client) && <option value={client}>{client}</option>}
              <option disabled>──────────</option>
              <option value="__manage">⚙ Manage clients…</option>
            </select>
            <button className="ghost sm" onClick={openDnc} title="Manage this client's do-not-contact list">🚫 DNC</button>
            {clientHint && <div className="field-hint">{clientHint}</div>}
          </span>
          <input placeholder="Campaign name" value={campaign} onChange={(e) => setCampaign(e.target.value)} />
          <CreditsBadge />
          {user?.role === "admin" && (
            <button className="ghost sm" onClick={onOpenAdmin} title="Manage user accounts">👤 Admin</button>
          )}
          <button className="ghost sm" onClick={onLogout} title={`Log out (${user?.username})`}>Log out</button>
        </div>
      </header>

      <nav className="tabbar">
        {TABS.map((t) => {
          const running = t.id === "pulls" && (["queued", "running", "cancelling"].includes(job?.status)
            || runs.some((r) => ["queued", "running", "cancelling"].includes(r.status)));
          return (
            <button key={t.id} className={"tab" + (tab === t.id ? " on" : "")} onClick={() => setTab(t.id)}>
              {t.label}{running && <span className="runningdot" title="a pull is running" />}
            </button>
          );
        })}
      </nav>

      <div className="body">
        {tab === "people" && <aside className="filters">
          <div className="presetbar">
            <label className="presetlbl">Saved ICP presets</label>
            <div className="presetrow">
              <select value={selectedPreset} onChange={(e) => { setSelectedPreset(e.target.value); setPresetHint(""); }}>
                <option value="">— Load a preset —</option>
                {presets.map((p) => <option key={p} value={p}>{p}</option>)}
              </select>
              <button className="ghost sm" disabled={busy || !selectedPreset} onClick={() => loadPreset(selectedPreset)}>Load</button>
            </div>
            <div className="presetrow">
              <input placeholder="Name this ICP, e.g. Client A CMOs" value={presetName} onChange={(e) => { setPresetName(e.target.value); setPresetHint(""); }} />
              <button className="ghost sm" disabled={busy} onClick={savePreset}>Save</button>
            </div>
            <button type="button" className="preset-link" disabled={busy} onClick={() => deletePreset(selectedPreset)}>
              {selectedPreset ? `Delete “${selectedPreset}”` : "Delete selected preset"}
            </button>
            {presetHint && <div className="preset-hint">{presetHint}</div>}
          </div>

          <div className="grouphdr grouphdr-row">Person filters
            <button type="button" className="clear-link" onClick={() => { setF(empty); setTam(null); setEstimate(null); setResolvedUrls([]); setSuggestions([]); setConfirmedSug([]); setUnresolved([]); setSelectedPreset(""); }}>Clear all</button>
          </div>
          <Sec title="Job titles" open={true}>
            <label>Include titles</label>
            <MultiSelect options={[]} value={f.titles} onChange={(v) => set("titles", v)} placeholder="Type or paste a list — commas, or one per line" />
            <label>Exclude titles</label>
            <MultiSelect options={[]} value={f.titles_exclude} onChange={(v) => set("titles_exclude", v)} placeholder="Titles to exclude" />
            <label className="check"><input type="checkbox" checked={f.titles_exact} onChange={(e) => set("titles_exact", e.target.checked)} /> Exact title match <span className="hint">(wraps in [brackets])</span></label>
            <label className="check"><input type="checkbox" checked={f.include_headline} onChange={(e) => set("include_headline", e.target.checked)} /> Also search LinkedIn headline</label>
            <label className="check"><input type="checkbox" checked={f.only_current_role} onChange={(e) => set("only_current_role", e.target.checked)} /> Only current role <span className="hint">drops a match based on a past, not current, title</span></label>
            <div className="hint">Checked per-lead at Preview / Pull — Blitz can't filter this server-side, so <b>TAM won't change</b>. Use <b>📐 Title-match</b> to estimate how many are current-role.</div>
          </Sec>

          <Sec title="Seniority &amp; function">
            <label>Seniority</label>
            <Chips options={enums?.job_levels} sel={f.job_levels} onT={(o) => set("job_levels", toggle(f.job_levels, o))} />
            <label>Function</label>
            <Chips options={enums?.job_functions} sel={f.job_functions} onT={(o) => set("job_functions", toggle(f.job_functions, o))} />
          </Sec>

          <Sec title="Person location">
            <label>Countries</label>
            <MultiSelect options={countryOpts} value={f.countries} onChange={(v) => set("countries", v)} placeholder="Search country…" />
            <label>Countries — exclude</label>
            <MultiSelect options={countryOpts} value={f.countries_exclude} onChange={(v) => set("countries_exclude", v)} placeholder="Exclude country…" />
            <label>Cities</label>
            <MultiSelect options={[]} value={f.cities} onChange={(v) => set("cities", v)} placeholder="Amsterdam…" />
            <label>Continents</label>
            <Chips options={enums?.continents} sel={f.continents} onT={(o) => set("continents", toggle(f.continents, o))} />
            <label>Sales regions</label>
            <Chips options={enums?.sales_regions} sel={f.sales_regions} onT={(o) => set("sales_regions", toggle(f.sales_regions, o))} />
            <label>Min LinkedIn connections</label>{numF("min_connections", "e.g. 500")}
          </Sec>

          <Sec title="Education">
            <label>Education — include <span className="hint">school / degree phrases, e.g. “Stanford”, “MBA”</span></label>
            <MultiSelect options={[]} value={f.education} onChange={(v) => set("education", v)} placeholder="Stanford, MIT, MBA…" />
            <label>Education — exclude</label>
            <MultiSelect options={[]} value={f.education_exclude} onChange={(v) => set("education_exclude", v)} placeholder="Bootcamp…" />
            <div className="hint">Tokens in a phrase must co-occur in one entry (e.g. “Stanford 2025” = Stanford in 2025). Order doesn’t matter.</div>
          </Sec>

          <div className="grouphdr">Company filters</div>
          <Sec title="Company size">
            <label>LinkedIn size bracket <span className="hint">how Blitz groups size — matches Blitz Prospector</span></label>
            <Chips options={enums?.employee_ranges} sel={f.employee_ranges} onT={(o) => set("employee_ranges", toggle(f.employee_ranges, o))} />
            <label>Exact headcount <span className="hint">stricter — filters on actual employee count</span></label>
            <div className="row">{numF("emp_min", "min e.g. 10")}{numF("emp_max", "max e.g. 200")}</div>
            {f.employee_ranges.length > 0 && (f.emp_min || f.emp_max) && (
              <div className="warn">⚠ Using both narrows to companies in these brackets <b>and</b> with headcount {f.emp_min || "?"}–{f.emp_max || "?"} — fewer than either alone. Use just one to match a simple size window.</div>
            )}
          </Sec>

          <Sec title="Industry">
            <label>Include industries <span className="hint">{enums ? enums.industries.length : "…"} options</span></label>
            <MultiSelect options={enums?.industries || []} value={f.industries} onChange={(v) => set("industries", v)} placeholder="Search / paste industries…" />
            <label>Exclude industries</label>
            <MultiSelect options={enums?.industries || []} value={f.industries_exclude} onChange={(v) => set("industries_exclude", v)} placeholder="Exclude industry…" />
            {indWarn.length > 0 && (
              <div className="warn">{indWarn.length} not in Blitz's list yet: {indWarn.join(", ")}. Pick the closest match from the dropdown so it filters correctly.</div>
            )}
            {indWarn.length === 0 && (f.industries.length + f.industries_exclude.length) > 0 && (
              <div className="okmsg">✓ all {f.industries.length + f.industries_exclude.length} industr{(f.industries.length + f.industries_exclude.length) === 1 ? "y" : "ies"} map to Blitz.</div>
            )}
            <div className="hint">Pick from the list so each maps to Blitz exactly.</div>
          </Sec>

          <Sec title="Company details">
            <label>Keywords</label>
            <MultiSelect options={[]} value={f.keywords} onChange={(v) => set("keywords", v)} placeholder="fintech, payments…" />
            <label>Keywords — exclude</label>
            <MultiSelect options={[]} value={f.keywords_exclude} onChange={(v) => set("keywords_exclude", v)} placeholder="crypto, gambling…" />
            <label>Company name — include</label>
            <MultiSelect options={[]} value={f.names} onChange={(v) => set("names", v)} placeholder="Acme…" />
            <label>Company name — exclude</label>
            <MultiSelect options={[]} value={f.names_exclude} onChange={(v) => set("names_exclude", v)} placeholder="…" />
            <label>Company type</label>
            <Chips options={enums?.company_types} sel={f.company_types} onT={(o) => set("company_types", toggle(f.company_types, o))} />
            <label>Company type — exclude</label>
            <Chips options={enums?.company_types} sel={f.company_types_exclude} onT={(o) => set("company_types_exclude", toggle(f.company_types_exclude, o))} />
            <label>Founded year</label>
            <div className="row">{numF("founded_min", "from")}{numF("founded_max", "to")}</div>
            <label>Min company LinkedIn followers</label>{numF("min_followers", "e.g. 1000")}
          </Sec>

          <Sec title="Revenue, funding &amp; spend">
            <label>Annual revenue ($) <span className="hint">min / max</span></label>
            <div className="row">{numF("revenue_min", "min e.g. 1000000")}{numF("revenue_max", "max")}</div>
            <label>Total funding raised ($)</label>
            <div className="row">{numF("funding_min", "min")}{numF("funding_max", "max")}</div>
            <label>Funding stage <span className="hint">last round type</span></label>
            <MultiSelect options={enums?.funding_types || []} value={f.funding_types} onChange={(v) => set("funding_types", v)} placeholder="Seed, Series A, Series B…" />
            <label>Funding stage — exclude</label>
            <MultiSelect options={enums?.funding_types || []} value={f.funding_types_exclude} onChange={(v) => set("funding_types_exclude", v)} placeholder="Exclude a stage…" />
            <label>Last funding year</label>
            <div className="row">{numF("funding_year_min", "from e.g. 2020")}{numF("funding_year_max", "to")}</div>
            <label>Lead investors — include</label>
            <MultiSelect options={[]} value={f.lead_investors} onChange={(v) => set("lead_investors", v)} placeholder="Sequoia, a16z…" />
            <label>Lead investors — exclude</label>
            <MultiSelect options={[]} value={f.lead_investors_exclude} onChange={(v) => set("lead_investors_exclude", v)} placeholder="…" />
            <label>Estimated ad spend ($/mo)</label>
            <div className="row">{numF("adspend_min", "min")}{numF("adspend_max", "max")}</div>
          </Sec>

          <Sec title="Traffic &amp; industry codes">
            <label>Estimated web traffic (visits/mo) <span className="hint">exact min / max</span></label>
            <div className="row">{numF("traffic_min", "min e.g. 50000")}{numF("traffic_max", "max")}</div>
            <label>Web traffic tier <span className="hint">preset — used if min/max above are blank</span></label>
            <select value={f.web_traffic_tier} onChange={(e) => set("web_traffic_tier", e.target.value)}>
              <option value="">Any</option>
              <option value="low">Low (under 50k/mo)</option>
              <option value="medium">Medium (50k–500k/mo)</option>
              <option value="high">High (over 500k/mo)</option>
            </select>
            <label>NAICS codes — include <span className="hint">e.g. 541511</span></label>
            <MultiSelect options={[]} value={f.naics} onChange={(v) => set("naics", v)} placeholder="541511, 511210…" />
            <label>NAICS codes — exclude</label>
            <MultiSelect options={[]} value={f.naics_exclude} onChange={(v) => set("naics_exclude", v)} placeholder="…" />
            <label>SIC codes — include <span className="hint">e.g. 7372</span></label>
            <MultiSelect options={[]} value={f.sic} onChange={(v) => set("sic", v)} placeholder="7372, 7389…" />
            <label>SIC codes — exclude</label>
            <MultiSelect options={[]} value={f.sic_exclude} onChange={(v) => set("sic_exclude", v)} placeholder="…" />
          </Sec>

          <Sec title="Company website / URLs">
            <label>Company website URLs {f.domains.length > 0 && <span className="pf">{f.domains.length} pasted</span>}{(resolvedUrls.length + acceptedSug.length) > 0 && <span className="pf">{resolvedUrls.length + acceptedSug.length} resolved</span>}</label>
            <MultiSelect options={[]} value={f.domains} onChange={(v) => { set("domains", v); setResolvedUrls([]); setSuggestions([]); setConfirmedSug([]); setUnresolved([]); setResolveInfo(null); }} placeholder="Paste domains — acme.com, foo.io …" />
            <button className="ghost sm" style={{ marginTop: 8 }} disabled={busy || !f.domains.length} onClick={resolveDomains}>{busy === "domains" ? "Resolving…" : "Resolve domains → companies"}</button>
            {resolveInfo && (() => {
              const noDirect = suggestions.length + unresolved.length;
              return (
              <div className="resbox">
                <div className="resbox-hd">Matched <b>{resolveInfo.matched + acceptedSug.length}</b> of {resolveInfo.total} companies
                  {(noDirect - acceptedSug.length) > 0 && <> — {noDirect - acceptedSug.length} found no direct page{(suggestions.length - acceptedSug.length) > 0 ? ` (${suggestions.length - acceptedSug.length} to confirm)` : ""}</>}
                </div>
                <div className="resbox-sub">{resolveInfo.byDomain} by domain · {resolveInfo.byName} by website match{acceptedSug.length > 0 ? ` · ${acceptedSug.length} confirmed` : ""}</div>
                {suggestions.length > 0 && (
                  <button className="primary resbox-btn" onClick={() => { setModalPick(confirmedSug.slice()); setSugModalOpen(true); }}>
                    Review {suggestions.length} suggested match{suggestions.length === 1 ? "" : "es"} →
                  </button>
                )}
                {noDirect > 0 && (
                  <div className="resbox-list">
                    {suggestions.map((s) => {
                      const done = confirmedSug.includes(s.domain);
                      return (
                        <div key={s.domain} className="resitem">
                          <span className="reslabel">{s.domain}</span>
                          <span className={done ? "restag added" : "restag review"}>{done ? "✓ added" : "✓ match found — review"}</span>
                        </div>
                      );
                    })}
                    {unresolved.map((d) => (
                      <div key={d} className="resitem"><span className="reslabel">{d}</span></div>
                    ))}
                  </div>
                )}
                {unresolved.length > 0 && (
                  <div className="rowactions" style={{ marginTop: 8 }}>
                    <button className="ghost sm" onClick={() => { navigator.clipboard?.writeText(unresolved.join("\n")); toast(`Copied ${unresolved.length} domain${unresolved.length === 1 ? "" : "s"}`, "success"); }}>Copy {unresolved.length} with no match</button>
                    <button className="ghost sm" onClick={() => {
                      const csv = "﻿domain\n" + unresolved.map((d) => `"${String(d).replace(/"/g, '""')}"`).join("\n");
                      const url = URL.createObjectURL(new Blob([csv], { type: "text/csv" }));
                      const a = document.createElement("a"); a.href = url; a.download = "unresolved-domains.csv"; document.body.appendChild(a); a.click();
                      setTimeout(() => { a.remove(); URL.revokeObjectURL(url); }, 1500); toast("Downloaded unresolved-domains.csv", "success");
                    }}>Download CSV</button>
                  </div>
                )}
              </div>
              );
            })()}
            <label>Company LinkedIn URLs (direct) {f.company_urls.length > 0 && <span className="pf">{f.company_urls.length} added</span>}</label>
            <MultiSelect options={[]} value={f.company_urls} onChange={(v) => set("company_urls", v)} placeholder="Paste LinkedIn company URLs — one per line…" />
          </Sec>

          <Sec title="Company HQ location">
            <label>HQ countries</label>
            <MultiSelect options={countryOpts} value={f.hq_countries} onChange={(v) => set("hq_countries", v)} placeholder="HQ country…" />
            <label>HQ states / provinces</label>
            <MultiSelect options={[]} value={f.hq_states} onChange={(v) => set("hq_states", v)} placeholder="California, Ontario…" />
            <label>HQ cities</label>
            <MultiSelect options={[]} value={f.hq_cities} onChange={(v) => set("hq_cities", v)} placeholder="Amsterdam…" />
            <label>HQ sales regions</label>
            <Chips options={enums?.sales_regions} sel={f.hq_sales_regions} onT={(o) => set("hq_sales_regions", toggle(f.hq_sales_regions, o))} />
            <label>HQ continents</label>
            <Chips options={enums?.continents} sel={f.hq_continents} onT={(o) => set("hq_continents", toggle(f.hq_continents, o))} />
          </Sec>

          <div className="grouphdr">Campaign &amp; delivery</div>
          <Sec title="Enrichment &amp; tenure">
            <label className="check"><input type="checkbox" checked readOnly disabled /> Enrich verified emails <span className="hint">always on — the core deliverable (Blitz reveal + verify)</span></label>
            <label className="check"><input type="checkbox" checked={enrichCompany} onChange={(e) => setEnrichCompany(e.target.checked)} /> Add industry + exact company size <span className="hint">~1 credit per unique company, cached</span></label>
            <label className="check"><input type="checkbox" checked={enrichPhones} onChange={(e) => setEnrichPhones(e.target.checked)} /> Enrich phone numbers <span className="hint">US-only, ~5 credits</span></label>
            <label className="check"><input type="checkbox" checked={skipUsed} onChange={(e) => setSkipUsed(e.target.checked)} /> Skip leads already used for this client</label>
            <div className="hint">Unchecked: previously used leads are still exported but tagged in the <code>used_in</code> column with the campaign they were used in.</div>
            <label className="check"><input type="checkbox" checked={enforceTenure} onChange={(e) => setEnforceTenure(e.target.checked)} /> New in role <span className="hint">only include leads who started their CURRENT role within the last N days — Blitz has no server-side filter for this, so it's checked here per-lead; leads with no start date on file go to a “Needs Tenure Confirmation” tab instead of being dropped</span></label>
            {enforceTenure && (
              <input type="number" className="num" min={1} max={3650} value={tenureDays} onChange={(e) => setTenureDays(e.target.value)} placeholder="days in role, e.g. 365 = last year" />
            )}
          </Sec>
          <Sec title="🎯 Campaign &amp; enrichment" open={true}>
            <label>Force-fit industries <span className="hint">optional — your own labels; empty ⇒ everything “Fallback”</span></label>
            <MultiSelect options={[]} value={forcefit} onChange={setForcefit} placeholder="Type a category e.g. SaaS, then Enter" />
            <label>Social proof per industry <span className="hint">optional — Label = proof, one per line</span></label>
            <textarea rows={3} placeholder={"Advertising Services = we helped Nike lift replies 3x\nMarketing Services = we scaled ACME to 40% more meetings"} value={spMap} onChange={(e) => setSpMap(e.target.value)} />
            <label>Social proof fallback <span className="hint">optional — only used to personalize the message line; leave blank to skip</span></label>
            <input placeholder="optional — used when a lead's industry has no specific proof" value={spFallback} onChange={(e) => setSpFallback(e.target.value)} />
          </Sec>

          <Sec title="🚫 Blocklist" note={selBlk.length > 0 ? `${selBlk.length} selected` : ""}>
            {!blk.configured && <div className="muted">Add the Google service account (and share the blocklist sheet with it) to load client blocklist tabs.</div>}
            {blk.configured && blk.tabs.length === 0 && <div className="muted">No client tabs found in the blocklist sheet.</div>}
            <div className="chips">{blk.tabs.map((t) => (
              <button key={t} className={selBlk.includes(t) ? "chip on" : "chip"} onClick={() => setSelBlk(toggle(selBlk, t))}>{t}</button>
            ))}</div>
            {blkLoaded != null && (
              <div className="okmsg">✓ {blkLoaded === "…" ? "loading…" : `${Number(blkLoaded).toLocaleString()} blocked domain${blkLoaded === 1 ? "" : "s"} loaded`} from {selBlk.length} tab{selBlk.length === 1 ? "" : "s"} — companies matching these are dropped in the pull.</div>
            )}
            {blk.tabs.length > 0 && <div className="muted">Matched by company domain (exact) and dropped before spending credits.</div>}
            {blk.tabs.length > 0 && <div className="hint">Applied per-lead at Preview / Pull — Blitz can't exclude companies server-side, so <b>TAM won't change</b>. Blocked ones show in Preview (“N blocked”) and the <b>Dropped: blocklist</b> tile.</div>}
          </Sec>
        </aside>}

        {(tab === "people" || tab === "pulls") && (
        <main className={tab === "people" ? "" : "full"}>
          {tab === "people" && (<>
          {filterIssues.length > 0 && (
            <div className="card">
              <div className="jobhdr">🔎 Filter check <span className="hint">review before Check TAM so the count reflects every filter</span></div>
              {filterIssues.map((s, i) => <div key={i} className="warn">⚠ {s}. Fix it (pick from the list) before checking the count.</div>)}
            </div>
          )}
          {filterIssues.length === 0 && (f.industries.length + f.countries.length + f.hq_countries.length) > 0 && (
            <div className="okmsg" style={{ marginBottom: 12 }}>✓ Filters validated — every enum-bound filter maps to Blitz.</div>
          )}
          {/* Row 1 — size/sample checks, fixed order, never wraps (scrolls if ever too narrow) */}
          <div className="actionrow">
            <button className="primary" disabled={busy} title="Reads the total audience size — costs 1 credit" onClick={checkTam}>{busy === "tam" ? "Checking…" : "📊 Check TAM (audience size)"}</button>
            <button className="ghost sm" disabled={busy} title="Samples up to 50 real matches to estimate how many hold the title NOW vs. only in a past role — up to ~50 credits" onClick={() => run("est", async () => setEstimate({ type: "title", ...(await api.estimateTitleMatch(buildFilters())) }))}>📐 Title-match</button>
            <button className="ghost sm" disabled={busy} title="Samples up to 50 real matches to estimate how many are actually new in role — up to ~50 credits" onClick={() => run("est", async () => setEstimate({ type: "tenure", ...(await api.estimateTenure(buildFilters(), Number(tenureDays) || 365)) }))}>🗓 Tenure</button>
            <button className="primary" disabled={busy} title="Sample & enrich a live preview (1 credit per enrich)" onClick={() => previewRef.current && previewRef.current.preview()}>🔎 Preview matches</button>
            {filterIssues.length > 0 && <span className="hint" style={{ color: "var(--amber)" }}>⚠ {filterIssues.length} filter issue(s) below</span>}
          </div>
          {/* Always-visible TAM readout right under the button — so the count never hides below the run summary */}
          {tam && <div className="tamline">TAM: <b>{tam.total_results.toLocaleString()}</b> <span className="hint">people match your filters</span></div>}
          {/* Row 2 — the costly pull action, right-aligned, on its own fixed row */}
          <div className="actionrow pullrow">
            <span className="step">Step 2 · pull</span>
            <div className="goal"><label>Leads</label><input type="number" min={1} max={50000} value={goal} onChange={(e) => setGoal(e.target.value)} /></div>
            <div className="goal"><label title="Max leads to keep per company. 0 = unlimited (recommended for volume).">Max/co</label><input type="number" min={0} max={9999} value={maxPerCompany} onChange={(e) => setMaxPerCompany(e.target.value)} placeholder="∞" /></div>
            <button className="run" disabled={busy}
              onClick={() => startPull()}>{busy === "pull" ? "Starting…" : "🚀 Run pull"}</button>
            <button className="run maxpool" disabled={busy}
              title="Pull EVERY matching person — ignores the Leads target and runs until Blitz's pool is exhausted. Can take a long time and spend many credits."
              onClick={() => { if (window.confirm(`Extract the FULL matching pool${tam ? ` (~${tam.total_results.toLocaleString()} people)` : ""}?\n\nThis ignores the Leads target and pulls every match — it can take a long time and spend many credits.`)) startPull(50000); }}>
              {busy === "pull" ? "Starting…" : "⬇ Extract full pool"}</button>
            {job && ["queued", "running", "cancelling"].includes(job.status) && (
              <button className="stop" disabled={busy === "stop" || job.status === "cancelling"} onClick={stopPull}>
                {job.status === "cancelling" ? "Stopping…" : "⏹ Stop"}
              </button>
            )}
          </div>

          {waking && <div className="err" style={{ background: "#fff5e0", color: "#b8860b" }}>⏳ Connecting to the backend…</div>}
          {err && <div className="err">{err}</div>}

          {job && (
            <div className={`card jobcard ${job.status === "done" ? "done" : job.status === "error" ? "errored" : ""}`}>
              <div className="jobhdr" style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 8 }}>
                <span>Pull <code>{job.id}</code> — <b>{job.status}</b>{job.phase && ` · ${job.phase}`}</span>
                {["done", "cancelled", "error"].includes(job.status) && (
                  <button className="ghost sm" title="Dismiss this report (it stays in the Pulls tab)"
                    onClick={() => { setJob(null); try { localStorage.removeItem("activeJobId"); } catch { /* private mode */ } }}>✕ Dismiss</button>
                )}
              </div>
              <div className="jobstats">
                fetched {job.collected ?? 0} · delivered {job.delivered ?? 0}{job.goal ? ` / ${job.goal}` : ""}
                {job.summary?.["Chunks done"] != null && ` · chunk ${job.summary["Chunks done"]}`}
              </div>
              {job.status === "running" && job.goal > 0 && (
                <div className="pbar"><div className="pfill" style={{ width: Math.min(100, Math.round(((job.delivered || 0) / job.goal) * 100)) + "%" }} /></div>
              )}
              {job.status === "done" && job.goal > 0 && (job.delivered ?? 0) < job.goal && (
                (job.stop_reason || job.summary?.["stop_reason"]) === "pool_exhausted" ? (
                  <div className="okmsg">🟢 Pool exhausted — the search returned every matching person ({(job.collected ?? 0).toLocaleString()} fetched); <b>{job.delivered ?? 0}</b> were verified-sendable. Widen the filters for more.</div>
                ) : (
                  <div className="okmsg" style={{ background: "rgba(59,130,246,.1)", color: "#9dc0ff", borderColor: "rgba(59,130,246,.3)" }}>
                    ℹ Reached the fetch cap — pulled <b>{(job.collected ?? 0).toLocaleString()}</b> raw at a {job.collected ? Math.round(((job.delivered || 0) / job.collected) * 100) : 0}% verified-sendable rate, so it delivered <b>{job.delivered ?? 0}</b> of {job.goal}. Far more match these filters — raise the <b>Leads</b> target (it fetches several× to hit sendable goals) or widen filters to lift the yield.
                  </div>
                )
              )}
              {(() => {
                const ca = job.summary?.["Catch-all (unverifiable domain)"] ?? 0;
                const snd = job.summary?.["Sendable (verified email)"] ?? job.counts?.Sendable ?? 0;
                return ca >= Math.max(20, snd + 1) ? (
                  <div className="warn">⚠ <b>{ca.toLocaleString()}</b> lead(s) are at <b>catch-all domains</b> (e.g. Google) — those mail servers accept any address, so an email can't be confirmed deliverable and isn't counted as sendable (this protects your bounce rate). For sendable results, target specific companies / SMBs rather than mega-corps or broad title-only searches.</div>
                ) : null;
              })()}
              {job.error && <div className="err">{job.error}</div>}
              {job.summary && (
                <div className="funnel">
                  {[["Fetched", "Fetched (raw leads)"], ["Sendable ✉", "Sendable (verified email)"],
                    ["Catch-all", "Catch-all (unverifiable domain)"], ["Not sendable", "Not sendable"],
                    ["Dropped: suppression domain", "Dropped - suppression list domain"],
                    ["Removed: suppression email", "Removed - suppression list email"],
                    ["Dropped: used", "Dropped - already used"],
                    ["Dropped: filters", "Dropped - post-fetch filter"], ["Dropped: cap", "Dropped - per-company cap"]]
                    .map(([label, key]) => (
                      <div className={`fitem${(job.summary[key] ?? 0) === 0 ? " zero" : ""}`} key={key}><span className="fnum">{job.summary[key] ?? 0}</span><span className="flabel">{label}</span></div>
                    ))}
                </div>
              )}
              {job.counts && Object.keys(job.counts).length > 0 && (
                <table><thead><tr><th>Tab</th><th>Leads</th></tr></thead>
                  <tbody>{Object.entries(job.counts).map(([t, n]) => <tr key={t}><td>{t}</td><td>{n}</td></tr>)}</tbody></table>
              )}
              {job.location && <div className="loc">Output: {String(job.location).startsWith("http")
                ? <a href={job.location} target="_blank" rel="noreferrer">Open Google Sheet ↗</a>
                : <code>{job.location}</code>}</div>}
              {["done", "cancelled", "error"].includes(job.status) && (
                <div className="loc">
                  <button className="ghost sm" onClick={() => run("dl", () => downloadGet(`/api/jobs/${job.id}/export.xlsx`, `leads-${job.campaign || job.id.slice(0, 8)}.xlsx`))}>⬇ Download this run's workbook</button>
                  <span className="hint">keep a copy — the Google Sheet holds only the latest run</span>
                </div>
              )}
            </div>
          )}

          {estimate && (
            <div className="card">
              {estimate.type === "title" ? (
                <div className="tam">Title-match: <b>{estimate.pct_now}%</b> hold the title <b>now</b> ({estimate.now}/{estimate.sampled} sampled) → ≈ <b>{Number(estimate.extrapolated_now).toLocaleString()}</b> of {Number(estimate.total_results).toLocaleString()} current-role.</div>
              ) : (
                <div className="tam">Tenure: <b>{estimate.pct_new}%</b> new in role ({estimate.new}/{estimate.sampled}; {estimate.too_long} too-long, {estimate.unknown} unknown) → ≈ <b>{Number(estimate.extrapolated_new).toLocaleString()}</b> of {Number(estimate.total_results).toLocaleString()} new-in-role.</div>
              )}
            </div>
          )}

          {/* Full TAM card — commented out per request: the compact "TAM: N" line now sits right under
              the Check TAM button, so this fuller readout is redundant. Industry "not recognized" warnings
              still surface live in the sidebar Industry section AND the Filter-check card, so nothing is
              lost. Restore this block if the detailed audience card is wanted again.
          {tam && (
            <div className="card">
              <div className="tam"><b>{tam.total_results.toLocaleString()}</b> people match your filters <span className="hint">(your total audience — “TAM”)</span></div>
              <div className="hint" style={{ marginTop: 2 }}>Preview a sample below to check quality, or 🚀 Run pull to collect, verify emails &amp; export them.</div>
              {tam.industries_unmatched?.length > 0 && (
                <div className="warn">⚠ {tam.industries_unmatched.length} industry value(s) NOT recognized, so they were <b>NOT applied</b>: {tam.industries_unmatched.join(", ")}. Pick them from the Industry dropdown so they map to Blitz (otherwise the count is inflated).</div>
              )}
              {tam.industries_matched?.length > 0 && (
                <div className="okmsg">✓ {tam.industries_matched.length} industr{tam.industries_matched.length === 1 ? "y" : "ies"} applied to the count.</div>
              )}
            </div>
          )}
          */}

          <PeoplePreview ref={previewRef} buildFilters={buildFilters} client={client} />

          {!tam && !job && <div className="empty">Set your filters on the left, then:<br /><b>📊 Check TAM</b> = how many people match · <b>🔎 Preview matches</b> = see a live sample · <b>🚀 Run pull</b> = collect, verify &amp; export them all.</div>}
          </>)}

          {tab === "pulls" && err && <div className="err">{err}</div>}
          {tab === "pulls" && runs.length === 0 && <div className="empty">No pulls yet — run one from the <b>People</b> tab.</div>}

          {tab === "pulls" && runs.length > 0 && (
            <div className="card">
              <div className="jobhdr">Recent runs <span className="hint">latest {runs.length}</span></div>
              <table>
                <thead><tr><th>When</th><th>Campaign</th><th>Status</th><th>Sendable</th><th>Not sendable</th><th>Goal</th><th>Sheet</th><th>Actions</th></tr></thead>
                <tbody>
                  {runs.map((r) => {
                    const c = r.counts || {};
                    const when = r.created_at ? new Date(r.created_at * 1000).toLocaleString() : "—";
                    const live = ["queued", "running", "cancelling"].includes(r.status);
                    const resumable = ["error", "cancelled", "paused"].includes(r.status);
                    return (
                      <tr key={r.id}>
                        <td>{when}</td>
                        <td>{r.campaign || <code>{r.id}</code>}</td>
                        <td><span className={`pill ${r.status === "done" ? "passed" : r.status === "error" ? "failed" : "manual_review"}`}>{r.status}</span></td>
                        <td>{c.Sendable || 0}</td>
                        <td>{c.Not_Sendable || 0}</td>
                        <td>{r.goal}</td>
                        <td>{String(r.location || "").startsWith("http") ? <a href={r.location} target="_blank" rel="noreferrer">open ↗</a> : "—"}</td>
                        <td className="rowactions">
                          <button className="ghost sm" title="Download this run's full workbook (survives sheet overwrites)"
                            onClick={() => run("dl-" + r.id, () => downloadGet(`/api/jobs/${r.id}/export.xlsx`, `leads-${r.campaign || r.id.slice(0, 8)}.xlsx`))}>⬇ Workbook</button>
                          {live && <button className="ghost sm" onClick={() => run("cx-" + r.id, async () => { await api.cancelJob(r.id); await loadRuns(); })}>Cancel</button>}
                          {resumable && <button className="ghost sm" onClick={() => run("rs-" + r.id, async () => { await api.resumeJob(r.id); await loadRuns(); })}>Resume</button>}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
              <p className="muted">Each run's full workbook is downloadable above (one sheet per tab), independent of the Google Sheet — which only ever holds the <b>latest</b> run. Older “open ↗” links point at the same (now overwritten) sheet.</p>
            </div>
          )}
        </main>
        )}

        {tab === "companies" && (
          <CompaniesTab enums={enums} countryOpts={countryOpts}
            onSendToWaterfall={(urls) => { setWaterfallSeed(urls); setTab("waterfall"); }} />
        )}
        {tab === "staff" && <StaffTab enums={enums} countryOpts={countryOpts} client={client} />}
        {tab === "waterfall" && <WaterfallTab seed={waterfallSeed} />}
        {tab === "lookups" && <LookupsTab />}
      </div>

      {dncOpen && (
        <div className="modal-back" onClick={() => setDncOpen(false)}>
          <div className="modal" onClick={(e) => e.stopPropagation()}>
            <div className="modal-hd">
              <b>🚫 Do-not-contact — {client}</b>
              <button className="ghost sm" onClick={() => setDncOpen(false)}>Close ✕</button>
            </div>
            <p className="muted">Hard exclusion for this client. Blocked domains are dropped before spending credits; blocked emails are removed after enrichment. Never exported.</p>

            {/* Block-list sheet connection — status card at the top */}
            {(blkSaved) ? (
              <div className="conn-card connected">
                <div className="conn-head">
                  <span className="conn-tick">✓</span>
                  <div style={{ flex: 1 }}>
                    <div className="conn-title">Connected to block-list tab “{blkSaved}”</div>
                    <div className="conn-sub">{blkPreview?.ok ? <><b>{blkPreview.count.toLocaleString()}</b> domains{blkPreview.emails ? <> + <b>{blkPreview.emails}</b> emails</> : ""} — applied automatically on every run</> : "Loading domains…"}</div>
                  </div>
                  <button className="ghost sm" onClick={disconnectBlk} disabled={busy === "blk"}>Disconnect</button>
                </div>
                {blkPreview?.sample?.length > 0 && <div className="conn-sample">First few: {blkPreview.sample.join(" · ")}</div>}
                {blkPreview && !blkPreview.ok && <div className="warn" style={{ marginTop: 6 }}>{blkPreview.error}</div>}
              </div>
            ) : (
              <div className="conn-card">
                <div className="conn-title">🔗 Connect to a block-list sheet</div>
                <div className="conn-sub">Pick the tab for this client — its domains &amp; blocked emails load automatically on every run (matches columns C–G, any format).</div>

                <label className="conn-lbl">Sheet</label>
                <div className="conn-field">
                  <input className="conn-input" value={blkConn.sheet}
                    onChange={(e) => setBlkConn({ ...blkConn, sheet: e.target.value, tab: "" })}
                    placeholder="Paste a Sheets link — or leave blank for the shared block-list sheet" style={{ flex: 1 }} />
                  <button className="ghost sm" disabled={busy === "blktabs"} onClick={() => loadBlkTabs(blkConn.sheet)}
                    title="Load the tabs in this sheet">{busy === "blktabs" ? "Loading…" : "↻ Load tabs"}</button>
                </div>

                <label className="conn-lbl">Tab</label>
                <div className="conn-field">
                  <div className="conn-select-wrap" style={{ flex: 1 }}>
                    <select className="conn-select" value={blkConn.tab} disabled={busy === "blktabs" || !(blkTabs && blkTabs.length)}
                      onChange={(e) => setBlkConn({ ...blkConn, tab: e.target.value })}>
                      <option value="">{busy === "blktabs" ? "Loading tabs…" : (blkTabs && blkTabs.length ? "Select a tab…" : "No tabs loaded")}</option>
                      {(blkTabs || []).map((t) => <option key={t} value={t}>{t}</option>)}
                    </select>
                  </div>
                  <button className="primary" disabled={busy === "blk" || !blkConn.tab.trim()} onClick={connectBlk}>
                    {busy === "blk" ? "Connecting…" : "Connect"}
                  </button>
                </div>
                {blkTabs && blkTabs.length > 0 && <div className="conn-hint">{blkTabs.length} tab{blkTabs.length === 1 ? "" : "s"} in this sheet</div>}
                {blkTabsErr && <div className="warn" style={{ marginTop: 6 }}>{blkTabsErr}</div>}
                {blkPreview && !blkPreview.ok && <div className="warn" style={{ marginTop: 6 }}>{blkPreview.error}</div>}
              </div>
            )}

            <div className="grouphdr" style={{ marginTop: 16 }}>Manually blocked <span className="hint">on top of the connected sheet</span></div>
            <textarea rows={2} value={dncInput} onChange={(e) => setDncInput(e.target.value)} placeholder="jane@acme.com, acme.com, competitor.com — comma / newline separated" />
            <div className="row" style={{ marginTop: 8 }}>
              <button className="primary" disabled={busy === "dnc" || !dncInput.trim()} onClick={addDnc}>Add</button>
              {(dnc.emails.length + dnc.domains.length) > 0 && <button className="ghost sm" onClick={clearDnc}>Clear manual list</button>}
            </div>
            <div className="dnc-cols">
              <div>
                <div className="grouphdr">Emails ({dnc.emails.length})</div>
                {dnc.emails.length === 0 ? <div className="muted">none added</div> : dnc.emails.map((e) => <div key={e} className="dnc-row">{e}</div>)}
              </div>
              <div>
                <div className="grouphdr">Domains ({dnc.domains.length})</div>
                {dnc.domains.length === 0 ? <div className="muted">none added</div> : dnc.domains.map((d) => <div key={d} className="dnc-row">{d}</div>)}
              </div>
            </div>
          </div>
        </div>
      )}

      {manageOpen && (
        <div className="modal-back" onClick={() => setManageOpen(false)}>
          <div className="modal" onClick={(e) => e.stopPropagation()}>
            <div className="modal-hd">
              <b>⚙ Manage clients</b>
              <button className="ghost sm" onClick={() => setManageOpen(false)}>Close ✕</button>
            </div>
            <p className="muted">Each client keeps its own do-not-contact list and used-lead memory. Removing a client deletes its DNC list (used-lead history is kept).</p>
            <label>Add a client</label>
            <div className="row">
              <input placeholder="e.g. Sales Boutique" value={newClientName}
                onChange={(e) => setNewClientName(e.target.value)}
                onKeyDown={(e) => { if (e.key === "Enter") addClientInline(); }} style={{ flex: 1 }} />
              <button className="primary" disabled={busy === "client" || !newClientName.trim()} onClick={addClientInline}>Add</button>
            </div>
            <div className="grouphdr" style={{ marginTop: 16 }}>Current clients ({clients.length})</div>
            {clients.length === 0 ? <div className="muted">No clients yet.</div> : (
              <div className="client-list">
                {clients.map((c) => (
                  <div key={c} className="client-row">
                    {editClient === c ? (
                      <>
                        <input value={editName} autoFocus onChange={(e) => setEditName(e.target.value)}
                          onKeyDown={(e) => { if (e.key === "Enter") renameClientFn(); if (e.key === "Escape") setEditClient(null); }} style={{ flex: 1 }} />
                        <button className="primary sm" disabled={busy === "client"} onClick={renameClientFn}>Save</button>
                        <button className="ghost sm" onClick={() => setEditClient(null)}>Cancel</button>
                      </>
                    ) : (
                      <>
                        <span className="client-id">
                          <span className="client-av">{c.trim().charAt(0).toUpperCase() || "?"}</span>
                          <span className="client-nm">{c}</span>
                          {client === c && <span className="client-active">active</span>}
                        </span>
                        <span className="row">
                          <button className="ghost sm" onClick={() => { setEditClient(c); setEditName(c); }} title="Rename">✏️ Edit</button>
                          <button className="ghost sm" disabled={busy === "client"} onClick={() => deleteClientFn(c)} title="Remove client">🗑 Remove</button>
                        </span>
                      </>
                    )}
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      )}

      {sugModalOpen && (
        <div className="modal-back" onClick={() => setSugModalOpen(false)}>
          <div className="modal modal-wide" onClick={(e) => e.stopPropagation()}>
            <div className="modal-hd">
              <b>Review suggested company matches</b>
              <button className="ghost sm" onClick={() => setSugModalOpen(false)}>Close ✕</button>
            </div>
            <p className="muted">These domains had no direct LinkedIn company page. Each row is a company whose <b>name</b> matches your domain — but its <b>website on file differs</b>, so it needs your eyes. Open the LinkedIn to confirm it's the right company, tick it, then <b>Add selected</b>. Nothing is used until you do.</p>
            <div className="sugtable-wrap">
              <table className="sugtable">
                <thead><tr>
                  <th></th><th>Your domain</th><th>Matched company</th><th>Why it matched</th><th>Website on file</th>
                  <th>Industry</th><th>Size</th><th>HQ</th><th>Check</th>
                </tr></thead>
                <tbody>
                  {suggestions.map((s) => {
                    const on = modalPick.includes(s.domain);
                    const hq = [s.hq_city, s.hq_country].filter(Boolean).join(", ");
                    const core = String(s.domain || "").split(".")[0].toLowerCase();
                    const web = String(s.website || "").toLowerCase();
                    const ev = web && core && web.includes(core)
                      ? { txt: "✓ name + website match", cls: "okmsgtext" }
                      : web ? { txt: "⚠ name matches, website differs — verify", cls: "warntext" }
                            : { txt: "name matches your domain", cls: "" };
                    return (
                      <tr key={s.domain} className={on ? "picked" : ""}>
                        <td><input type="checkbox" checked={on}
                          onChange={(e) => setModalPick(e.target.checked ? [...modalPick, s.domain] : modalPick.filter((d) => d !== s.domain))} /></td>
                        <td><b>{s.domain}</b></td>
                        <td>{s.company_name || "—"}</td>
                        <td><span className={ev.cls}>{ev.txt}</span></td>
                        <td>{s.website ? <span className={web.includes(core) ? "okmsgtext" : "warntext"}>{s.website}</span> : "—"}</td>
                        <td>{s.industry || "—"}</td>
                        <td>{s.size || (s.employees ? `${Number(s.employees).toLocaleString()} on LI` : "—")}</td>
                        <td>{hq || "—"}</td>
                        <td>{s.company_linkedin_url ? <a href={s.company_linkedin_url} target="_blank" rel="noreferrer">LinkedIn ↗</a> : "—"}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
            <div className="modal-ft">
              <span className="hint">{modalPick.length} of {suggestions.length} selected</span>
              <div className="row">
                <button className="ghost sm" onClick={() => setModalPick(suggestions.map((s) => s.domain))}>Select all</button>
                <button className="ghost sm" onClick={() => setModalPick([])}>Clear</button>
                <button className="primary" onClick={() => { setConfirmedSug(modalPick.slice()); setSugModalOpen(false); toast(`${modalPick.length} match${modalPick.length === 1 ? "" : "es"} added to the pull`, "success"); }}>Add selected</button>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
