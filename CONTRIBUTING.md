# Contributing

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
