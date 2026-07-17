# Filter checklist — Apollo ↔ Blitz ↔ our app

Every filter from the old n8n ICP form **and** Apollo's people/company search, mapped to the Blitz
wire format and to our layers. Status verified 2026-07-17 (live counts reduce sensibly per field).

Legend: ✅ implemented & live-tested · model = `app/models.py` · body = `app/blitz.py` · UI = frontend.

## Person filters

| Apollo / n8n field | Blitz wire | model field | body | post-fetch | UI |
|---|---|---|---|---|---|
| Job titles (include) | `people.job_title.include` | `person.titles` | ✅ | — | ✅ |
| Job titles (exclude) | `people.job_title.exclude` | `person.titles_exclude` | ✅ | — | ✅ |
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

## Company filters

| Apollo / n8n field | Blitz wire | model field | body | post-fetch | UI |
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

## Run-level (not Blitz filters)
`goal`, `oversample`, `campaign_name`, `client`, `client_blocklists` (sheet tabs), `skip_used`,
`reveal_emails`, `enrich_company`, `enrich_colleagues`, `only_current_role`, `nlp_icp` (→ /api/parse),
`forcefit_industries`, `social_proof_map`, `social_proof_fallback`.

## Blitz hard limits handled
`max_results ≤ 50` (paginate) · `company.linkedin_url ≤ 50` (shard) · industry enum (530) + comma→semicolon + alias · person geo is the NESTED `people.location.country_code`.
