import React, { useMemo, useRef, useState } from "react";

// Common country-name variants -> ISO-2 code (Blitz taxonomy). Applied only when the code exists in
// the field's options, so it's harmless on non-country fields (titles/industries).
const COUNTRY_ALIASES = {
  usa: "us", "u.s.": "us", "u.s.a.": "us", "u.s.a": "us", america: "us", "united states of america": "us",
  uk: "gb", "u.k.": "gb", britain: "gb", "great britain": "gb", england: "gb", "united kingdom of great britain and northern ireland": "gb",
  holland: "nl", "the netherlands": "nl", uae: "ae", "united arab emirates": "ae",
  "south korea": "kr", "north korea": "kp", "czech republic": "cz", czechia: "cz", russia: "ru",
};

// Searchable multi-select with chips. `options` = array of {value,label} or strings.
// Fields WITH options (countries, industries) are taxonomy-bound: a typed/pasted token that
// doesn't resolve to a known value is REJECTED (not added as a chip) and surfaced below — same
// as Blitz Prospector. Fields with no options (titles, keywords, cities) stay free-text.
//
// Pass `strict` EXPLICITLY on every taxonomy-bound field. The `options.length > 0` auto-detect
// below cannot tell "genuinely free-text" from "enums haven't arrived yet" — both are []. Until
// /api/enums resolved, industry/country/funding fields silently accepted whatever you typed, so
// anything entered in that first moment became a chip the loaded field would have rejected.
export default function MultiSelect({ options, value, onChange, placeholder = "Search…", max = 40, strict }) {
  const [q, setQ] = useState("");
  const [open, setOpen] = useState(false);
  const [rejected, setRejected] = useState([]);
  const boxRef = useRef(null);

  const norm = (o) => (typeof o === "string" ? { value: o, label: o } : o);
  const opts = useMemo(() => options.map(norm), [options]);
  const isStrict = strict === undefined ? options.length > 0 : strict;
  const selected = new Set(value);

  const matches = useMemo(() => {
    const s = q.trim().toLowerCase();
    const avail = opts.filter((o) => !selected.has(o.value));
    if (!s) return avail.slice(0, max);
    // Rank so the intended match wins: exact code/label > name prefix > code prefix > substring.
    // (Fixes "nl" selecting "Finland" — which merely CONTAINS "nl" — over "Netherlands (NL)".)
    const rank = (o) => {
      const label = o.label.toLowerCase();
      const val = String(o.value).toLowerCase();
      if (val === s || label === s) return 0;
      if (label.startsWith(s)) return 1;
      if (val.startsWith(s)) return 2;
      if (label.includes(s)) return 3;
      return 99;
    };
    return avail
      .map((o) => [rank(o), o])
      .filter(([r]) => r < 99)
      .sort((a, b) => a[0] - b[0] || a[1].label.localeCompare(b[1].label))
      .map(([, o]) => o)
      .slice(0, max);
  }, [q, opts, value]);

  const add = (v) => { onChange([...value, v]); setQ(""); setRejected([]); };
  const remove = (v) => onChange(value.filter((x) => x !== v));
  const labelOf = (v) => (opts.find((o) => o.value === v)?.label ?? v);

  // Resolve a typed/pasted token to the option's VALUE (e.g. a country CODE), so pasting
  // "United Kingdom, Netherlands, Germany" becomes GB, NL, DE — not raw text that Blitz can't read.
  // Falls back to the raw token (free-entry titles/keywords, or a bad value that then gets flagged).
  const nameOf = (o) => o.label.toLowerCase().replace(/\s*\([^)]*\)\s*$/, "").trim();  // strip "(GB)"
  // Returns the resolved option value, or null if it can't be matched. In strict (taxonomy) fields
  // an unmatched token is rejected; in free-text fields the raw token is kept.
  // Unambiguous resolution ONLY: exact value, exact label, exact country name, or a known alias.
  // Never fuzzy. Kept separate so the Enter handler can prefer it over the dropdown's prefix
  // ranking — see the note in onKey.
  const resolveExact = (tok) => {
    const t = String(tok).trim();
    if (!t) return null;
    const lt = t.toLowerCase();
    let m = opts.find((o) => String(o.value).toLowerCase() === lt || o.label.toLowerCase() === lt);
    if (m) return m.value;
    m = opts.find((o) => nameOf(o) === lt);                       // exact country/label name
    if (m) return m.value;
    const alias = COUNTRY_ALIASES[lt];                            // common variants: USA->us, UK->gb…
    if (alias) { m = opts.find((o) => String(o.value).toLowerCase() === alias); if (m) return m.value; }
    return null;
  };

  const resolveToken = (tok) => {
    const t = String(tok).trim();
    if (!t) return null;
    const exact = resolveExact(t);
    if (exact != null) return exact;
    const lt = t.toLowerCase();
    const subs = opts.filter((o) => nameOf(o) === lt || nameOf(o).startsWith(lt));
    if (subs.length === 1) return subs[0].value;                  // unambiguous prefix (safe)
    return isStrict ? null : t;                                   // strict: reject; free-text: keep raw
  };

  // Split a blob into chips on commas / newlines / semicolons / tabs (so a column pasted from
  // Excel or Google Sheets splits too) and add all (deduped, resolved).
  // Tokens that don't resolve in a strict field are collected and surfaced, never added silently.
  const addMany = (text) => {
    const parts = String(text).split(/[\n\r,;\t]+/).map((s) => s.trim()).filter(Boolean);
    if (!parts.length) return;
    const merged = [...value];
    const bad = [];
    for (const p of parts) {
      const v = resolveToken(p);
      if (v == null) { bad.push(p); continue; }
      if (!merged.includes(v)) merged.push(v);
    }
    onChange(merged);
    setRejected(bad);
    setQ("");
  };

  const onKey = (e) => {
    if (e.key === "Enter" && q.trim()) {
      e.preventDefault();
      if (/[\n\r,;\t]/.test(q)) return addMany(q);       // typed a separated list -> split into chips
      // An exact/alias hit MUST beat the dropdown's prefix ranking. Ranking alone picked the wrong
      // country for the most common spellings: "UK" scored "Ukraine" (label prefix) over the
      // uk->gb alias, and "America" scored "American Samoa" over america->us — with no warning,
      // so the whole search silently targeted the wrong place. Pasting the same text was already
      // correct (addMany -> resolveToken), which is why only typing + Enter was affected.
      const exactHit = resolveExact(q.trim());
      if (exactHit != null) { add(exactHit); setRejected([]); return; }
      const top = matches[0];
      if (top) { add(top.value); setRejected([]); return; }       // else the dropdown match wins
      const v = resolveToken(q.trim());
      if (v == null) { setRejected([q.trim()]); setQ(""); }       // strict: reject + surface
      else { add(v); setRejected([]); }
    }
  };
  const onPaste = (e) => {
    const text = (e.clipboardData || window.clipboardData)?.getData("text") || "";
    if (!text.trim()) return;
    // ALWAYS commit a paste to chip(s) — a single value or a comma/newline/tab list — so pasting
    // never just drops raw text into the box (a raw multi-value paste otherwise doesn't parse).
    e.preventDefault();
    addMany(text);
  };
  // Auto-commit whatever's typed but not yet added when you leave the field (resolved like the rest).
  const commitPending = () => {
    const t = q.trim();
    if (t) addMany(t);
  };

  return (
    <div className="ms" ref={boxRef}>
      {value.length > 0 && (
        <button type="button" className="ms-clearall" title={`Clear all ${value.length}`}
          onMouseDown={(e) => { e.preventDefault(); onChange([]); setRejected([]); setQ(""); }}>×</button>
      )}
      <div className="ms-chips">
        {value.map((v) => (
          <span key={v} className="ms-chip" onClick={() => remove(v)}>
            {labelOf(v)} <b>×</b>
          </span>
        ))}
      </div>
      <input
        className="ms-input" value={q} placeholder={placeholder}
        onChange={(e) => { setQ(e.target.value); setOpen(true); }}
        onFocus={() => setOpen(true)}
        onBlur={() => { commitPending(); setOpen(false); }}
        onKeyDown={onKey}
        onPaste={onPaste}
      />
      {open && matches.length > 0 && (
        <div className="ms-menu">
          {matches.map((o) => (
            <div key={o.value} className="ms-opt"
              onMouseDown={(e) => { e.preventDefault(); add(o.value); }}>{o.label}</div>
          ))}
        </div>
      )}
      {rejected.length > 0 && (
        <div className="ms-reject">
          <span>⚠ {rejected.length} didn't match — not added. Check for typos or pick from the dropdown: <b>{rejected.join(", ")}</b></span>
          <button type="button" className="ms-reject-x" title="Dismiss"
            onMouseDown={(e) => { e.preventDefault(); setRejected([]); }}>✕</button>
        </div>
      )}
    </div>
  );
}
