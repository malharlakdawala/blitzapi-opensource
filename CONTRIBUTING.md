# Contributing

Thanks for considering a contribution to BlitzProspector! This project runs on outside contributions
— filters, verifier providers, export profiles, and bug fixes are all welcome. Participation is
governed by the `CODE_OF_CONDUCT.md`.

## Reporting bugs / requesting features

Use the [issue tracker](https://github.com/malharlakdawala/blitzapi-opensource/issues) — the bug
report and feature request templates will prompt you for what's needed. Check open issues first,
especially anything tagged
[`good first issue`](https://github.com/malharlakdawala/blitzapi-opensource/issues?q=is%3Aissue+is%3Aopen+label%3A%22good+first+issue%22)
or [`help wanted`](https://github.com/malharlakdawala/blitzapi-opensource/issues?q=is%3Aissue+is%3Aopen+label%3A%22help+wanted%22),
in case something's already in flight.

## Development setup

Backend (FastAPI):
```bash
cd backend
python -m venv .venv && . .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                            # fill in BLITZ_API_KEY at minimum
uvicorn app.main:app --reload --port 8000
```

Frontend (React + Vite), run separately in dev mode against the backend above:
```bash
cd frontend
npm install
npm run dev                                     # http://localhost:5173, proxies to :8000
```

Run the test suite before submitting a PR:
```bash
cd backend && pytest -q
```

## Submitting a pull request

CI (`.github/workflows/ci.yml`) runs the backend test suite and a frontend build on every PR — make
sure both pass locally first. Fill in the PR template (what changed, how you tested it, and link the
issue it closes if there is one); small, focused PRs are easier to review than large ones.

## Adding a new email-verification provider

Email verification is pluggable (`backend/app/verifiers/`). To add a provider:

1. Create `backend/app/verifiers/<yourprovider>.py` with a class implementing
   `EmailVerifier` (`backend/app/verifiers/base.py`):
   - `async def verify(self, email: str) -> dict` — returns
     `{"email", "result", "quality", "sendable_mv"}`. Fail closed: a transport/HTTP
     error should map to a non-sendable result, never a false "ok".
   - `async def verify_many(self, emails: list[str]) -> dict[str, dict]` — per-email
     results keyed by email.
2. Register it in `backend/app/verifiers/__init__.py`'s `_REGISTRY` dict under a short
   lowercase key (e.g. `"yourprovider"`).
3. Set `EMAIL_VERIFIER_PROVIDER=yourprovider` (and any provider-specific API key/env
   vars your class reads via `app.config.get_settings()`) to select it.

With no provider configured (`MV_API_KEY` unset and `EMAIL_VERIFIER_PROVIDER` unset),
`get_verifier()` returns a `NoopVerifier` — every email comes back `result: "unknown"`,
`sendable_mv: False`, and no outbound HTTP request is made.

## Adding a new CRM export profile

Column-mapped exports (Instantly/Smartlead/HubSpot-style CSV imports) are a plain dict registry in
`backend/app/export_profiles.py` — no code changes needed elsewhere on the backend. To add one:

1. Add an entry to `PROFILES` in `backend/app/export_profiles.py`: keys are the target column names
   your CRM expects on import, values are an ordered list of source keys to pull from (rows can come
   from either the canonical workbook headers, e.g. `"First Name"`, or the raw Blitz field names,
   e.g. `"first_name"` — list both so the profile works from either call site).
2. Add a matching entry to `LABELS` (used for logging/messages).
3. Add it to `EXPORT_PROFILES` in `frontend/src/modes.jsx` (`{ value: "yourcrm", label: "Your CRM" }`)
   so it shows up in the export dropdown.

That's it — `/api/export/csv?profile=yourcrm` and `/api/export/xlsx?profile=yourcrm` pick it up
automatically via the registry.

## Filter field reference

Every search filter the UI exposes, mapped from the Apollo-style concept to the Blitz API wire
field, the internal model field, and where it's applied. Useful when adding a new filter or
debugging why one isn't narrowing results as expected. `model` = `app/models.py`, `body` =
`app/blitz.py`, `post-fetch` = filtered client-side after the Blitz response comes back, `UI` =
`frontend/src`.

### Person filters

| Concept | Blitz wire | model field | body | post-fetch | UI |
|---|---|---|---|---|---|
| Job titles (include) | `people.job_title.include` | `person.titles` | ✅ | — | ✅ |
| Job titles (exclude) | `people.job_title.exclude` | `person.titles_exclude` | ✅ | — | ✅ Advanced |
| Exact-title match | `[brackets]` | `person.titles_exact` | ✅ | — | ✅ Advanced |
| Search in headline | `…include_linkedin_headline` | `person.include_headline` | ✅ | — | ✅ Advanced |
| Seniority / level | `people.job_level` | `person.job_levels` | ✅ | — | ✅ |
| Department / function | `people.job_function` | `person.job_functions` | ✅ | — | ✅ |
| Person country (incl) | `people.location.country_code` | `person.countries` | ✅ | ✅ safety | ✅ |
| Person country (excl) | subtracted from set | `person.countries_exclude` | ✅ | — | ✅ Advanced |
| Person city | `people.location.city` | `person.cities` | ✅ | ✅ | ✅ |
| Continent | `people.location.continent` | `person.continents` | ✅ | — | ✅ Advanced |
| Sales region | `people.location.sales_region` | `person.sales_regions` | ✅ | — | ✅ Advanced |
| Min connections | `people.min_connections` | `person.min_connections` | ✅ | — | ✅ Advanced |

### Company filters

| Concept | Blitz wire | model field | body | post-fetch | UI |
|---|---|---|---|---|---|
| Industry (include) | `company.industry.include` | `company.industries` | ✅ (+alias) | — | ✅ (530-search) |
| Industry (exclude) | `company.industry.exclude` | `company.industries_exclude` | ✅ | — | ✅ Advanced |
| Employee range (bucket) | `company.employee_range` | `company.employee_ranges` | ✅ | — | ✅ |
| Exact employee count | `company.employee_count{min,max}` | `company.employee_count` | ✅ | ✅ | ✅ Advanced |
| Founded year | `company.founded_year{min,max}` | `company.founded_year` | ✅ | — | ✅ Advanced |
| Keywords (include) | `company.keywords.include` | `company.keywords` | ✅ | — | ✅ |
| Keywords (exclude) | — (client-side) | `company.keywords_exclude` | — | ✅ | ✅ Advanced |
| Company name (include) | `company.name.include` | `company.names` | ✅ | — | ✅ Advanced |
| Company name (exclude) | `company.name.exclude` | `company.names_exclude` | ✅ | — | ✅ Advanced |
| Company type (include) | `company.type.include` | `company.types` | ✅ | — | ✅ |
| Company type (exclude) | `company.type.exclude` | `company.types_exclude` | ✅ | — | ✅ Advanced |
| Min LinkedIn followers | `company.min_linkedin_followers` | `company.min_followers` | ✅ | — | ✅ Advanced |
| Website traffic tier | `company.web_traffic{min,max}` | `company.web_traffic_tier` | ✅ | — | ✅ Advanced |
| Company LinkedIn URLs | `company.linkedin_url[]` (≤50 shard) | `company.linkedin_urls` | ✅ | — | ✅ Advanced |
| Company website domains | resolve → `company.linkedin_url` | `company.website_domains` | ✅ (via resolve) | — | ✅ |
| HQ country | `company.hq.country_code` | `company.hq_countries` | ✅ | — | ✅ Advanced |
| HQ city | `company.hq.city.include` | `company.hq_cities` | ✅ | — | ✅ Advanced |
| HQ sales region | `company.hq.sales_region` | `company.hq_sales_regions` | ✅ | — | ✅ Advanced |
| HQ continent | `company.hq.continent` | `company.hq_continents` | ✅ | — | ✅ Advanced |

### Run-level options (not Blitz filters)
`goal`, `oversample`, `campaign_name`, `skip_used`, `reveal_emails`, `enrich_company`,
`enrich_colleagues`, `only_current_role`, `nlp_icp` (→ `/api/parse`).

### Blitz hard limits handled
`max_results ≤ 50` (paginated) · `company.linkedin_url ≤ 50` (sharded) · industry enum (530
values) + comma→semicolon + alias resolution · person geo is the nested
`people.location.country_code`.
