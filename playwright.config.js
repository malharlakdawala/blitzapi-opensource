// @ts-check
import { defineConfig, devices } from "@playwright/test";

/**
 * E2E config for BlitzProspector.
 *
 * The app is a single-tenant, stateful self-host: one shared user table, one shared suppression
 * list, one run registry. Parallel workers would race on all three, so the suite runs SERIALLY
 * against ONE server instance on a dedicated port with its own SQLite file. `npm run e2e` wipes
 * that file first, so every full run starts from the true first-run state (no users -> the
 * bootstrap screen), which is itself the thing 01-bootstrap.spec.js asserts.
 */
const PORT = 8100;

/**
 * Interpreter that has the backend deps. Locally that is usually backend/.venv (created by
 * CONTRIBUTING's setup); CI installs into the system python instead. PYTHON=... overrides both.
 */
import { existsSync } from "node:fs";
const VENV = process.platform === "win32" ? "backend\\.venv\\Scripts\\python.exe" : "backend/.venv/bin/python";
const PYTHON = process.env.PYTHON || (existsSync(VENV) ? VENV.replace(/^backend[\\/]/, "") : "python3");

export default defineConfig({
  testDir: "./e2e",
  fullyParallel: false,
  workers: 1,
  forbidOnly: !!process.env.CI,
  retries: 0,
  // The `github` reporter turns failures into workflow annotations, so a red CI run says WHICH
  // assertion failed on the PR itself instead of only inside the downloadable HTML report.
  reporter: process.env.CI
    ? [["github"], ["list"], ["html", { open: "never", outputFolder: "e2e-report" }]]
    : [["list"], ["html", { open: "never", outputFolder: "e2e-report" }]],
  timeout: 90_000,
  expect: { timeout: 15_000 },

  use: {
    baseURL: `http://127.0.0.1:${PORT}`,
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
    video: "retain-on-failure",
    actionTimeout: 15_000,
  },

  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],

  webServer: {
    // Quoted: the interpreter path routinely contains spaces (an absolute PYTHON=..., or a repo
    // checked out under e.g. "C:\Users\me\My Projects\"). Unquoted, the shell splits it and the
    // server never starts.
    command: `"${PYTHON}" -m uvicorn app.main:app --host 127.0.0.1 --port ${PORT}`,
    cwd: "backend",
    url: `http://127.0.0.1:${PORT}/health`,
    reuseExistingServer: false,
    timeout: 60_000,
    stdout: "pipe",
    stderr: "pipe",
    // A real OS env var beats the value in backend/.env (pydantic-settings precedence), so the
    // e2e run gets its own database without touching the developer's normal one.
    env: { DATABASE_URL: "sqlite:///./data/e2e.sqlite3" },
  },
});
