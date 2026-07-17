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

  // allow free-typed value on Enter (for titles etc. where options are only hints)
  const onKey = (e) => {
    if (e.key === "Enter" && q.trim()) {
      e.preventDefault();
      const exact = matches[0];
      add(exact ? exact.value : q.trim());
    }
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
        onBlur={() => setTimeout(() => setOpen(false), 150)}
        onKeyDown={onKey}
      />
      {open && matches.length > 0 && (
        <div className="ms-menu">
          {matches.map((o) => (
            <div key={o.value} className="ms-opt" onMouseDown={() => add(o.value)}>{o.label}</div>
          ))}
        </div>
      )}
    </div>
  );
}
