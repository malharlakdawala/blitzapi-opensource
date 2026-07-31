import React, { useEffect, useState } from "react";
import { api } from "./api.js";
import { toast, cleanErr } from "./toast.jsx";

// Admin-only user management modal — visible only to role:admin (App.jsx gates the button that
// opens this). Every request here 403s server-side for a non-admin anyway; this is just the UI.
export default function AdminPanel({ onClose }) {
  const [users, setUsers] = useState([]);
  const [loading, setLoading] = useState(true);
  const [newUser, setNewUser] = useState({ username: "", password: "", role: "member" });
  const [busy, setBusy] = useState(false);

  const load = async () => {
    setLoading(true);
    try {
      setUsers((await api.listUsers()).users);
    } catch (e) {
      toast(cleanErr(e), "error");
    } finally {
      setLoading(false);
    }
  };
  useEffect(() => { load(); }, []);

  const create = async () => {
    if (!newUser.username.trim() || !newUser.password) return;
    setBusy(true);
    try {
      await api.createUser(newUser.username.trim(), newUser.password, newUser.role);
      toast(`User "${newUser.username.trim()}" created`, "success");
      setNewUser({ username: "", password: "", role: "member" });
      await load();
    } catch (e) {
      toast(cleanErr(e), "error");
    } finally {
      setBusy(false);
    }
  };

  const toggleActive = async (u) => {
    setBusy(true);
    try {
      if (u.active) await api.deactivateUser(u.id); else await api.activateUser(u.id);
      await load();
    } catch (e) {
      toast(cleanErr(e), "error");
    } finally {
      setBusy(false);
    }
  };

  const toggleRole = async (u) => {
    setBusy(true);
    try {
      await api.setUserRole(u.id, u.role === "admin" ? "member" : "admin");
      await load();
    } catch (e) {
      toast(cleanErr(e), "error");
    } finally {
      setBusy(false);
    }
  };

  const resetPw = async (u) => {
    const pw = window.prompt(`New password for "${u.username}":`);
    if (!pw) return;
    setBusy(true);
    try {
      await api.resetUserPassword(u.id, pw);
      toast(`Password reset for "${u.username}"`, "success");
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
          <b>👤 Admin — Users</b>
          <button className="ghost sm" onClick={onClose}>Close ✕</button>
        </div>

        <label>Add a user</label>
        <div className="row">
          <input placeholder="Username" value={newUser.username}
            onChange={(e) => setNewUser({ ...newUser, username: e.target.value })} style={{ flex: 1 }} />
          <input placeholder="Password" type="password" value={newUser.password}
            onChange={(e) => setNewUser({ ...newUser, password: e.target.value })} style={{ flex: 1 }} />
          <select value={newUser.role} onChange={(e) => setNewUser({ ...newUser, role: e.target.value })}>
            <option value="member">Member</option>
            <option value="admin">Admin</option>
          </select>
          <button className="primary" disabled={busy || !newUser.username.trim() || !newUser.password} onClick={create}>
            Add
          </button>
        </div>

        <div className="grouphdr" style={{ marginTop: 16 }}>Users ({users.length})</div>
        {loading ? (
          <div className="muted">Loading…</div>
        ) : users.length === 0 ? (
          <div className="muted">No users yet.</div>
        ) : (
          <div className="client-list">
            {users.map((u) => (
              <div key={u.id} className="client-row">
                <span className="client-id">
                  <span className="client-av">{u.username.charAt(0).toUpperCase() || "?"}</span>
                  <span className="client-nm">{u.username}</span>
                  <span className="client-active">{u.role}{!u.active ? " · inactive" : ""}</span>
                </span>
                <span className="row">
                  <button className="ghost sm" disabled={busy} onClick={() => toggleRole(u)}>
                    {u.role === "admin" ? "Demote" : "Promote"}
                  </button>
                  <button className="ghost sm" disabled={busy} onClick={() => resetPw(u)}>Reset pw</button>
                  <button className="ghost sm" disabled={busy} onClick={() => toggleActive(u)}>
                    {u.active ? "Deactivate" : "Activate"}
                  </button>
                </span>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
