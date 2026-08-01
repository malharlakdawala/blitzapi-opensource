import { test, expect } from "@playwright/test";
import { ADMIN, MEMBER, login, logout, watchForErrors } from "./helpers.js";

test("Settings shows env_override when a key comes from the environment @live", async ({ page }) => {
  const w = watchForErrors(page);
  await login(page);
  await page.getByRole("button", { name: /Settings/ }).click();

  const panel = page.locator(".modal, .card").filter({ hasText: /Blitz/i }).first();
  await expect(panel).toBeVisible();
  // backend/.env supplies BLITZ_API_KEY for this run, so the UI must say the env wins
  await expect(panel, "an env-provided key must be shown as overriding the DB value")
    .toContainText(/env|environment/i);
  w.assertClean();
});

test("Settings writes a value and reads it back", async ({ page }) => {
  await login(page);
  await page.getByRole("button", { name: /Settings/ }).click();

  const sheet = page.getByPlaceholder(/sheet/i).first();
  if (await sheet.isVisible().catch(() => false)) {
    await sheet.fill("e2e-sheet-id-123");
    await page.getByRole("button", { name: /save/i }).first().click();
    await page.waitForTimeout(1200);
    await page.reload();
    await page.getByRole("button", { name: /Settings/ }).click();
    await expect(page.getByPlaceholder(/sheet/i).first()).toHaveValue("e2e-sheet-id-123");
  }
});

test("admin panel: deactivate blocks login, reactivate restores it", async ({ page }) => {
  await login(page);
  await page.getByRole("button", { name: /Admin/ }).click();

  const row = page.locator(".client-row").filter({ hasText: MEMBER.username }).first();
  await expect(row).toBeVisible();

  // exact: "Deactivate" contains "activate", so a loose regex matches both states
  await row.getByRole("button", { name: "Deactivate", exact: true }).click();
  await expect(row).toContainText(/inactive/i);
  await page.getByRole("button", { name: /Close/ }).click();
  await logout(page);

  // deactivated account must be refused
  await page.goto("/");
  await page.getByLabel("Username").fill(MEMBER.username);
  await page.getByLabel("Password").fill(MEMBER.password);
  await page.getByRole("button", { name: /^log in$/i }).click();
  await expect(page.locator(".auth-error"), "a deactivated user must not be able to log in").toBeVisible();

  // reactivate
  await login(page, ADMIN);
  await page.getByRole("button", { name: /Admin/ }).click();
  const row2 = page.locator(".client-row").filter({ hasText: MEMBER.username }).first();
  await row2.getByRole("button", { name: "Activate", exact: true }).click();
  await expect(row2).not.toContainText(/inactive/i);
  await page.getByRole("button", { name: /Close/ }).click();
  await logout(page);
  await login(page, MEMBER);
  await expect(page.getByRole("button", { name: "Log out" })).toBeVisible();
});

test("admin can reset a member password and the new one works", async ({ page }) => {
  const NEW = "resetpassword9";
  await login(page, ADMIN);
  await page.getByRole("button", { name: /Admin/ }).click();

  const row = page.locator(".client-row").filter({ hasText: MEMBER.username }).first();
  page.once("dialog", (d) => d.accept(NEW));   // window.prompt for the new password
  await row.getByRole("button", { name: "Reset pw" }).click();
  await expect(page.getByText(/password reset/i).first()).toBeVisible();

  await page.getByRole("button", { name: /Close/ }).click();
  await logout(page);
  await page.goto("/");
  await page.getByLabel("Username").fill(MEMBER.username);
  await page.getByLabel("Password").fill(NEW);
  await page.getByRole("button", { name: /^log in$/i }).click();
  await expect(page.getByRole("button", { name: "Log out" })).toBeVisible();
});

test("the sole admin cannot demote or deactivate themselves into a lockout", async ({ page, request }) => {
  await login(page, ADMIN);
  const token = (await page.context().cookies()).find((c) => c.name === "session_token")?.value;
  const hdr = { Cookie: `session_token=${token}` };
  const me = await (await request.get("/api/auth/me", { headers: hdr })).json();

  const demote = await request.post(`/api/users/${me.id}/role`, { headers: hdr, data: { role: "member" } });
  expect(demote.status(), "demoting the last admin must be refused").toBe(409);

  const deact = await request.post(`/api/users/${me.id}/deactivate`, { headers: hdr });
  expect(deact.status(), "deactivating the last admin must be refused").toBe(409);

  // still an admin, still able to administer
  const users = await (await request.get("/api/users", { headers: hdr })).json();
  expect(users.users.filter((u) => u.role === "admin" && u.active).length).toBeGreaterThan(0);
});

test("the admin panel surfaces the lockout refusal instead of failing silently", async ({ page }) => {
  await login(page, ADMIN);
  await page.getByRole("button", { name: /Admin/ }).click();
  const row = page.locator(".client-row").filter({ hasText: ADMIN.username }).first();
  await row.getByRole("button", { name: "Demote" }).click();
  await expect(page.getByText(/only active admin/i).first()).toBeVisible();
  // and the role is unchanged
  await expect(row).toContainText("admin");
});
