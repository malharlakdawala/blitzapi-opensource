import { test, expect } from "@playwright/test";
import { login, logout, gotoTab, openSection, addChips, watchForErrors } from "./helpers.js";

const TABS = ["People", "Companies", "Company Staff", "Waterfall ICP", "Lookups", "Pulls"];

test("every tab opens without an uncaught error", async ({ page }) => {
  const w = watchForErrors(page);
  await login(page);
  for (const t of TABS) {
    await gotoTab(page, t);
    await expect(page.locator("button.tab.on", { hasText: t })).toBeVisible();
  }
  w.assertClean();
});

test("theme toggle flips and persists across reload", async ({ page }) => {
  await login(page);
  const toggle = page.locator("button", { hasText: /Dark|Light/ }).first();
  const before = await page.evaluate(() => document.documentElement.getAttribute("data-theme")
    || (document.body.className.match(/dark|light/)?.[0] ?? ""));

  await toggle.click();
  await page.waitForTimeout(400);
  const after = await page.evaluate(() => document.documentElement.getAttribute("data-theme")
    || (document.body.className.match(/dark|light/)?.[0] ?? ""));
  expect(after, "theme attribute should change on toggle").not.toBe(before);

  await page.reload();
  await expect(page.getByRole("button", { name: "Log out" })).toBeVisible();
  const afterReload = await page.evaluate(() => document.documentElement.getAttribute("data-theme")
    || (document.body.className.match(/dark|light/)?.[0] ?? ""));
  expect(afterReload, "theme must persist across reload").toBe(after);
});

test("credits badge shows the live Blitz plan @live", async ({ page }) => {
  await login(page);
  // /api/account is proxied from Blitz; with a valid key it must not render an error state
  const badge = page.locator(".credits, .badge").first();
  await expect(badge).toBeVisible({ timeout: 20_000 });
  await expect(badge).not.toContainText(/error|invalid/i);
});

test("filters persist in localStorage across a reload", async ({ page }) => {
  await login(page);
  const sec = await openSection(page, "Job titles");
  await addChips(sec, "Type or paste a list", ["Chief Widget Officer"]);
  await expect(page.locator(".chip, .ms-chip", { hasText: "Chief Widget Officer" }).first()).toBeVisible();

  await page.reload();
  await expect(page.getByRole("button", { name: "Log out" })).toBeVisible();
  await expect(
    page.locator(".chip, .ms-chip", { hasText: "Chief Widget Officer" }).first(),
    "filters are saved to localStorage, so a refresh must not wipe them"
  ).toBeVisible();
});

test("Clear all empties the filters", async ({ page }) => {
  await login(page);
  page.on("dialog", (d) => d.accept());
  await page.locator("button", { hasText: "Clear all" }).first().click();
  await page.waitForTimeout(600);
  await expect(page.locator(".chip.on, .ms-chip")).toHaveCount(0);
});

test("suppression list: add entries, then clear", async ({ page }) => {
  await login(page);
  await page.locator("button", { hasText: "Suppression list" }).click();

  const ta = page.getByPlaceholder(/jane@acme.com/i);
  await expect(ta).toBeVisible();
  await ta.fill("e2e-block@example.com, blocked-e2e.com");
  await page.getByRole("button", { name: /^Add$/ }).click();

  await expect(page.getByText(/e2e-block@example\.com/).first()).toBeVisible();
  await expect(page.getByText(/blocked-e2e\.com/).first()).toBeVisible();

  page.on("dialog", (d) => d.accept());   // "Clear the entire suppression list?"
  await page.getByRole("button", { name: /Clear list/i }).click();
  await expect(page.getByText(/e2e-block@example\.com/)).toHaveCount(0);
});

test("preset save / load / delete round-trips", async ({ page }) => {
  await login(page);
  const sec = await openSection(page, "Job titles");
  await addChips(sec, "Type or paste a list", ["VP of E2E"]);

  await page.getByPlaceholder(/Name this search/i).fill("e2e-preset");
  await page.getByRole("button", { name: /^Save$/ }).click();
  await expect(page.getByText(/saved|e2e-preset/i).first()).toBeVisible();

  // wipe filters, then load the preset back
  page.on("dialog", (d) => d.accept());
  await page.locator("button", { hasText: "Clear all" }).first().click();
  await page.waitForTimeout(400);

  await page.locator("select").first().selectOption({ label: "e2e-preset" }).catch(async () => {
    await page.locator("select").first().selectOption("e2e-preset");
  });
  await page.getByRole("button", { name: /^Load$/ }).click();
  await expect(page.locator(".chip, .ms-chip", { hasText: "VP of E2E" }).first()).toBeVisible();

  // the label becomes `Delete “<name>”` once a preset is selected, so target the stable class
  const del = page.locator("button.preset-link");
  await expect(del).toContainText("e2e-preset");
  await del.click();
  await expect(page.locator("select").first()).not.toContainText("e2e-preset");
});

test("app is usable at a mobile viewport", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await login(page);
  await expect(page.locator("button.tab", { hasText: "People" })).toBeVisible();
  const overflow = await page.evaluate(() =>
    document.documentElement.scrollWidth - document.documentElement.clientWidth);
  expect(overflow, "page must not scroll horizontally on a phone viewport").toBeLessThanOrEqual(2);
});
