"""Email audit: free-mail exclusion, domain/name match, Sendable gate."""
from app.enrich import (domain_match, name_match, is_free_mail, sendable, should_verify,
                        root_label, derive_website, pattern_candidates)


def test_pattern_candidates():
    c = pattern_candidates("Jane", "Doe", "acme.com")
    assert "jane.doe@acme.com" in c and "jdoe@acme.com" in c and "janedoe@acme.com" in c
    assert pattern_candidates("Jane", "Doe", "gmail.com") == []   # free-mail skipped
    assert pattern_candidates("", "", "acme.com") == []           # no name -> nothing


def test_free_mail_excluded():
    assert is_free_mail("john@gmail.com") is True
    assert domain_match("john@gmail.com", "Acme", "acme.com") == "no"


def test_root_label_handles_cctld():
    assert root_label("https://www.tsb.co.uk/x") == "tsb"
    assert root_label("acme.com") == "acme"


def test_domain_match_by_website_and_slug():
    assert domain_match("jane@acme.com", "Acme B.V.", "https://www.acme.com") == "yes"
    assert domain_match("jane@acme.com", "Acme Corp.") == "yes"       # via company slug
    assert domain_match("jane@othercorp.com", "Acme", "acme.com") == "no"  # wrong-company email


def test_name_match_permutations():
    assert name_match("jane.doe@acme.com", "Jane", "Doe") == "yes"
    assert name_match("jdoe@acme.com", "Jane", "Doe") == "yes"
    assert name_match("info@acme.com", "Jane", "Doe") == "no"


def test_sendable_requires_mv_ok_and_domain_match():
    assert sendable("ok", "yes") is True
    assert sendable("ok", "no") is False       # wrong-company email must not ship
    assert sendable("catch_all", "yes") is False
    assert sendable("retry", "yes") is False


def test_should_verify_gate():
    assert should_verify("jane.doe@acme.com", "Acme", "acme.com", "Jane", "Doe") is True
    assert should_verify("jane@gmail.com", "Acme", "acme.com", "Jane", "Doe") is False


def test_derive_website_tiers():
    assert derive_website(company_website="https://acme.com") == "acme.com"
    assert derive_website(email="jane@acme.com") == "acme.com"
    assert derive_website(email="jane@gmail.com", company_name="Acme Corp") == "acme.com"
