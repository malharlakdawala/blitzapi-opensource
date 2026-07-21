import React, { useMemo, useRef, useState } from "react";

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
    if (!s) return opts.filter((o) => !selected.has(o.value)).slice(0, max);
    return opts
      .filter((o) => !selected.has(o.value) && o.label.toLowerCase().includes(s))
      .slice(0, max);
  }, [q, opts, value]);

  const add = (v) => { onChange([...value, v]); setQ(""); };
  const remove = (v) => onChange(value.filter((x) => x !== v));
  const labelOf = (v) => (opts.find((o) => o.value === v)?.label ?? v);

  // Split a blob into chips on commas / newlines / semicolons and add all (deduped). Lets you paste
  // a whole title/industry list at once, or type "CEO, CFO, CMO" and hit Enter.
  const addMany = (text) => {
    const parts = String(text).split(/[\n,;]+/).map((s) => s.trim()).filter(Boolean);
    if (!parts.length) return;
    const merged = [...value];
    for (const p of parts) if (!merged.includes(p)) merged.push(p);
    onChange(merged);
    setQ("");
  };

  const onKey = (e) => {
    if (e.key === "Enter" && q.trim()) {
      e.preventDefault();
      if (/[\n,;]/.test(q)) return addMany(q);           // typed a separated list -> split into chips
      const exact = matches[0];
      add(exact ? exact.value : q.trim());               // else pick the matching option, or the raw value
    }
  };
  const onPaste = (e) => {
    const text = (e.clipboardData || window.clipboardData)?.getData("text") || "";
    if (/[\n,;]/.test(text)) { e.preventDefault(); addMany(text); }   // pasted a list -> split into chips
  };
  // Auto-commit whatever's typed but not yet added when you leave the field, so a forgotten Enter
  // doesn't silently drop the value — it becomes a chip (and gets validated) like everything else.
  const commitPending = () => {
    const t = q.trim();
    if (!t) return;
    if (/[\n,;]/.test(t)) return addMany(t);
    const ex = opts.find((o) => o.label.toLowerCase() === t.toLowerCase());  // prefer an exact option
    addMany(ex ? ex.value : t);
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
