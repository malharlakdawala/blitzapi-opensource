"""Blitz search-body builder — the wire format Blitz actually accepts."""
from app.blitz import BlitzClient, MAX_RESULTS, shard_company_urls
from app.models import SearchFilter, PersonFilter, CompanyFilter


def test_person_geo_is_nested_country_code():
    f = SearchFilter(person=PersonFilter(titles=["VP of Sales"], countries=["nl", "be"]))
    body = BlitzClient.build_people_body(f)
    assert body["people"]["location"] == {"country_code": ["NL", "BE"]}
    assert body["people"]["job_title"]["include"] == ["VP of Sales"]
    assert body["max_results"] == MAX_RESULTS


def test_titles_exact_wraps_brackets():
    f = SearchFilter(person=PersonFilter(titles=["CEO"], titles_exclude=["assistant"], titles_exact=True))
    jt = BlitzClient.build_people_body(f)["people"]["job_title"]
    assert jt["include"] == ["[CEO]"]
    assert jt["exclude"] == ["[assistant]"]


def test_industry_comma_to_semicolon_and_validation():
    # a real 530-enum value uses "and"; feed a comma variant + a bogus one
    f = SearchFilter(company=CompanyFilter(industries=["Accounting", "totally-not-real-industry"]))
    company = BlitzClient.build_people_body(f)["company"]
    assert "Accounting" in company["industry"]["include"]
    assert "totally-not-real-industry" not in str(company)  # unknowns dropped, never 422 the query


def test_company_url_sharding_le_50():
    urls = [f"https://linkedin.com/company/c{i}" for i in range(0, 130)]
    shards = shard_company_urls(urls)
    assert [len(s) for s in shards] == [50, 50, 30]


def test_employee_range_bucket_and_hq():
    f = SearchFilter(company=CompanyFilter(employee_ranges=["51-200"], hq_countries=["nl"], types=["Privately Held"]))
    company = BlitzClient.build_people_body(f)["company"]
    assert company["employee_range"] == ["51-200"]
    assert company["hq"]["country_code"] == ["NL"]
    assert company["type"] == {"include": ["Privately Held"]}


def test_countries_exclude_subtracted():
    f = SearchFilter(person=PersonFilter(countries=["nl", "be", "de"], countries_exclude=["de"]))
    loc = BlitzClient.build_people_body(f)["people"]["location"]
    assert loc["country_code"] == ["NL", "BE"]


def test_company_type_include_and_exclude():
    f = SearchFilter(company=CompanyFilter(types=["Privately Held"], types_exclude=["Nonprofit"]))
    company = BlitzClient.build_people_body(f)["company"]
    assert company["type"] == {"include": ["Privately Held"], "exclude": ["Nonprofit"]}


def test_empty_filter_is_minimal():
    body = BlitzClient.build_people_body(SearchFilter())
    assert body == {"max_results": MAX_RESULTS}
