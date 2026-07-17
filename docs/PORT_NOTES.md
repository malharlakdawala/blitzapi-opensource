# QA / Port Notes — ICP Prospector (Python rebuild)

End-to-end QA log. "Nothing is called done until we've run it ourselves." All runs below are **live**
(real Blitz + Ollama Cloud + MillionVerifier), local backend on Supabase via Doppler, output to the
local `.xlsx` fallback (Google service-account JSON still pending — see Blockers).

## QA-1 — Progressive multi-chunk delivery (scale + full column coverage)
**Config:** titles `["CEO"]` (non-exact), country NL, goal 90, oversample 2 → raw cap 180 (forces ≥2 chunks),
force-fit `[Fintech, SaaS]`, social-proof fallback set. Colleagues/recovery off (bound cost).
**Result:** 2 chunks, 200 collected, delivered progressively (27 after chunk 1 → 38 after chunk 2).
Tabs: Passed_With_Email **38**, Passed_Without_Email 76, Failed_Without_Email 56, Manual_Review 5,
Recovery_Not_Sendable 25, Raw_Leads 200.

Verified:
- **Progressive append works live** — chunk 1 rows were written before chunk 2 was collected; `state.json`
  checkpointed cursor/counts/seen after each chunk (resume-safe).
- **All columns populate** — gender, cleaned title, company, website, `# of Employees` (e.g. 152728),
  industry, Force-Fit (Fintech/Fallback), email, Company Description (never blank), Social Proof,
  Department, B2B/B2C, Icebreaker.
- **Sendable integrity: 0 violations** across 38 rows — every Passed_With_Email row is
  `Sendable=True AND Verification=ok AND Domain Match=yes`.
- **ICP discrimination is semantic** — Failed reasons include "Role is within Office of the CEO,
  excluded per instructions", "Assistant role explicitly excluded".
- **Honest yield** — 38 sendable / 200 fetched is a real pass+verify rate, not an artificial collapse
  (the 900→100 fix: ICP-passed reported separately from sendable; Passed_Without_Email + Recovery
  tabs hold the rest).

## QA-2 — Full-feature (colleagues + recovery, exact titles)
**Config:** titles `[[CEO],[Founder]]` (exact), country NL, employee 11-50/51-200 (SMB), goal 6,
oversample 3, colleagues + recovery on, force-fit + social-proof map.
**Result:** 18 collected → Passed_With_Email 2, Passed_Without_Email 15, Recovery_Not_Sendable 1.

Verified:
- **Exact titles → clean precision** — no substring false positives (contrast QA-1 finding #1).
- **Colleagues are found** and Colleague 1–4 columns populate (name + title).
- **Recovery is fail-closed** — no email was promoted without an MV `ok`; no catch-all promotion.
- **Sendable emails** correct (blitz-sourced, MV-ok, domain-matched).

## Findings
1. **Non-exact title substring false positive** (QA-1). With `titles:["CEO"]` (non-exact), Blitz returns
   e.g. "Head of CEO Communications", and the deterministic containment matcher passes it (the target
   phrase appears as a substring; junior-guard doesn't catch "Head of … Communications"). This is
   **faithful to the n8n behavior**, and is the precision/recall trade-off at the heart of this project.
   **Mitigation:** use bracketed exact titles (`[CEO]`) for C-suite — QA-2 confirmed this is clean.
   *Not changed unilaterally* because tightening the matcher risks the exact over-filtering that caused
   the original 900→100 collapse; flagged for a client precision-vs-volume decision.
2. **Placeholder-company colleague noise** (QA-2) — **FIXED.** For leads whose company is a shared
   placeholder page ("Stealth Startup", "Self-Employed", "Freelance"), the colleague search (pinned by
   company LinkedIn URL) returned unrelated people. Added `is_placeholder_company()` guard that skips
   colleague enrichment for those pages (`app/colleagues.py`, test added). Real companies unaffected.

## ICP improvements from Tim/Brent sheet feedback (docs/ICP_Brent_Tim_Sheet_Feedback.md)
Mined the confirmed (✅) client comments and applied the ones not yet in the Python port:
1. **Drop non-commercial entities** (§4.3) — associations/foundations/NGOs/advocacy/federations/
   chambers of commerce (Vereniging Eigen Huis, Stichting FSSC, ZDHC…) now FAIL ICP with a clear
   reason. `icp.is_non_commercial_entity` (strong multi-language signals only; toggle
   `exclude_associations`, default on). Ambiguous words (institute/council/society/trust/alliance)
   deliberately NOT matched to avoid false drops.
2. **`Location` = person city → HQ city → full country NAME** (§1.3/§5.5) — "United Kingdom", never
   "GB" (Brent's mail-merge variable). `sheets._copy_ready_location` via the ISO→name map.
3. **Domain/Name match on recovered rows** (§3.A4) — already present in the port (`_recover_emails`
   sets domain_match/name_match/verification + sendable). Confirmed, no change.
4. **Surname-variant dedup** (§4.4) — "Hope Kitterman" == "Hope Kitterman-Sinac" at the same company
   (`_name_company_key`: first name + primary surname segment + company), deduped across chunks.
5. **Cap-N passed leads per company, keep most-senior + sendable first** (§4.5/§9) —
   `_apply_company_cap` (config `max_per_company`, default 5), counter in run state so it holds across
   chunks; **auto-disabled in domain mode** (user picked the companies). Over-cap passed leads dropped.

Live integration smoke (goal 3): all paths execute cleanly; Location renders copy-ready ("The Hague").

## Test suite
`pytest` — **51 passing** (icp, blitz body, industries, current-role, email audit, colleagues +
placeholder guard, clients/presets, progressive-output append/resume + enrichment fallbacks).

## Deploy readiness
- Artifacts added: `backend/Dockerfile`, `backend/.dockerignore`, `docker-compose.yml`,
  `wrangler.jsonc` (fixed to serve `frontend/dist`), runbook `docs/DEPLOY.md`.
- **Blocked on access (needs the user):** Hostinger VPS SSH; a Cloudflare account (`wrangler login` is
  interactive); the **Google service-account JSON** (until then output is the local `.xlsx` fallback,
  not a live Google Sheet, and blocklist tabs don't load). See `docs/DEPLOY.md` §4.
