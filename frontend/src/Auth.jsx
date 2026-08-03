import React, { useEffect, useState } from "react";
import { api } from "./api.js";
import { toast, Toaster, cleanErr } from "./toast.jsx";
import App from "./App.jsx";
import AdminPanel from "./AdminPanel.jsx";
import Settings from "./Settings.jsx";
import { useTheme, ThemeToggle } from "./theme.jsx";

function LoginCard({ mode, onSubmit, busy, error }) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  return (
    <div className="auth-card">
      <div className="brand">⚡ BlitzProspector</div>
      <h2>{mode === "bootstrap" ? "Create the admin account" : "Log in"}</h2>
      {mode === "bootstrap" && (
        <p className="muted">No accounts exist yet — the first account created here becomes an admin.</p>
      )}
      <form
        onSubmit={(e) => {
          e.preventDefault();
          if (username.trim() && password) onSubmit(username.trim(), password);
        }}
      >
        {/* htmlFor/id + name + autoComplete: without them these are two anonymous boxes to a
            screen reader, and password managers can neither fill nor offer to save the login. */}
        <label htmlFor="auth-username">Username</label>
        <input id="auth-username" name="username" autoComplete="username" autoFocus
          value={username} onChange={(e) => setUsername(e.target.value)} />
        <label htmlFor="auth-password">Password</label>
        <input id="auth-password" name="password" type="password"
          autoComplete={mode === "bootstrap" ? "new-password" : "current-password"}
          value={password} onChange={(e) => setPassword(e.target.value)} />
        {error && <div className="auth-error">{error}</div>}
        <button className="primary" type="submit" disabled={busy || !username.trim() || !password}>
          {busy ? "…" : mode === "bootstrap" ? "Create admin account" : "Log in"}
        </button>
      </form>
    </div>
  );
}

// Gates the whole app behind a session: shows a first-run "create admin" screen when no accounts
// exist yet, a login screen when /api/auth/me 401s, and the real app once a session cookie is set.
export default function AuthGate() {
  const [status, setStatus] = useState("loading"); // loading | bootstrap | login | authed
  const [user, setUser] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [adminOpen, setAdminOpen] = useState(false);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [theme, setTheme] = useTheme();

  useEffect(() => {
    (async () => {
      try {
        const me = await api.me();
        setUser(me);
        setStatus("authed");
      } catch {
        try {
          const b = await api.bootstrapNeeded();
          setStatus(b.needed ? "bootstrap" : "login");
        } catch {
          setStatus("login");
        }
      }
    })();
  }, []);

  const submit = async (username, password) => {
    setBusy(true);
    setError("");
    try {
      const u = status === "bootstrap" ? await api.bootstrap(username, password) : await api.login(username, password);
      setUser(u);
      setStatus("authed");
    } catch (e) {
      setError(cleanErr(e));
    } finally {
      setBusy(false);
    }
  };

  const logout = async () => {
    try {
      await api.logout();
    } catch (e) {
      toast(cleanErr(e), "error");
    }
    setUser(null);
    setAdminOpen(false);
    setSettingsOpen(false);
    setStatus("login");
  };

  if (status === "loading") {
    return <div className="auth-screen" />;
  }

  if (status === "bootstrap" || status === "login") {
    return (
      <div className="auth-screen">
        <Toaster />
        <div className="auth-topbar"><ThemeToggle theme={theme} setTheme={setTheme} /></div>
        <LoginCard mode={status} onSubmit={submit} busy={busy} error={error} />
      </div>
    );
  }

  return (
    <>
      <App user={user} onLogout={logout} onOpenAdmin={() => setAdminOpen(true)} onOpenSettings={() => setSettingsOpen(true)}
        theme={theme} setTheme={setTheme} />
      {adminOpen && <AdminPanel onClose={() => setAdminOpen(false)} />}
      {settingsOpen && <Settings onClose={() => setSettingsOpen(false)} />}
    </>
  );
}
