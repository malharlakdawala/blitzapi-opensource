import { test, expect } from "@playwright/test";
import { login, gotoTab, openSection, addChips, watchForErrors } from "./helpers.js";

/** Put a realistic, small ICP into the People form. */
async function setBasicFilters(page) {
  const titles = await openSection(page, "Job titles");
  await addChips(titles, "Type or paste a list", ["Founder"]);
  const ind = await openSection(page, "Industry");
  await addChips(ind, "Search / paste industries", ["Software Development"]);
}

test("Check TAM returns a live audience count @live", async ({ page }) => {
  const w = watchForErrors(page);
  await login(page);
  await setBasicFilters(page);

  await page.getByRole("button", { name: /Check TAM/ }).click();
  const tam = page.locator(".tamline");
  await expect(tam).toBeVisible({ timeout: 60_000 });
  await expect(tam).toContainText(/people match your filters/i);

  const text = await tam.textContent();
  const n = Number((text.match(/([\d,]+)/)?.[1] || "0").replace(/,/g, ""));
  expect(n, "a Founder + Software Development audience should be non-empty").toBeGreaterThan(0);
  w.assertClean();
});

test("an unmappable industry is rejected, not silently accepted", async ({ page }) => {
  await login(page);
  // industries is taxonomy-bound; it only behaves that way once /api/enums has arrived
  await expect(page.locator("button.chip").first()).toBeAttached({ timeout: 30_000 });
  const ind = await openSection(page, "Industry");
  await addChips(ind, "Search / paste industries", ["Completely Fake Industry XYZ"]);

  await expect(ind.locator(".ms-reject"), "an unmatched industry must be surfaced").toBeVisible();
  await expect(ind.locator(".ms").nth(0).locator(".ms-chip"),
    "and must NOT become a chip — a value Blitz cannot resolve would inflate the count").toHaveCount(0);
});

test("a taxonomy field rejects garbage even before its enum list has loaded", async ({ page }) => {
  // Regression: strictness was inferred from options.length, and options is [] until /api/enums
  // resolves, so industry/country/funding fields briefly accepted anything typed into them.
  // Hold the enums response open and type into the field while it is still empty.
  let release;
  const held = new Promise((r) => { release = r; });
  await page.route("**/api/enums", async (route) => {
    await held;
    await route.continue();
  });

  await login(page);
  const ind = await openSection(page, "Industry");
  await addChips(ind, "Search / paste industries", ["Completely Fake Industry XYZ"]);

  await expect(ind.locator(".ms").nth(0).locator(".ms-chip"),
    "a taxonomy field must not accept an unvalidatable value while its list is in flight")
    .toHaveCount(0);

  release();
});

test("Preview matches renders real people @live", async ({ page }) => {
  const w = watchForErrors(page);
  await login(page);
  await setBasicFilters(page);

  await page.getByRole("button", { name: /Preview matches/ }).click();
  const table = page.locator("table").first();
  await expect(table, "preview should render a results table").toBeVisible({ timeout: 90_000 });
  const rows = table.locator("tbody tr");
  await expect(rows.first()).toBeVisible({ timeout: 60_000 });
  expect(await rows.count()).toBeGreaterThan(0);
  w.assertClean();
});

test("Companies tab returns live firmographic results @live", async ({ page }) => {
  const w = watchForErrors(page);
  await login(page);
  await gotoTab(page, "Companies");

  const search = page.getByRole("button", { name: /search|count|run/i }).first();
  await search.click();
  await expect(page.locator("table").first()).toBeVisible({ timeout: 90_000 });
  w.assertClean();
});

test("Lookups tab lists tools and validates required params", async ({ page }) => {
  await login(page);
  await gotoTab(page, "Lookups");
  await expect(page.locator("select, .tool, button").first()).toBeVisible();
  // submitting with an empty required param must not 500 (server returns 422)
  const w = watchForErrors(page);
  const run = page.getByRole("button", { name: /run|look ?up|go/i }).first();
  if (await run.isVisible().catch(() => false)) {
    await run.click();
    await page.waitForTimeout(2500);
  }
  w.assertClean();
});

test("domain resolution finds a well-known company @live", async ({ page }) => {
  const w = watchForErrors(page);
  await login(page);
  const sec = await openSection(page, "Company website / URLs");
  await addChips(sec, "Paste domains", ["shopify.com"]);

  await page.getByRole("button", { name: /Resolve domains/ }).click();
  await expect(
    page.getByText(/1 of 1|matched|resolved/i).first(),
    "shopify.com must resolve to a LinkedIn company"
  ).toBeVisible({ timeout: 60_000 });
  w.assertClean();
});
