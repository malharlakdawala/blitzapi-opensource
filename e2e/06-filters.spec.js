import { test, expect } from "@playwright/test";
import { login, openSection } from "./helpers.js";

/**
 * Every filter control, driven through the UI, asserted against the request body the app actually
 * sends. A control that renders but never reaches `/api/count` is the worst failure mode here —
 * the search silently ignores it and you get a wrong audience with no error.
 *
 * `/api/count` is stubbed, so this measures wiring only (no Blitz key, no credits, runs in CI).
 */

const COUNT_STUB = {
  total_results: 4242, sample: [], industries_matched: [], industries_unmatched: [],
};

/** Run `fn`, intercept POST /api/count, return the parsed request body. */
async function capturePayload(page, fn) {
  let body = null;
  await page.route("**/api/count", async (route) => {
    body = route.request().postDataJSON();
    await route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(COUNT_STUB) });
  });
  await fn();
  await expect.poll(() => body, { timeout: 20_000 }).not.toBeNull();
  return body;
}

const checkTam = (page) => page.getByRole("button", { name: /Check TAM/ }).click();

// Placeholders repeat across sections ("…", "min", "max", "to", "Amsterdam…"), so every control is
// addressed by its index WITHIN its section rather than by placeholder text.
const ms = (sec, i) => sec.locator(".ms").nth(i).locator("input.ms-input");
const numAt = (sec, i) => sec.locator("input.num").nth(i);
const chipsGroup = (sec, i) => sec.locator(".chips").nth(i);

async function addChip(sec, i, values) {
  const input = ms(sec, i);
  for (const v of values) {
    await input.fill(v);
    // wait for the re-render so the Enter handler sees the typed text, not a stale `matches`
    await expect(input).toHaveValue(v);
    await input.press("Enter");
  }
  // the open .ms-menu overlays whatever sits below it and would swallow the next click
  await input.blur();
}
async function pickChip(sec, groupIdx, label) {
  await chipsGroup(sec, groupIdx).getByRole("button", { name: label, exact: true }).click();
}

/**
 * enums drive the chip groups and the taxonomy-bound selects; wait before touching them.
 * Chips live inside collapsed <Sec> bodies (rendered but `hidden`), so assert ATTACHED — a
 * visibility check would wait out the timeout even though the data has arrived.
 */
async function waitForEnums(page) {
  await expect(page.locator("button.chip").first()).toBeAttached({ timeout: 30_000 });
}

test.beforeEach(async ({ page }) => {
  await login(page);
  await page.evaluate(() => localStorage.removeItem("icp_filters"));
  await page.reload();
  await expect(page.getByRole("button", { name: "Log out" })).toBeVisible();
});

test("person filters all reach the request body", async ({ page }) => {
  await waitForEnums(page);

  const titles = await openSection(page, "Job titles");
  await addChip(titles, 0, ["Chief Revenue Officer"]);
  await addChip(titles, 1, ["Intern"]);
  await titles.locator("input[type=checkbox]").nth(0).check();   // titles_exact
  await titles.locator("input[type=checkbox]").nth(1).check();   // include_headline
  await titles.locator("input[type=checkbox]").nth(2).uncheck(); // only_current_role (defaults true)

  const sen = await openSection(page, "Seniority");
  await pickChip(sen, 0, "VP");
  await pickChip(sen, 1, "Engineering");

  const loc = await openSection(page, "Person location");
  await addChip(loc, 0, ["United States"]);
  await addChip(loc, 1, ["Canada"]);
  await addChip(loc, 2, ["Austin"]);
  await pickChip(loc, 0, "Europe");     // continents
  await pickChip(loc, 1, "EMEA");       // sales regions
  await numAt(loc, 0).fill("500");      // min_connections

  const edu = await openSection(page, "Education");
  await addChip(edu, 0, ["Stanford"]);
  await addChip(edu, 1, ["Bootcamp"]);

  const body = await capturePayload(page, () => checkTam(page));
  const p = body.person;

  expect(p.titles, "include titles").toEqual(["Chief Revenue Officer"]);
  expect(p.titles_exclude, "exclude titles").toEqual(["Intern"]);
  expect(p.titles_exact, "exact title match checkbox").toBe(true);
  expect(p.include_headline, "search headline checkbox").toBe(true);
  expect(body.only_current_role, "only current role checkbox").toBe(false);
  expect(p.job_levels, "seniority chips").toEqual(["VP"]);
  expect(p.job_functions, "function chips").toEqual(["Engineering"]);
  expect(p.countries, "countries resolve to ISO-2").toEqual(["US"]);
  expect(p.countries_exclude, "excluded countries resolve to ISO-2").toEqual(["CA"]);
  expect(p.cities, "cities").toEqual(["Austin"]);
  expect(p.continents, "continent chips").toEqual(["Europe"]);
  expect(p.sales_regions, "sales region chips").toEqual(["EMEA"]);
  expect(p.min_connections, "min connections is a number").toBe(500);
  expect(p.education, "education include").toEqual(["Stanford"]);
  expect(p.education_exclude, "education exclude").toEqual(["Bootcamp"]);
});

test("company firmographic filters all reach the request body", async ({ page }) => {
  await waitForEnums(page);

  const size = await openSection(page, "Company size");
  await pickChip(size, 0, "11-50");
  await numAt(size, 0).fill("10");
  await numAt(size, 1).fill("200");

  const ind = await openSection(page, "Industry");
  await addChip(ind, 0, ["Software Development"]);
  await addChip(ind, 1, ["Banking"]);

  const det = await openSection(page, "Company details");
  await addChip(det, 0, ["fintech"]);
  await addChip(det, 1, ["crypto"]);
  await addChip(det, 2, ["Acme"]);
  await addChip(det, 3, ["Globex"]);
  await pickChip(det, 0, "Privately Held");
  await pickChip(det, 1, "Nonprofit");
  await numAt(det, 0).fill("2010");   // founded_min
  await numAt(det, 1).fill("2024");   // founded_max
  await numAt(det, 2).fill("1000");   // min_followers

  const body = await capturePayload(page, () => checkTam(page));
  const c = body.company;

  expect(c.employee_ranges, "size bracket chips").toEqual(["11-50"]);
  expect(c.employee_count, "exact headcount min/max").toEqual({ min: 10, max: 200 });
  expect(c.industries, "industries include").toEqual(["Software Development"]);
  expect(c.industries_exclude, "industries exclude").toEqual(["Banking"]);
  expect(c.keywords, "keywords include").toEqual(["fintech"]);
  expect(c.keywords_exclude, "keywords exclude").toEqual(["crypto"]);
  expect(c.names, "company name include").toEqual(["Acme"]);
  expect(c.names_exclude, "company name exclude").toEqual(["Globex"]);
  expect(c.types, "company type chips").toEqual(["Privately Held"]);
  expect(c.types_exclude, "company type exclude chips").toEqual(["Nonprofit"]);
  expect(c.founded_year, "founded year range").toEqual({ min: 2010, max: 2024 });
  expect(c.min_followers, "min followers").toBe(1000);
});

test("revenue / funding / spend filters all reach the request body", async ({ page }) => {
  await waitForEnums(page);
  const rev = await openSection(page, "Revenue, funding");

  await numAt(rev, 0).fill("1000000");    // revenue_min
  await numAt(rev, 1).fill("50000000");   // revenue_max
  await numAt(rev, 2).fill("500000");     // funding_min
  await numAt(rev, 3).fill("90000000");   // funding_max
  await addChip(rev, 0, ["Series A"]);    // funding_types
  await addChip(rev, 1, ["Seed"]);        // funding_types_exclude
  await numAt(rev, 4).fill("2020");       // funding_year_min
  await numAt(rev, 5).fill("2025");       // funding_year_max
  await addChip(rev, 2, ["Sequoia"]);     // lead_investors
  await addChip(rev, 3, ["SoftBank"]);    // lead_investors_exclude
  await numAt(rev, 6).fill("1000");       // adspend_min
  await numAt(rev, 7).fill("75000");      // adspend_max

  const body = await capturePayload(page, () => checkTam(page));
  const c = body.company;

  expect(c.revenue, "annual revenue range").toEqual({ min: 1000000, max: 50000000 });
  expect(c.total_funding, "total funding range").toEqual({ min: 500000, max: 90000000 });
  expect(c.funding_types, "funding stage include").toEqual(["Series A"]);
  expect(c.funding_types_exclude, "funding stage exclude").toEqual(["Seed"]);
  expect(c.last_funding_year, "last funding year range").toEqual({ min: 2020, max: 2025 });
  expect(c.lead_investors, "lead investors include").toEqual(["Sequoia"]);
  expect(c.lead_investors_exclude, "lead investors exclude").toEqual(["SoftBank"]);
  expect(c.ad_spend, "ad spend range").toEqual({ min: 1000, max: 75000 });
});

test("traffic, industry codes and HQ filters all reach the request body", async ({ page }) => {
  await waitForEnums(page);

  const tr = await openSection(page, "Traffic");
  await numAt(tr, 0).fill("50000");     // traffic_min
  await numAt(tr, 1).fill("900000");    // traffic_max
  await tr.locator("select").selectOption("high");
  await addChip(tr, 0, ["541511"]);     // naics
  await addChip(tr, 1, ["722513"]);     // naics_exclude
  await addChip(tr, 2, ["7372"]);       // sic
  await addChip(tr, 3, ["5812"]);       // sic_exclude

  const hq = await openSection(page, "Company HQ location");
  await addChip(hq, 0, ["Germany"]);
  await addChip(hq, 1, ["California"]);
  await addChip(hq, 2, ["Berlin"]);
  await pickChip(hq, 0, "APAC");        // hq_sales_regions
  await pickChip(hq, 1, "Asia");        // hq_continents

  const body = await capturePayload(page, () => checkTam(page));
  const c = body.company;

  expect(c.web_traffic, "explicit web traffic range").toEqual({ min: 50000, max: 900000 });
  expect(c.web_traffic_tier, "web traffic tier select").toBe("high");
  expect(c.naics_codes, "NAICS include").toEqual(["541511"]);
  expect(c.naics_exclude, "NAICS exclude").toEqual(["722513"]);
  expect(c.sic_codes, "SIC include").toEqual(["7372"]);
  expect(c.sic_exclude, "SIC exclude").toEqual(["5812"]);
  expect(c.hq_countries, "HQ countries resolve to ISO-2").toEqual(["DE"]);
  expect(c.hq_states, "HQ states").toEqual(["California"]);
  expect(c.hq_cities, "HQ cities").toEqual(["Berlin"]);
  expect(c.hq_sales_regions, "HQ sales regions").toEqual(["APAC"]);
  expect(c.hq_continents, "HQ continents").toEqual(["Asia"]);
});

test("a chip can be removed again and leaves the payload", async ({ page }) => {
  await waitForEnums(page);
  const titles = await openSection(page, "Job titles");
  await addChip(titles, 0, ["Keep Me", "Remove Me"]);

  await titles.locator(".ms").nth(0).locator(".ms-chip", { hasText: "Remove Me" }).click();

  const body = await capturePayload(page, () => checkTam(page));
  expect(body.person.titles).toEqual(["Keep Me"]);
});

test("taxonomy-bound fields reject an unknown value instead of sending it", async ({ page }) => {
  await waitForEnums(page);
  const ind = await openSection(page, "Industry");
  await addChip(ind, 0, ["Nonsense Industry QQQ"]);

  await expect(ind.locator(".ms-reject"), "an unmatched taxonomy value must be surfaced").toBeVisible();

  const body = await capturePayload(page, () => checkTam(page));
  expect(body.company.industries, "a rejected value must never reach the query").toEqual([]);
});

test("free-text fields keep values verbatim", async ({ page }) => {
  await waitForEnums(page);
  const det = await openSection(page, "Company details");
  await addChip(det, 0, ["some-unusual-keyword-42"]);

  const body = await capturePayload(page, () => checkTam(page));
  expect(body.company.keywords).toEqual(["some-unusual-keyword-42"]);
});

test("pasting a comma-separated list splits into separate chips", async ({ page }) => {
  await waitForEnums(page);
  const titles = await openSection(page, "Job titles");
  const input = ms(titles, 0);
  await input.fill("CEO, CTO, COO");
  await input.press("Enter");

  const body = await capturePayload(page, () => checkTam(page));
  expect(body.person.titles, "a separated list must split, not become one chip")
    .toEqual(["CEO", "CTO", "COO"]);
});

test("country aliases resolve to ISO-2 codes", async ({ page }) => {
  await waitForEnums(page);
  const loc = await openSection(page, "Person location");
  await addChip(loc, 0, ["USA", "UK", "Netherlands"]);

  const body = await capturePayload(page, () => checkTam(page));
  expect(body.person.countries).toEqual(["US", "GB", "NL"]);
});

/**
 * An alias must beat the dropdown's prefix ranking. These two silently picked a DIFFERENT country
 * ("UK"->Ukraine, "America"->American Samoa) with no warning, so the search ran against the wrong
 * geography and looked perfectly healthy.
 */
const ALIASES = [
  ["UK", "GB", "Ukraine"],
  ["America", "US", "American Samoa"],
  ["USA", "US", null],
  ["Britain", "GB", null],
  ["England", "GB", null],
  ["Holland", "NL", null],
  ["UAE", "AE", null],
  ["Russia", "RU", null],
  ["South Korea", "KR", null],
];

for (const [typed, code, decoy] of ALIASES) {
  test(`typing "${typed}" resolves to ${code}${decoy ? ` and not ${decoy}` : ""}`, async ({ page }) => {
    await waitForEnums(page);
    const loc = await openSection(page, "Person location");
    await addChip(loc, 0, [typed]);

    const body = await capturePayload(page, () => checkTam(page));
    expect(body.person.countries, `"${typed}" must select ${code}`).toEqual([code]);
  });
}

test("a genuine prefix search still picks the dropdown match", async ({ page }) => {
  await waitForEnums(page);
  const loc = await openSection(page, "Person location");
  // "Ger" is not an alias and not an exact name — the ranked dropdown should still win
  await addChip(loc, 0, ["Ger"]);

  const body = await capturePayload(page, () => checkTam(page));
  expect(body.person.countries, "prefix matching must keep working").toEqual(["DE"]);
});

test("blank number fields send null, not 0 or empty string", async ({ page }) => {
  await waitForEnums(page);
  const titles = await openSection(page, "Job titles");
  await addChip(titles, 0, ["CEO"]);

  const body = await capturePayload(page, () => checkTam(page));
  const c = body.company;
  expect(body.person.min_connections).toBeNull();
  expect(c.employee_count).toEqual({ min: null, max: null });
  expect(c.revenue).toEqual({ min: null, max: null });
  expect(c.min_followers).toBeNull();
});

test("Clear all wipes every filter out of the payload", async ({ page }) => {
  await waitForEnums(page);
  const titles = await openSection(page, "Job titles");
  await addChip(titles, 0, ["CEO"]);
  const size = await openSection(page, "Company size");
  await pickChip(size, 0, "11-50");
  await numAt(size, 0).fill("42");

  page.on("dialog", (d) => d.accept());
  await page.locator("button.clear-link", { hasText: "Clear all" }).click();

  const body = await capturePayload(page, () => checkTam(page));
  expect(body.person.titles).toEqual([]);
  expect(body.company.employee_ranges).toEqual([]);
  expect(body.company.employee_count).toEqual({ min: null, max: null });
});

/**
 * The Companies tab is a SECOND, independently-built filter surface (modes.jsx has its own
 * EMPTY_CO state and its own `filters()`), so a field wired on the People tab proves nothing here.
 */
test.describe("Companies tab filters", () => {
  async function captureCompanyCount(page, fn) {
    let body = null;
    await page.route("**/api/count/companies", async (route) => {
      body = route.request().postDataJSON();
      await route.fulfill({
        status: 200, contentType: "application/json",
        body: JSON.stringify({ total_results: 99, sample: [], industries_matched: [], industries_unmatched: [] }),
      });
    });
    await fn();
    await expect.poll(() => body, { timeout: 20_000 }).not.toBeNull();
    return body;
  }

  test("every Companies filter reaches the request body", async ({ page }) => {
    await waitForEnums(page);
    await page.locator("button.tab", { hasText: "Companies" }).click();

    const indk = await openSection(page, "Industry & keywords");
    await addChip(indk, 0, ["Software Development"]);
    await addChip(indk, 1, ["Banking"]);
    await addChip(indk, 2, ["fintech"]);
    await addChip(indk, 3, ["crypto"]);

    const size = await openSection(page, "Size, type & founded");
    await pickChip(size, 0, "11-50");
    await numAt(size, 0).fill("10");
    await numAt(size, 1).fill("200");
    await pickChip(size, 1, "Privately Held");
    await numAt(size, 2).fill("2010");
    await numAt(size, 3).fill("2024");

    const nm = await openSection(page, "Company name");
    await addChip(nm, 0, ["Acme"]);
    await addChip(nm, 1, ["Globex"]);

    const hq = await openSection(page, "HQ location");
    await addChip(hq, 0, ["Germany"]);
    await addChip(hq, 1, ["California"]);
    await addChip(hq, 2, ["Berlin"]);
    await pickChip(hq, 0, "APAC");
    await pickChip(hq, 1, "Asia");

    const reach = await openSection(page, "Reach");
    await numAt(reach, 0).fill("1000");

    const rev = await openSection(page, "Revenue, funding");
    await numAt(rev, 0).fill("1000000");
    await numAt(rev, 1).fill("50000000");
    await numAt(rev, 2).fill("500000");
    await numAt(rev, 3).fill("90000000");
    await addChip(rev, 0, ["Series A"]);
    await addChip(rev, 1, ["Seed"]);
    await numAt(rev, 4).fill("2020");
    await numAt(rev, 5).fill("2025");
    await addChip(rev, 2, ["Sequoia"]);
    await addChip(rev, 3, ["SoftBank"]);
    await numAt(rev, 6).fill("1000");
    await numAt(rev, 7).fill("75000");

    const tr = await openSection(page, "Traffic & industry codes");
    await numAt(tr, 0).fill("50000");
    await numAt(tr, 1).fill("900000");
    await addChip(tr, 0, ["541511"]);
    await addChip(tr, 1, ["722513"]);
    await addChip(tr, 2, ["7372"]);
    await addChip(tr, 3, ["5812"]);

    const body = await captureCompanyCount(page, () =>
      page.getByRole("button", { name: /Check TAM/ }).click());
    const c = body.company;

    expect(c.industries).toEqual(["Software Development"]);
    expect(c.industries_exclude).toEqual(["Banking"]);
    expect(c.keywords).toEqual(["fintech"]);
    expect(c.keywords_exclude).toEqual(["crypto"]);
    expect(c.employee_ranges).toEqual(["11-50"]);
    expect(c.employee_count).toEqual({ min: 10, max: 200 });
    expect(c.types).toEqual(["Privately Held"]);
    expect(c.founded_year).toEqual({ min: 2010, max: 2024 });
    expect(c.names).toEqual(["Acme"]);
    expect(c.names_exclude).toEqual(["Globex"]);
    expect(c.hq_countries).toEqual(["DE"]);
    expect(c.hq_states).toEqual(["California"]);
    expect(c.hq_cities).toEqual(["Berlin"]);
    expect(c.hq_sales_regions).toEqual(["APAC"]);
    expect(c.hq_continents).toEqual(["Asia"]);
    expect(c.min_followers).toBe(1000);
    expect(c.revenue).toEqual({ min: 1000000, max: 50000000 });
    expect(c.total_funding).toEqual({ min: 500000, max: 90000000 });
    expect(c.funding_types).toEqual(["Series A"]);
    expect(c.funding_types_exclude).toEqual(["Seed"]);
    expect(c.last_funding_year).toEqual({ min: 2020, max: 2025 });
    expect(c.lead_investors).toEqual(["Sequoia"]);
    expect(c.lead_investors_exclude).toEqual(["SoftBank"]);
    expect(c.ad_spend).toEqual({ min: 1000, max: 75000 });
    expect(c.web_traffic).toEqual({ min: 50000, max: 900000 });
    expect(c.naics_codes).toEqual(["541511"]);
    expect(c.naics_exclude).toEqual(["722513"]);
    expect(c.sic_codes).toEqual(["7372"]);
    expect(c.sic_exclude).toEqual(["5812"]);
  });

  test("Companies tab Clear all resets the payload", async ({ page }) => {
    await waitForEnums(page);
    await page.locator("button.tab", { hasText: "Companies" }).click();
    const indk = await openSection(page, "Industry & keywords");
    await addChip(indk, 2, ["fintech"]);

    await page.locator("button.clear-link", { hasText: "Clear all" }).click();

    const body = await captureCompanyCount(page, () =>
      page.getByRole("button", { name: /Check TAM/ }).click());
    expect(body.company.keywords).toEqual([]);
  });
});
