import { test, expect } from "@playwright/test";
import { ADMIN, MEMBER, bootstrapAdmin, login, logout, watchForErrors } from "./helpers.js";

// Runs first (filename order) against the wiped DB, so the app is in true first-run state.
test.describe.configure({ mode: "serial" });

test("first run shows the bootstrap screen and creates an admin", async ({ page }) => {
  const w = watchForErrors(page);
  await bootstrapAdmin(page);
  await expect(page.locator(".brand").first()).toContainText("BlitzProspector");
  // admin-only affordances present
  await expect(page.getByRole("button", { name: /Settings/ })).toBeVisible();
  await expect(page.getByRole("button", { name: /Admin/ })).toBeVisible();
  w.assertClean();
});

test("bootstrap screen is gone once an account exists", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { name: /^log in$/i })).toBeVisible();
  await expect(page.getByRole("heading", { name: /create the admin/i })).toHaveCount(0);
});

test("login inputs are labelled and autofillable", async ({ page }) => {
  await page.goto("/");
  // getByLabel only resolves when label/input are properly associated
  await expect(page.getByLabel("Username")).toBeVisible();
  await expect(page.getByLabel("Password")).toBeVisible();
  await expect(page.getByLabel("Username")).toHaveAttribute("autocomplete", "username");
  await expect(page.getByLabel("Password")).toHaveAttribute("autocomplete", /current-password|new-password/);
});

test("wrong password is rejected with a message and no session", async ({ page }) => {
  await page.goto("/");
  await page.getByLabel("Username").fill(ADMIN.username);
  await page.getByLabel("Password").fill("totally-wrong");
  await page.getByRole("button", { name: /^log in$/i }).click();
  await expect(page.locator(".auth-error")).toBeVisible();
  await expect(page.getByRole("button", { name: "Log out" })).toHaveCount(0);
});

test("unknown user is rejected", async ({ page }) => {
  await page.goto("/");
  await page.getByLabel("Username").fill("nobody-here");
  await page.getByLabel("Password").fill("whatever123");
  await page.getByRole("button", { name: /^log in$/i }).click();
  await expect(page.locator(".auth-error")).toBeVisible();
});

test("submit is disabled until both fields are filled", async ({ page }) => {
  await page.goto("/");
  const submit = page.getByRole("button", { name: /^log in$/i });
  await expect(submit).toBeDisabled();
  await page.getByLabel("Username").fill("someone");
  await expect(submit).toBeDisabled();
  await page.getByLabel("Password").fill("pw");
  await expect(submit).toBeEnabled();
});

test("session survives a reload, and logout revokes it", async ({ page }) => {
  await login(page);
  await page.reload();
  await expect(page.getByRole("button", { name: "Log out" })).toBeVisible();

  await logout(page);
  await page.reload();
  await expect(page.getByRole("heading", { name: /^log in$/i })).toBeVisible();
});

test("logging out actually invalidates the cookie server-side", async ({ page, request }) => {
  await login(page);
  const cookies = await page.context().cookies();
  const token = cookies.find((c) => c.name === "session_token")?.value;
  expect(token, "session cookie should be set").toBeTruthy();

  await logout(page);

  // reuse the old token directly — a DB-backed session must be gone, not merely dropped client-side
  const res = await request.get("/api/auth/me", { headers: { Cookie: `session_token=${token}` } });
  expect(res.status(), "revoked session token must not authenticate").toBe(401);
});

test("session cookie is HttpOnly", async ({ page }) => {
  await login(page);
  const c = (await page.context().cookies()).find((x) => x.name === "session_token");
  expect(c?.httpOnly, "session cookie must be HttpOnly so XSS cannot read it").toBe(true);
});

test("admin can create a member, who sees no admin controls", async ({ page }) => {
  await login(page);
  await page.getByRole("button", { name: /Admin/ }).click();

  const modal = page.locator(".modal, .admin-panel, .card").filter({ hasText: /user/i }).first();
  await expect(modal).toBeVisible();

  await page.getByPlaceholder(/username/i).first().fill(MEMBER.username);
  await page.getByPlaceholder(/password/i).first().fill(MEMBER.password);
  await page.getByRole("button", { name: /^(add|create)/i }).first().click();
  // scope to the user list — the success toast also contains the username
  await expect(page.locator(".client-nm", { hasText: MEMBER.username })).toBeVisible();

  await page.getByRole("button", { name: /close|✕/i }).first().click();
  await logout(page);

  await login(page, MEMBER);
  await expect(page.getByRole("button", { name: /Settings/ })).toHaveCount(0);
  await expect(page.getByRole("button", { name: /Admin/ })).toHaveCount(0);
});

test("member is blocked from admin APIs at the server, not just the UI", async ({ page, request }) => {
  await login(page, MEMBER);
  const cookies = await page.context().cookies();
  const token = cookies.find((c) => c.name === "session_token")?.value;
  const hdr = { Cookie: `session_token=${token}` };

  expect((await request.get("/api/users", { headers: hdr })).status()).toBe(403);
  expect((await request.get("/api/settings", { headers: hdr })).status()).toBe(403);
  // a normal route still works for a member
  expect((await request.get("/api/jobs", { headers: hdr })).status()).toBe(200);
});

test("unauthenticated API access is refused", async ({ request }) => {
  for (const path of ["/api/auth/me", "/api/jobs", "/api/presets", "/api/suppression"]) {
    const r = await request.get(path);
    expect(r.status(), `${path} must require a session`).toBe(401);
  }
});
