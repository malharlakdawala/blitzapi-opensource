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
export default function MultiSelect({ options, value, onChange, placeholder = "Search…", max = 40 }) {
  const [q, setQ] = useState("");
  const [open, setOpen] = useState(false);
  const boxRef = useRef(null);

  const norm = (o) => (typeof o === "string" ? { value: o, label: o } : o);
  const opts = useMemo(() => options.map(norm), [options]);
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

  const add = (v) => { onChange([...value, v]); setQ(""); };
  const remove = (v) => onChange(value.filter((x) => x !== v));
  const labelOf = (v) => (opts.find((o) => o.value === v)?.label ?? v);

  // Resolve a typed/pasted token to the option's VALUE (e.g. a country CODE), so pasting
  // "United Kingdom, Netherlands, Germany" becomes GB, NL, DE — not raw text that Blitz can't read.
  // Falls back to the raw token (free-entry titles/keywords, or a bad value that then gets flagged).
  const nameOf = (o) => o.label.toLowerCase().replace(/\s*\([^)]*\)\s*$/, "").trim();  // strip "(GB)"
  const resolveToken = (tok) => {
    const t = String(tok).trim();
    if (!t) return "";
    const lt = t.toLowerCase();
    let m = opts.find((o) => String(o.value).toLowerCase() === lt || o.label.toLowerCase() === lt);
    if (m) return m.value;
    m = opts.find((o) => nameOf(o) === lt);                       // exact country/label name
    if (m) return m.value;
    const alias = COUNTRY_ALIASES[lt];                            // common variants: USA->us, UK->gb…
    if (alias) { m = opts.find((o) => String(o.value).toLowerCase() === alias); if (m) return m.value; }
    const subs = opts.filter((o) => nameOf(o) === lt || nameOf(o).startsWith(lt));
    if (subs.length === 1) return subs[0].value;                  // unambiguous prefix (safe)
    return t;                                                     // unknown -> keep raw (gets flagged)
  };

  // Split a blob into chips on commas / newlines / semicolons and add all (deduped, resolved).
  const addMany = (text) => {
    const parts = String(text).split(/[\n,;]+/).map((s) => s.trim()).filter(Boolean);
    if (!parts.length) return;
    const merged = [...value];
    for (const p of parts) { const v = resolveToken(p); if (v && !merged.includes(v)) merged.push(v); }
    onChange(merged);
    setQ("");
  };

  const onKey = (e) => {
    if (e.key === "Enter" && q.trim()) {
      e.preventDefault();
      if (/[\n,;]/.test(q)) return addMany(q);           // typed a separated list -> split into chips
      const exact = matches[0];
      add(exact ? exact.value : resolveToken(q.trim()));  // dropdown match, else resolve name->code
    }
  };
  const onPaste = (e) => {
    const text = (e.clipboardData || window.clipboardData)?.getData("text") || "";
    if (/[\n,;]/.test(text)) { e.preventDefault(); addMany(text); }   // pasted a list -> split into chips
  };
  // Auto-commit whatever's typed but not yet added when you leave the field (resolved like the rest).
  const commitPending = () => {
    const t = q.trim();
    if (t) addMany(t);
  };

  return (
    <div className="ms" ref={boxRef}>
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
    </div>
  );
}
