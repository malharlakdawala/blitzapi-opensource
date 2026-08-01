"""Every filter in SearchFilter must reach the Blitz request body.

The existing test_blitz_body.py spot-checks ~8 behaviours. This one sets EVERY field at once and
asserts each lands, so a filter that the UI offers but the body builder never emits (a silent
no-op — the search just quietly ignores it) fails here instead of shipping.
"""
from __future__ import annotations

import pytest

from app.blitz import BlitzClient
from app.models import SearchFilter

FULL = {
    "person": {
        "titles": ["Chief Revenue Officer"],
        "titles_exclude": ["Intern"],
        "titles_exact": False,
        "include_headline": True,
        "job_levels": ["VP"],
        "job_functions": ["Engineering"],
        "countries": ["US"],
        "cities": ["Austin"],
        "sales_regions": ["EMEA"],
        "continents": ["Europe"],
        "min_connections": 500,
        "education": ["Stanford"],
        "education_exclude": ["Bootcamp"],
    },
    "company": {
        "employee_ranges": ["11-50"],
        "employee_count": {"min": 10, "max": 200},
        "founded_year": {"min": 2010, "max": 2024},
        "industries": ["Software Development"],
        "industries_exclude": ["Banking"],
        "keywords": ["fintech"],
        "keywords_exclude": ["crypto"],
        "names": ["Acme"],
        "names_exclude": ["Globex"],
        "types": ["Privately Held"],
        "types_exclude": ["Nonprofit"],
        "web_traffic": {"min": 50000, "max": 900000},
        "revenue": {"min": 1_000_000, "max": 50_000_000},
        "ad_spend": {"min": 1000, "max": 75000},
        "naics_codes": ["541511"],
        "naics_exclude": ["722513"],
        "sic_codes": ["7372"],
        "sic_exclude": ["5812"],
        "total_funding": {"min": 500000, "max": 90_000_000},
        "last_funding_year": {"min": 2020, "max": 2025},
        "funding_types": ["Series A"],
        "funding_types_exclude": ["Seed"],
        "lead_investors": ["Sequoia"],
        "lead_investors_exclude": ["SoftBank"],
        "min_followers": 1000,
        "linkedin_urls": ["https://www.linkedin.com/company/acme"],
        "hq_countries": ["DE"],
        "hq_states": ["California"],
        "hq_cities": ["Berlin"],
        "hq_sales_regions": ["APAC"],
        "hq_continents": ["Asia"],
    },
}


@pytest.fixture(scope="module")
def body() -> dict:
    return BlitzClient.build_people_body(SearchFilter(**FULL))


@pytest.fixture(scope="module")
def people(body) -> dict:
    return body["people"]


@pytest.fixture(scope="module")
def company(body) -> dict:
    return body["company"]


# ---------------------------------------------------------------- people
def test_job_title_include_exclude_and_headline(people):
    assert people["job_title"]["include"] == ["Chief Revenue Officer"]
    assert people["job_title"]["exclude"] == ["Intern"]
    assert people["job_title"]["include_linkedin_headline"] is True


@pytest.mark.parametrize("key,expected", [
    ("job_level", ["VP"]),
    ("job_function", ["Engineering"]),
    ("min_connections", 500),
])
def test_simple_person_fields(people, key, expected):
    assert people[key] == expected


@pytest.mark.parametrize("key,expected", [
    ("country_code", ["US"]),
    ("city", ["Austin"]),
    ("sales_region", ["EMEA"]),
    ("continent", ["Europe"]),
])
def test_person_location_is_nested(people, key, expected):
    assert people["location"][key] == expected


def test_person_education(people):
    assert people["education"] == {"include": ["Stanford"], "exclude": ["Bootcamp"]}


# ---------------------------------------------------------------- company
@pytest.mark.parametrize("key,expected", [
    ("employee_range", ["11-50"]),
    ("employee_count", {"min": 10, "max": 200}),
    ("founded_year", {"min": 2010, "max": 2024}),
    ("revenue", {"min": 1_000_000, "max": 50_000_000}),
    ("ad_spend", {"min": 1000, "max": 75000}),
    ("total_funding", {"min": 500000, "max": 90_000_000}),
    ("last_funding_year", {"min": 2020, "max": 2025}),
    ("web_traffic", {"min": 50000, "max": 900000}),
    ("min_linkedin_followers", 1000),
    ("linkedin_url", ["https://www.linkedin.com/company/acme"]),
])
def test_scalar_and_range_company_fields(company, key, expected):
    assert company[key] == expected


@pytest.mark.parametrize("key,inc,exc", [
    ("keywords", ["fintech"], ["crypto"]),
    ("name", ["Acme"], ["Globex"]),
    ("type", ["Privately Held"], ["Nonprofit"]),
    ("naics_code", ["541511"], ["722513"]),
    ("sic_code", ["7372"], ["5812"]),
    ("last_funding_type", ["Series A"], ["Seed"]),
    ("lead_investors", ["Sequoia"], ["SoftBank"]),
])
def test_include_exclude_company_fields(company, key, inc, exc):
    assert company[key] == {"include": inc, "exclude": exc}


def test_industry_resolves_through_the_enum(company):
    assert company["industry"]["include"] == ["Software Development"]
    assert company["industry"]["exclude"] == ["Banking"]


@pytest.mark.parametrize("key,expected", [
    ("country_code", ["DE"]),
    ("state", {"include": ["California"]}),
    ("city", {"include": ["Berlin"]}),
    ("sales_region", ["APAC"]),
    ("continent", ["Asia"]),
])
def test_company_hq_is_nested(company, key, expected):
    assert company["hq"][key] == expected


# ---------------------------------------------------------------- guards
def test_no_filter_is_silently_dropped(body):
    """Belt-and-braces: count the top-level knobs so adding a model field without wiring it into
    the body builder is noticed here, not by a user whose filter quietly did nothing."""
    expected_company_keys = {
        "employee_range", "employee_count", "founded_year", "industry", "keywords", "name", "type",
        "revenue", "ad_spend", "total_funding", "last_funding_year", "naics_code", "sic_code",
        "last_funding_type", "lead_investors", "min_linkedin_followers", "web_traffic",
        "linkedin_url", "hq",
    }
    assert expected_company_keys <= set(body["company"]), \
        f"missing from Blitz body: {expected_company_keys - set(body['company'])}"

    expected_people_keys = {"job_title", "job_level", "job_function", "min_connections",
                           "education", "location"}
    assert expected_people_keys <= set(body["people"]), \
        f"missing from Blitz body: {expected_people_keys - set(body['people'])}"


def test_web_traffic_tier_is_used_only_when_no_explicit_range():
    tiered = SearchFilter(**{**FULL, "company": {**FULL["company"], "web_traffic": {}, "web_traffic_tier": "high"}})
    assert BlitzClient.build_people_body(tiered)["company"]["web_traffic"] == {"min": 500000}

    both = SearchFilter(**{**FULL, "company": {**FULL["company"], "web_traffic_tier": "low"}})
    assert BlitzClient.build_people_body(both)["company"]["web_traffic"] == {"min": 50000, "max": 900000}, \
        "an explicit min/max must win over the tier preset"


def test_partial_ranges_emit_only_the_provided_bound():
    f = SearchFilter(**{**FULL, "company": {**FULL["company"], "revenue": {"min": 5000}}})
    assert BlitzClient.build_people_body(f)["company"]["revenue"] == {"min": 5000}


# ---------------------------------------------------------------- no phantom filters
@pytest.mark.parametrize("model,field", [
    ("CompanyFilter", "website_domains"),
    ("SearchFilter", "emp_min"),
    ("SearchFilter", "emp_max"),
])
def test_removed_no_op_filters_stay_gone(model, field):
    """These were declared in the schema (so they showed up in /docs as real filters) but nothing
    ever read them — an API caller filtering on them got a silently unfiltered search. Don't let
    them come back without an implementation."""
    import app.models as m
    assert field not in getattr(m, model).model_fields, (
        f"{model}.{field} is back in the schema — either wire it into blitz.py's body builder "
        f"or leave it out, but do not advertise a filter that does nothing."
    )


def test_unknown_filter_keys_are_ignored_not_fatal():
    """Old saved presets may still carry the removed keys; loading one must not explode."""
    f = SearchFilter(**{**FULL, "emp_min": 5, "emp_max": 10,
                        "company": {**FULL["company"], "website_domains": ["acme.com"]}})
    assert BlitzClient.build_people_body(f)["company"]["employee_count"] == {"min": 10, "max": 200}
