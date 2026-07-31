import React, { useEffect, useState } from "react";
import { api } from "./api.js";
import { toast, cleanErr } from "./toast.jsx";

const FIELDS = [
  { key: "blitz_api_key", label: "Blitz API key", type: "password", hint: "required — powers every search / enrich / pull" },
  { key: "email_verifier_provider", label: "Email verifier", type: "select",
    options: [["", "None (unverified — leads route to Not_Sendable)"], ["millionverifier", "MillionVerifier"]] },
  { key: "mv_api_key", label: "MillionVerifier API key", type: "password", hint: "only used when the verifier above is MillionVerifier" },
  { key: "google_sheet_id", label: "Google Sheet ID", type: "text", hint: "optional — leave blank to export local .xlsx only" },
  { key: "google_service_account_json", label: "Google service account JSON", type: "textarea", hint: "optional — paste the whole service-account key file content" },
];

// Admin-only runtime settings — DB-backed fallback for env vars (Phase 4). A field with an env
// override is disabled here: env vars always win, so editing it in the DB would have no effect.
export default function Settings({ onClose }) {
  const [values, setValues] = useState({});
  const [envOverride, setEnvOverride] = useState({});
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);

  const load = async () => {
    setLoading(true);
    try {
      const r = await api.getSettings();
      const v = {}, env = {};
      for (const f of FIELDS) { v[f.key] = r[f.key]?.value || ""; env[f.key] = !!r[f.key]?.env_override; }
      setValues(v); setEnvOverride(env);
    } catch (e) {
      toast(cleanErr(e), "error");
    } finally {
      setLoading(false);
    }
  };
  useEffect(() => { load(); }, []);

  const save = async () => {
    setBusy(true);
    try {
      await api.updateSettings(values);
      toast("Settings saved", "success");
      await load();
    } catch (e) {
      toast(cleanErr(e), "error");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="modal-back" onClick={onClose}>
      <div className="modal" onClick={(e) => e.stopPropagation()}>
        <div className="modal-hd">
          <b>⚙ Settings</b>
          <button className="ghost sm" onClick={onClose}>Close ✕</button>
        </div>
        <p className="muted">Environment variables always take precedence — a field set via env is disabled below and shown for reference only.</p>
        {loading ? <div className="muted">Loading…</div> : (
          <>
            {FIELDS.map((f) => {
              const disabled = envOverride[f.key];
              return (
                <div key={f.key} style={{ marginBottom: 12 }}>
                  <label>{f.label} {disabled && <span className="hint">(set via environment variable)</span>}</label>
                  {f.type === "select" ? (
                    <select value={values[f.key] || ""} disabled={disabled}
                      onChange={(e) => setValues({ ...values, [f.key]: e.target.value })}>
                      {f.options.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
                    </select>
                  ) : f.type === "textarea" ? (
                    <textarea rows={3} value={disabled ? "" : (values[f.key] || "")} disabled={disabled}
                      placeholder={disabled ? "•••• set via environment ••••" : ""}
                      onChange={(e) => setValues({ ...values, [f.key]: e.target.value })} />
                  ) : (
                    <input type={f.type} value={disabled ? "" : (values[f.key] || "")} disabled={disabled}
                      placeholder={disabled ? "•••• set via environment ••••" : ""}
                      onChange={(e) => setValues({ ...values, [f.key]: e.target.value })} />
                  )}
                  {f.hint && <div className="hint">{f.hint}</div>}
                </div>
              );
            })}
            <button className="primary" disabled={busy} onClick={save}>{busy ? "Saving…" : "Save"}</button>
          </>
        )}
      </div>
    </div>
  );
}
