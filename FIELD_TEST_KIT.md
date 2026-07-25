# ICP Prospector — Field Test Kit

Copy-paste each block into the matching field, then hit **Check TAM (audience size)** and watch the count move.
Everything is designed so you can verify: **list-splitting** (comma / newline / semicolon / tab), **name→code resolution**, **alias handling**, and **rejection of unknown values**.

- ✅ = should become chips / apply to the count
- ⛔ = should be **rejected** (red panel: "didn't match — not added"), NOT silently kept
- Paste into the field, press **Enter** (or just paste a list — it auto-splits)

Live app: https://salesboutiqueicp.arpit-945.workers.dev/

---

## People tab

### Job titles → Include titles
Plain comma list (✅ 3 chips):
```
Chief Marketing Officer, VP Marketing, Head of Growth
```
Semicolon list (✅ 3 chips):
```
Founder; Co-Founder; Owner
```
One-per-line (✅ 3 chips) — paste as-is:
```
VP Sales
VP Marketing
VP Product
```
Messy / double separators (✅ 4 chips, no blanks):
```
Manager,, Director;
Lead		Principal
```
Exact-match brackets (✅ kept literally, tick "Exact title match"):
```
[Chief Executive Officer], [Chief Financial Officer]
```

### Job titles → Exclude titles (✅)
```
assistant, intern, coordinator, consultant
```

### Person location → Countries
Full names → resolve to codes (✅ GB, NL, DE):
```
United Kingdom, Netherlands, Germany
```
Aliases → codes (✅ US, GB, NL, AE):
```
USA, UK, Holland, UAE
```
**Rejection test** (✅ UK/DE become chips, ⛔ Nordics + Atlantis rejected in red):
```
United Kingdom, Nordics, Atlantis, Germany
```
Pure junk (⛔ all rejected, none added):
```
Wakanda, Narnia, Middle Earth
```

### Person location → Countries (exclude) (✅)
```
United States, Canada
```

### Person location → Cities (✅ — live Blitz filter, count drops)
```
Amsterdam, Rotterdam, The Hague
```

### Person location → Min LinkedIn connections (✅ number)
```
500
```

### Company size → Exact headcount
- min: `11`  max: `1000`  (✅ stricter — count uses actual headcount)
- Or tick the **LinkedIn size bracket** chips (51-200, 201-500…) — looser, larger count
- Ticking **both** shows the amber "narrows to both" warning

### Industry → Include industries
Exact names (✅ apply, green "map to Blitz"):
```
Software Development, Marketing Services, Financial Services
```
Aliases resolve (✅ saas→Software Development, etc.):
```
saas, fintech
```
**Rejection test** (⛔ made-up industry rejected in red):
```
Software Development, Underwater Basket Weaving
```

### Industry → Exclude industries (✅)
```
Gambling & Casinos, Tobacco Manufacturing
```

### Company details → Keywords (include) (✅ live filter)
```
fintech, payments, api
```

### Company details → Keywords (exclude) (✅ live filter, count drops)
```
crypto, gaming, blockchain
```

### Company details → Company name (include) (✅)
```
Google, Microsoft, Stripe
```

### Company details → Company name (exclude) (✅)
```
Amazon, Meta
```

### Company type (chips) → tick e.g. **Privately Held** (✅ count drops sharply)

### Founded year → from `2010` to `2024` (✅)

### HQ / Company location → HQ countries (✅ GB, DE resolve):
```
United Kingdom, Germany
```

### Min LinkedIn followers (✅ number)
```
1000
```

---

## A quick end-to-end sanity run (People)
Paste these together, then **Check TAM**, then **Preview matches**:

1. Include titles:
```
[Chief Marketing Officer], VP Marketing, Head of Demand Generation
```
2. Countries:
```
United Kingdom, Netherlands, Germany
```
3. Industries (include):
```
Software Development, Marketing Services
```
4. Tick seniority **C-Team** + **VP**

**Expect:** count updates on each change; Preview shows the header
`N leads loaded of M matching`, with LinkedIn avatars + a Tenure column.

---

## Companies tab
- **Industries (include):** `Software Development, Financial Services`
- **Keywords (include):** `fintech, payments`
- **Company name (include):** `Stripe, Adyen`
- **HQ countries:** `United Kingdom, Germany`  (name→code)
- Then **Check TAM** → company count.

## Company Staff tab
- **Company:** paste a domain and hit **Resolve domain → company**:
```
stripe.com
```
  (✅ resolves to `https://www.linkedin.com/company/stripe`, fills the field)
- Tick seniority / function, then **Search**.

## Waterfall ICP tab
- **Target company LinkedIn URLs** (one per line):
```
https://www.linkedin.com/company/stripe
https://www.linkedin.com/company/adyen
```
- **Tier 1 → Include titles:** `CMO, VP Marketing`
- **Tier 2 → Include titles:** `Head of Marketing, Marketing Manager`
- Keep **Enrich verified emails** + **Add industry + exact company size** ticked, then **Run waterfall**.

## Lookups tab (each card runs on its own)
- **Email finder / Phone finder:** a LinkedIn profile URL
- **Reverse email:** `jane@acme.com`
- **Company enrichment / Headcount by country:** `https://www.linkedin.com/company/stripe`
- **Domain ⇄ LinkedIn:** `acme.com` (→ LinkedIn) and a company URL (→ domain)

---

## Fields that do NOT change TAM (by design — not a bug)
Blitz has **no server-side filter** for these, so they can't move the TAM count. They're checked
**per-lead** during Preview / Pull instead, and you gauge their impact with the sampler buttons:

| Toggle | Why TAM doesn't move | How to gauge it |
|---|---|---|
| **Only current role** | current-vs-past role is per-lead | **📐 Title-match** (samples ~50 → % current-role) |
| **New in role** (tenure) | job start-date is per-lead | **🗓 Tenure** (samples ~50 → % new-in-role) |
| **Blocklist / DNC** | client exclusion, not a Blitz filter | Preview (“N blocked”) + **Dropped: blocklist** funnel tile on a Pull |

So if you tick/untick **Only current role** and TAM stays the same — that's correct. Run **📐 Title-match**
to see the real effect, or run a small Pull and check the funnel.

### What "working" looks like
- Every list field splits on **comma, newline, semicolon, and tab** (paste an Excel column — it splits).
- **Countries & industries** resolve names→Blitz values and **reject** unknowns in a red panel (never keep raw junk).
- **Check TAM** count changes on every applied filter; **post-fetch** tags are gone (cities & keyword-exclude are live).
- **Clear all** (top of each filter panel) wipes that tab's filters in one click.
