import React, { useEffect, useState } from "react";

// Tiny global toast bus — importable from anywhere (App.jsx `run`, modes.jsx `useRun`, ad-hoc calls).
// Transient toast UX: messages, bottom-right, auto-dismiss, click to dismiss.
const listeners = new Set();
let seq = 0;

// Turn a raw thrown error (often a nested Blitz JSON blob like
// `401: {"detail":"Blitz 401: {\"success\":false,\"message\":\"You do not have access to this route\"}"}`)
// into a short, human message. Used by the error displays + toasts across the app.
export function cleanErr(msg) {
  const s = String(msg?.message || msg || "").trim();
  if (!s) return "Something went wrong.";
  if (/do not have access to this route/i.test(s)) return "Not available on your Blitz plan — this lookup isn't enabled for your account.";
  // A Blitz 401 means EITHER "no/bad key" or "plan doesn't cover this route". Check the key case
  // first — it is the most common first-run mistake, and the generic plan wording below sends
  // people to their billing page when all they need is to paste a key into Settings.
  if (/missing api key|invalid api key|provide a valid api key/i.test(s))
    return "Blitz API key is missing or invalid — add a valid key in Settings.";
  if (/\b401\b/.test(s)) return "Blitz denied access (401) — this feature isn't enabled on your plan.";
  if (/\b429\b|rate.?limit/i.test(s)) return "Blitz is rate-limiting — give it a moment and retry.";
  if (/\b5\d\d\b|timeout|ECONN|network|Failed to fetch/i.test(s)) return "Couldn't reach the server — check your connection and retry.";
  const inner = s.match(/"message"\s*:\s*"([^"]+)"/);        // deepest Blitz message
  if (inner) return inner[1];
  const detail = s.match(/"detail"\s*:\s*"([^"]+)"/);        // FastAPI detail
  if (detail) return detail[1].replace(/Blitz \d+:\s*/i, "").replace(/[{}"\\]/g, "").trim() || detail[1];
  return s.length > 160 ? s.slice(0, 160) + "…" : s;
}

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
