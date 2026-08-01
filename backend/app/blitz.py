"""BlitzAPI client + search-body builder.

Ports the load-bearing behaviour of an earlier `server.js`/`blitzCall` implementation:
- header auth `x-api-key`
- shared rate limiter (4 concurrent / 260 ms ~= 3.8 req/s) + retry/backoff on 429/5xx
- `max_results` <= 50, cursor pagination
- `company.linkedin_url` <= 50 items (caller shards)
- industry comma->semicolon remap + enum validation (industries.py)
- person geography as the NESTED people.location.country_code
"""
from __future__ import annotations

import asyncio
from typing import Any, Optional

import httpx

from .config import get_effective_settings
from .industries import resolve as resolve_industries
from .models import SearchFilter, resolve_country

MAX_RESULTS = 50            # hard Blitz cap; 422 if exceeded
MAX_COMPANY_URLS = 50       # hard Blitz cap on company.linkedin_url array


class BlitzError(Exception):
    def __init__(self, status: Optional[int], message: str):
        self.status = status
        super().__init__(message)


class _RateLimiter:
    """~3.8 req/s, max 4 concurrent — mirrors the Blitz API's own rate limit."""

    def __init__(self, max_concurrent: int = 5, min_gap: float = 0.21):   # ~4.7 req/s (Blitz cap 5/s)
        self._sem = asyncio.Semaphore(max_concurrent)
        self._min_gap = min_gap
        self._lock = asyncio.Lock()
        self._next = 0.0

    async def __aenter__(self):
        await self._sem.acquire()
        async with self._lock:
            loop = asyncio.get_event_loop()
            now = loop.time()
            wait = max(0.0, self._next - now)
            self._next = max(now, self._next) + self._min_gap
        if wait:
            await asyncio.sleep(wait)
        return self

    async def __aexit__(self, *exc):
        self._sem.release()


class BlitzClient:
    def __init__(self, api_key: Optional[str] = None, base_url: Optional[str] = None):
        s = get_effective_settings()
        self.api_key = api_key or s.blitz_api_key
        self.base_url = (base_url or s.blitz_base_url).rstrip("/")
        self._limiter = _RateLimiter()
        self._client = httpx.AsyncClient(
            timeout=httpx.Timeout(30.0),
            headers={"x-api-key": self.api_key, "Content-Type": "application/json"},
        )

    async def aclose(self):
        await self._client.aclose()

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        await self.aclose()

    async def _request(self, method: str, path: str, body: Optional[dict] = None, tries: int = 4) -> dict:
        """Rate-limited Blitz call with retry/backoff on 429/5xx (4xx surfaced, not retried).
        Shared by POST (`_call`) and GET (`_get`) so every endpoint gets the same limiter + retry."""
        url = f"{self.base_url}/{path.lstrip('/')}"
        last: Optional[Exception] = None
        for attempt in range(1, tries + 1):
            try:
                async with self._limiter:
                    resp = await self._client.request(method, url, json=body if body is not None else None)
                if resp.status_code == 429 or resp.status_code >= 500:
                    raise BlitzError(resp.status_code, f"Blitz {resp.status_code}: {resp.text[:200]}")
                if resp.status_code >= 400:
                    # 4xx (e.g. 422 = param error / package not enabled) is deterministic — surface it
                    raise BlitzError(resp.status_code, f"Blitz {resp.status_code}: {resp.text[:300]}")
                return resp.json()
            except (httpx.TransportError, BlitzError) as e:
                last = e
                status = getattr(e, "status", None)
                if status is not None and 400 <= status < 500 and status != 429:
                    raise
                if attempt < tries:
                    await asyncio.sleep(1.5 * attempt)
        raise BlitzError(None, f"Blitz call failed after {tries} tries: {last}")

    async def _call(self, path: str, body: dict, tries: int = 4) -> dict:
        return await self._request("POST", path, body, tries)

    async def _get(self, path: str, tries: int = 2) -> dict:
        return await self._request("GET", path, None, tries)

    # ---------------------------------------------------------------- body builder
    @staticmethod
    def build_people_body(f: SearchFilter, *, max_results: int = MAX_RESULTS,
                          cursor: Optional[str] = None,
                          company_url_shard: Optional[list[str]] = None) -> dict:
        p, c = f.person, f.company
        people: dict[str, Any] = {}

        jt: dict[str, Any] = {}
        inc = [_bracket(t) if p.titles_exact else t for t in p.titles]
        exc = [_bracket(t) if p.titles_exact else t for t in p.titles_exclude]
        if inc:
            jt["include"] = inc
        if exc:
            jt["exclude"] = exc
        if jt and p.include_headline:
            jt["include_linkedin_headline"] = True
        if jt:
            people["job_title"] = jt
        if p.job_levels:
            people["job_level"] = p.job_levels
        if p.job_functions:
            people["job_function"] = p.job_functions
        if p.min_connections:
            people["min_connections"] = p.min_connections
        if p.education or p.education_exclude:
            edu: dict[str, Any] = {}
            if p.education:
                edu["include"] = p.education
            if p.education_exclude:
                edu["exclude"] = p.education_exclude
            people["education"] = edu
        loc: dict[str, Any] = {}
        countries = [cc for x in p.countries if (cc := resolve_country(x))]     # name/alias -> ISO-2; drop unknowns
        excl = {cc for x in p.countries_exclude if (cc := resolve_country(x))}
        countries = [cc for cc in countries if cc not in excl]        # subtract excludes
        if countries:
            loc["country_code"] = countries                          # NESTED — the correct shape
        if p.cities:
            loc["city"] = p.cities
        if p.sales_regions:
            loc["sales_region"] = p.sales_regions
        if p.continents:
            loc["continent"] = p.continents
        if loc:
            people["location"] = loc

        company = _build_company_filter(c, company_url_shard)

        body: dict[str, Any] = {"max_results": min(max_results, MAX_RESULTS)}
        if people:
            body["people"] = people
        if company:
            body["company"] = company
        if cursor:
            body["cursor"] = cursor
        return body

    async def search_people(self, f: SearchFilter, *, max_results: int = MAX_RESULTS,
                            cursor: Optional[str] = None,
                            company_url_shard: Optional[list[str]] = None) -> dict:
        body = self.build_people_body(f, max_results=max_results, cursor=cursor,
                                      company_url_shard=company_url_shard)
        return await self._call("search/people", body)

    async def count_people(self, f: SearchFilter) -> int:
        """TAM check: 1 result, read total_results. Handles >50 company-URL lists by summing shards."""
        shards = _shard(f.company.linkedin_urls, MAX_COMPANY_URLS) or [None]
        total = 0
        for shard in shards:
            resp = await self.search_people(f, max_results=1, company_url_shard=shard)
            total += int(resp.get("total_results") or 0)
        return total

    async def enrich_email(self, person_linkedin_url: str) -> dict:
        return await self._call("enrichment/email", {"person_linkedin_url": person_linkedin_url}, tries=2)

    async def enrich_company(self, company_linkedin_url: str) -> dict:
        return await self._call("enrichment/company", {"company_linkedin_url": company_linkedin_url}, tries=2)

    async def domain_to_linkedin(self, domain: str) -> dict:
        return await self._call("enrichment/domain-to-linkedin", {"domain": domain}, tries=2)

    async def search_companies(self, name: str, *, max_results: int = 25) -> list[dict]:
        """Company search by name (used by the domain resolver's fallback path)."""
        body = {"max_results": min(max_results, MAX_RESULTS),
                "company": {"name": {"include": [name]}}}
        r = await self._call("search/companies", body, tries=2)
        return r.get("results") or []

    # ---------------------------------------------------------------- Companies mode
    async def search_companies_filtered(self, f: SearchFilter, *, max_results: int = MAX_RESULTS,
                                        cursor: Optional[str] = None) -> dict:
        """Firmographic company search. CRITICAL: filters MUST nest under `company` (top-level
        firmographics are silently ignored by Blitz). Reuses `_build_company_filter`."""
        body: dict[str, Any] = {"max_results": min(max_results, MAX_RESULTS),
                                "company": _build_company_filter(f.company, None)}
        if cursor:
            body["cursor"] = cursor
        return await self._call("search/companies", body)

    async def count_companies(self, f: SearchFilter) -> int:
        resp = await self.search_companies_filtered(f, max_results=1)
        return int(resp.get("total_results") or 0)

    # ---------------------------------------------------------------- Company Staff (employee finder)
    async def employee_finder(self, *, company_linkedin_url: str, job_level: Optional[list] = None,
                              job_function: Optional[list] = None, country_code: Optional[list] = None,
                              sales_region: Optional[list] = None, min_connections_count: Optional[int] = None,
                              max_results: int = MAX_RESULTS, page: int = 1) -> dict:
        """Staff at a company. PAGE-based pagination (page/total_pages), NOT cursor."""
        body: dict[str, Any] = {"company_linkedin_url": company_linkedin_url,
                                "max_results": min(max_results, MAX_RESULTS), "page": max(1, page)}
        if job_level:
            body["job_level"] = job_level
        if job_function:
            body["job_function"] = job_function
        if country_code:
            codes = [rc for x in country_code if (rc := resolve_country(x))]
            if codes:
                body["country_code"] = codes
        if sales_region:
            body["sales_region"] = sales_region
        if min_connections_count:
            body["min_connections_count"] = min_connections_count
        return await self._call("search/employee-finder", body)

    # ---------------------------------------------------------------- Waterfall ICP
    async def waterfall_icp(self, *, company_linkedin_url: str, cascade: list[dict],
                            max_results: int = MAX_RESULTS) -> dict:
        """Tiered decision-maker cascade for ONE company. cascade = ordered
        [{include_title:[], exclude_title:[], include_headline_search:bool}]."""
        body = {"company_linkedin_url": company_linkedin_url,
                "cascade": cascade, "max_results": min(max_results, MAX_RESULTS)}
        return await self._call("search/waterfall-icp-keyword", body)

    # ---------------------------------------------------------------- one-off enrichment
    async def enrich_phone(self, person_linkedin_url: str) -> dict:
        return await self._call("enrichment/phone", {"person_linkedin_url": person_linkedin_url}, tries=2)

    async def enrichment(self, kind: str, body: dict) -> dict:
        """Thin dispatcher for the Lookups tools: /v2/enrichment/{kind}."""
        return await self._call(f"enrichment/{kind}", body, tries=2)

    async def account_key_info(self) -> dict:
        """Plan + remaining credits + rate limit (GET)."""
        return await self._get("account/key-info")


# ---------------------------------------------------------------- helpers
def _bracket(t: str) -> str:
    t = t.strip()
    return t if (t.startswith("[") and t.endswith("]")) else f"[{t}]"


def _shard(items: list[str], size: int) -> list[list[str]]:
    return [items[i:i + size] for i in range(0, len(items), size)] if items else []


def _build_company_filter(c, company_url_shard: Optional[list[str]]) -> dict:
    company: dict[str, Any] = {}
    if c.employee_ranges:
        company["employee_range"] = c.employee_ranges
    if c.employee_count.min is not None or c.employee_count.max is not None:
        ec = {}
        if c.employee_count.min is not None:
            ec["min"] = c.employee_count.min
        if c.employee_count.max is not None:
            ec["max"] = c.employee_count.max
        company["employee_count"] = ec
    if c.founded_year.min is not None or c.founded_year.max is not None:
        fy = {}
        if c.founded_year.min is not None:
            fy["min"] = c.founded_year.min
        if c.founded_year.max is not None:
            fy["max"] = c.founded_year.max
        company["founded_year"] = fy

    ind_inc, _ = resolve_industries(c.industries)
    ind_exc, _ = resolve_industries(c.industries_exclude)
    if ind_inc or ind_exc:
        ind: dict[str, Any] = {}
        if ind_inc:
            ind["include"] = ind_inc
        if ind_exc:
            ind["exclude"] = ind_exc
        company["industry"] = ind

    if c.keywords or c.keywords_exclude:
        kw: dict[str, Any] = {}
        if c.keywords:
            kw["include"] = c.keywords
        if c.keywords_exclude:
            kw["exclude"] = c.keywords_exclude          # LIVE Blitz filter (company.keywords.exclude)
        company["keywords"] = kw
    if c.names or c.names_exclude:
        nm: dict[str, Any] = {}
        if c.names:
            nm["include"] = c.names
        if c.names_exclude:
            nm["exclude"] = c.names_exclude
        company["name"] = nm
    if c.types or c.types_exclude:
        t: dict[str, Any] = {}
        if c.types:
            t["include"] = c.types
        if c.types_exclude:
            t["exclude"] = c.types_exclude
        company["type"] = t
    if c.min_followers:
        company["min_linkedin_followers"] = c.min_followers

    # --- min/max range fields (Blitz {min,max}); only emit provided bounds ---
    def _mm(mm) -> dict:
        d: dict[str, Any] = {}
        if mm.min is not None:
            d["min"] = mm.min
        if mm.max is not None:
            d["max"] = mm.max
        return d
    # --- include/exclude list fields (Blitz {include,exclude}) ---
    def _ie(inc: list, exc: list) -> dict:
        d: dict[str, Any] = {}
        if inc:
            d["include"] = inc
        if exc:
            d["exclude"] = exc
        return d

    if _mm(c.revenue):
        company["revenue"] = _mm(c.revenue)
    if _mm(c.ad_spend):
        company["ad_spend"] = _mm(c.ad_spend)
    if _mm(c.total_funding):
        company["total_funding"] = _mm(c.total_funding)
    if _mm(c.last_funding_year):
        company["last_funding_year"] = _mm(c.last_funding_year)
    if _ie(c.naics_codes, c.naics_exclude):
        company["naics_code"] = _ie(c.naics_codes, c.naics_exclude)
    if _ie(c.sic_codes, c.sic_exclude):
        company["sic_code"] = _ie(c.sic_codes, c.sic_exclude)
    if _ie(c.funding_types, c.funding_types_exclude):
        company["last_funding_type"] = _ie(c.funding_types, c.funding_types_exclude)
    if _ie(c.lead_investors, c.lead_investors_exclude):
        company["lead_investors"] = _ie(c.lead_investors, c.lead_investors_exclude)

    # Estimated web traffic: explicit min/max wins; else the tier preset.
    wt = _mm(c.web_traffic)
    if not wt:
        tier = (c.web_traffic_tier or "").lower()
        _wt = {"low": {"max": 50000}, "medium": {"min": 50000, "max": 500000}, "high": {"min": 500000}}
        wt = _wt.get(tier, {})
    if wt:
        company["web_traffic"] = wt

    urls = company_url_shard if company_url_shard is not None else c.linkedin_urls
    if urls:
        company["linkedin_url"] = urls[:MAX_COMPANY_URLS]

    hq: dict[str, Any] = {}
    if c.hq_countries:
        hq_codes = [rc for x in c.hq_countries if (rc := resolve_country(x))]
        if hq_codes:
            hq["country_code"] = hq_codes
    if c.hq_states:
        hq["state"] = {"include": c.hq_states}
    if c.hq_cities:
        hq["city"] = {"include": c.hq_cities}
    if c.hq_sales_regions:
        hq["sales_region"] = c.hq_sales_regions
    if c.hq_continents:
        hq["continent"] = c.hq_continents
    if hq:
        company["hq"] = hq
    return company


def shard_company_urls(urls: list[str]) -> list[list[str]]:
    return _shard(urls, MAX_COMPANY_URLS)
