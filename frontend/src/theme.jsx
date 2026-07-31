import { useEffect, useState } from "react";

const STORAGE_KEY = "theme";

export function getInitialTheme() {
  try {
    const saved = localStorage.getItem(STORAGE_KEY);
    if (saved === "light" || saved === "dark") return saved;
  } catch { /* private mode */ }
  return window.matchMedia?.("(prefers-color-scheme: dark)").matches ? "dark" : "light";
}

export function applyTheme(theme) {
  document.documentElement.setAttribute("data-theme", theme);
  try { localStorage.setItem(STORAGE_KEY, theme); } catch { /* private mode */ }
}

// Shared by every top-level screen (auth gate + main app) so the toggle works before and after login.
export function useTheme() {
  const [theme, setTheme] = useState(getInitialTheme);
  useEffect(() => { applyTheme(theme); }, [theme]);
  return [theme, setTheme];
}

export function ThemeToggle({ theme, setTheme }) {
  const dark = theme === "dark";
  return (
    <button type="button" className="ghost sm theme-toggle"
      onClick={() => setTheme(dark ? "light" : "dark")}
      title={dark ? "Switch to light theme" : "Switch to dark theme"}>
      {dark ? "☀ Light" : "🌙 Dark"}
    </button>
  );
}
