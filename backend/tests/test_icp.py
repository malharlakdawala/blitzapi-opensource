"""ICP scoring — proves the 900->100 root-cause fixes."""
from app.icp import score, IcpStatus, deterministic_title_match
from app.models import SearchFilter, PersonFilter


def _f(titles=None, countries=None):
    return SearchFilter(person=PersonFilter(titles=titles or [], countries=countries or []))


# FIX 1 — blank country must NOT hard-fail; it goes to Manual_Review
def test_blank_country_is_manual_review_not_fail():
    r = score(lead_title="CEO", lead_country="", filters=_f(["CEO"], ["NL"]))
    assert r.status is IcpStatus.MANUAL_REVIEW
    assert r.passed is False
    assert "unknown" in r.check_cell.lower()


def test_blank_country_but_wrong_title_is_fail():
    r = score(lead_title="Barista", lead_country="", filters=_f(["CEO"], ["NL"]))
    assert r.status is IcpStatus.FAILED


# core title OR-logic
def test_exact_title_and_country_passes():
    r = score(lead_title="Chief Executive Officer", lead_country="NL",
              filters=_f(["Chief Executive Officer"], ["NL", "BE"]))
    assert r.status is IcpStatus.PASSED and r.passed is True
    assert r.check_cell.startswith("PASSED")   # now carries a reason: "PASSED: title ... matches; ..."


def test_llm_can_rescue_non_exact_title():
    # "Head of Finance" does not contain "CFO" -> deterministic miss -> LLM rescues it
    r = score(lead_title="Head of Finance", lead_country="NL", filters=_f(["CFO"], ["NL"]),
              llm_title_match=True)
    assert r.status is IcpStatus.PASSED
    assert r.title_source == "llm"


def test_wrong_country_fails_with_reason():
    r = score(lead_title="CEO", lead_country="US", filters=_f(["CEO"], ["NL"]))
    assert r.status is IcpStatus.FAILED
    assert "US" in r.check_cell and "NL" in r.check_cell


# FIX 4 — LLM unavailable never auto-fails on title
def test_llm_unavailable_non_exact_title_is_manual_review():
    r = score(lead_title="Head of Growth", lead_country="NL", filters=_f(["CMO"], ["NL"]),
              llm_unavailable=True)
    assert r.status is IcpStatus.MANUAL_REVIEW


def test_junior_guard_blocks_assistant_containment():
    assert deterministic_title_match("Assistant to the CEO", ["CEO"]) is False
    assert deterministic_title_match("CEO", ["CEO"]) is True


def test_abbreviation_expansion_matches_without_llm():
    # spelled-out title matches abbreviated target deterministically (no LLM needed)
    assert deterministic_title_match("Chief Financial Officer", ["CFO"]) is True
    assert deterministic_title_match("Managing Director", ["MD"]) is True
    assert deterministic_title_match("CFO", ["Chief Financial Officer"]) is True
    # still guarded
    assert deterministic_title_match("Assistant to the Chief Financial Officer", ["CFO"]) is False


def test_guard_blocks_office_of_the_ceo():
    # real false-positive seen in live data — "Business Manager, Office of the CEO" is not a CEO
    assert deterministic_title_match("Business Manager, Office of the CEO", ["CEO"]) is False
    assert deterministic_title_match("Chief of Staff to the CEO", ["CEO"]) is False


def test_no_target_titles_passes_on_location():
    r = score(lead_title="Anything", lead_country="NL", filters=_f([], ["NL"]))
    assert r.status is IcpStatus.PASSED


def test_no_targets_at_all_passes():
    r = score(lead_title="Anything", lead_country="", filters=_f([], []))
    assert r.status is IcpStatus.PASSED


def test_clevel_modifier_not_deterministic_pass():
    """C-level acronym used as a modifier defers to the LLM; real (compound) titles still pass."""
    T = ["CEO"]
    # real CEOs — must still auto-pass (recall preserved)
    for t in ["CEO", "Chief Executive Officer", "Co-Founder & CEO", "Group CEO", "CEO of Acme", "Global CEO"]:
        assert deterministic_title_match(t, T) is True, t
    # adjacent-function / support titles — must NOT auto-pass (precision)
    for t in ["Head of CEO Communications", "CEO Office", "CEO Communications Manager",
              "Office of the CEO", "Executive Assistant to the CEO"]:
        assert deterministic_title_match(t, T) is False, t


def test_non_commercial_entity_detection():
    from app.icp import is_non_commercial_entity as nc
    for c in ["Vereniging Eigen Huis", "Stichting FSSC", "Acme Foundation",
              "Dutch Cycling Federation", "Greenpeace NGO", "Chamber of Commerce"]:
        assert nc(c) is True, c
    for c in ["Uber", "Philips", "Trust Bank", "Institute of Directors", "Alliance Data"]:
        assert nc(c) is False, c
