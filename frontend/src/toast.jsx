import React, { useEffect, useState } from "react";

// Tiny global toast bus — importable from anywhere (App.jsx `run`, modes.jsx `useRun`, ad-hoc calls).
// Mirrors Brent's `toast()` UX: transient messages, bottom-right, auto-dismiss, click to dismiss.
const listeners = new Set();
let seq = 0;

export function toast(message, type = "info") {
  if (!message) return;
  const t = { id: ++seq, message: String(message), type };
  listeners.forEach((l) => l(t));
  return t.id;
}

export function Toaster() {
  const [items, setItems] = useState([]);
  useEffect(() => {
    const on = (t) => {
      setItems((s) => [...s, t]);
      const ttl = t.type === "error" ? 6000 : 3200; // errors linger a bit longer
      setTimeout(() => setItems((s) => s.filter((x) => x.id !== t.id)), ttl);
    };
    listeners.add(on);
    return () => listeners.delete(on);
  }, []);
  const drop = (id) => setItems((s) => s.filter((x) => x.id !== id));
  return (
    <div className="toaster">
      {items.map((t) => (
        <div key={t.id} className={`toast ${t.type}`} onClick={() => drop(t.id)} role="status">
          <span className="toast-ic">{t.type === "error" ? "⚠" : t.type === "success" ? "✓" : "ℹ"}</span>
          <span>{t.message}</span>
        </div>
      ))}
    </div>
  );
}
