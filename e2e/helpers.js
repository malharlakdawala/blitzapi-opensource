import { expect } from "@playwright/test";
export { expect };

export const ADMIN = { username: "e2eadmin", password: "e2epassword1" };
export const MEMBER = { username: "e2emember", password: "e2epassword2" };

const authed = (page) => page.getByRole("button", { name: "Log out" });

export async function bootstrapAdmin(page) {
  await page.goto("/");
  await expect(page.getByRole("heading", { name: /create the admin account/i })).toBeVisible();
  await page.getByLabel("Username").fill(ADMIN.username);
  await page.getByLabel("Password").fill(ADMIN.password);
  await page.getByRole("button", { name: /create admin account/i }).click();
  await expect(authed(page)).toBeVisible();
}

export async function login(page, who = ADMIN) {
  await page.goto("/");
  if (await authed(page).isVisible().catch(() => false)) return;
  await expect(page.getByRole("heading", { name: /^log in$/i })).toBeVisible();
  await page.getByLabel("Username").fill(who.username);
  await page.getByLabel("Password").fill(who.password);
  await page.getByRole("button", { name: /^log in$/i }).click();
  await expect(authed(page)).toBeVisible();
}

export async function logout(page) {
  await authed(page).click();
  await expect(page.getByRole("heading", { name: /^log in$/i })).toBeVisible();
}

/** Tab buttons render as "<icon>Label" with no separator, so match on the label substring. */
export async function gotoTab(page, label) {
  await page.locator("button.tab", { hasText: label }).click();
  await expect(page.locator("button.tab.on", { hasText: label })).toBeVisible();
}

/**
 * Expand a collapsible <Sec> by its title and return the section locator.
 * Idempotent: some sections ship with open={true}, so a blind click would collapse them.
 */
export async function openSection(page, title) {
  const sec = page.locator(".sec").filter({ has: page.locator(".sectitle", { hasText: title }) }).first();
  await expect(sec).toBeAttached();
  if (!(await sec.evaluate((el) => el.classList.contains("open")))) {
    await sec.locator("button.secsum").click();
  }
  await expect(sec).toHaveClass(/\bopen\b/);
  return sec;
}

/** Type values into a MultiSelect inside a section, committing each with Enter. */
export async function addChips(scope, placeholder, values) {
  const input = scope.getByPlaceholder(placeholder, { exact: false }).first();
  await expect(input).toBeVisible();
  for (const v of values) {
    await input.fill(v);
    await input.press("Enter");
  }
}

/**
 * Watch for the failures a click-through hides: uncaught exceptions, console.error, and 5xx.
 * Call assertClean() at the end of a test.
 */
export function watchForErrors(page, { ignoreConsole = [] } = {}) {
  const consoleErrors = [];
  const pageErrors = [];
  const serverErrors = [];

  page.on("console", (m) => {
    if (m.type() !== "error") return;
    const t = m.text();
    if (ignoreConsole.some((re) => re.test(t))) return;
    consoleErrors.push(t);
  });
  page.on("pageerror", (e) => pageErrors.push(String(e)));
  page.on("response", (r) => {
    if (r.status() >= 500) serverErrors.push(`${r.status()} ${r.request().method()} ${new URL(r.url()).pathname}`);
  });

  return {
    consoleErrors, pageErrors, serverErrors,
    assertClean() {
      expect(pageErrors, "uncaught exceptions").toEqual([]);
      expect(serverErrors, "5xx server responses").toEqual([]);
    },
  };
}
