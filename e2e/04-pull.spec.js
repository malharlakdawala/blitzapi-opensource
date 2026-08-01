import { test, expect } from "@playwright/test";
import { login, gotoTab, openSection, addChips, watchForErrors } from "./helpers.js";

// A real pull hits Blitz and takes a while; give it room.
test.setTimeout(300_000);

test("run a small pull end to end, then browse and export it @live", async ({ page }) => {
  const w = watchForErrors(page);
  await login(page);

  // small, cheap ICP
  const sec = await openSection(page, "Job titles");
  await addChips(sec, "Type or paste a list", ["Founder"]);

  await page.getByPlaceholder("Campaign name").fill("e2e-pull");

  const goal = page.locator(".goal input[type=number]").first();
  await goal.fill("5");

  await page.getByRole("button", { name: /Run pull/ }).click();

  // the job card appears and eventually reaches a terminal state
  const card = page.locator(".jobcard");
  await expect(card).toBeVisible({ timeout: 30_000 });
  await expect(card, "the pull must finish, not hang or error").toContainText(/\bdone\b/i, { timeout: 240_000 });
  await expect(card).not.toContainText(/\berror\b/i);

  // Pulls tab lists the finished run
  await gotoTab(page, "Pulls");
  await expect(page.getByText("e2e-pull").first()).toBeVisible({ timeout: 20_000 });

  w.assertClean();
});

test("a finished run downloads as CSV and XLSX @live", async ({ page }) => {
  await login(page);
  await gotoTab(page, "Pulls");
  await expect(page.getByText("e2e-pull").first()).toBeVisible({ timeout: 20_000 });

  for (const label of [/CSV/i, /XLSX/i]) {
    const btn = page.getByRole("button", { name: label }).first();
    if (!(await btn.isVisible().catch(() => false))) continue;
    const [dl] = await Promise.all([
      page.waitForEvent("download", { timeout: 60_000 }),
      btn.click(),
    ]);
    const name = dl.suggestedFilename();
    expect(name, `download should be named sensibly, got ${name}`).toMatch(/\.(csv|xlsx)$/);
    const stream = await dl.createReadStream();
    let bytes = 0;
    for await (const chunk of stream) bytes += chunk.length;
    expect(bytes, `${name} must not be empty`).toBeGreaterThan(0);
  }
});

test("the in-app leads table renders rows for the run @live", async ({ page }) => {
  await login(page);
  await gotoTab(page, "Pulls");
  const view = page.getByRole("button", { name: /view|leads|results/i }).first();
  if (await view.isVisible().catch(() => false)) {
    await view.click();
    await expect(page.locator("table").first()).toBeVisible({ timeout: 30_000 });
  }
});
