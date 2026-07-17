"""Colleague selection rules (pure, no API)."""
from app.colleagues import pick_colleagues


def _p(name, level, func="Sales & Business Development", url=None):
    return {"full_name": name, "job_level": level, "job_function": func,
            "linkedin_url": url or f"https://linkedin.com/in/{name.lower().replace(' ','')}"}


def test_same_level_preferred_and_primary_excluded():
    primary = _p("Jane CEO", "C-Team")
    cands = [primary, _p("Ann VP", "VP"), _p("Bob CEO2", "C-Team"), _p("Cy Staff", "Staff")]
    picked = pick_colleagues(primary, cands, n=2)
    names = [p["full_name"] for p in picked]
    assert "Jane CEO" not in names          # primary excluded
    assert names[0] == "Bob CEO2"            # same level ranks first


def test_one_level_down_same_dept_beats_commercial():
    primary = _p("Dir Person", "Director", "Finance & Accounting")
    cands = [
        _p("Manager Finance", "Manager", "Finance & Accounting"),   # one down, same dept -> tier1
        _p("VP Sales", "VP", "Sales & Business Development"),        # commercial -> tier2
    ]
    picked = pick_colleagues(primary, cands, n=1)
    assert picked[0]["full_name"] == "Manager Finance"


def test_dedupe_across_calls_via_seen():
    primary = _p("Lead", "VP")
    seen = set()
    a = pick_colleagues(primary, [_p("X", "VP"), _p("Y", "Director")], n=1, seen=seen)
    b = pick_colleagues(primary, [_p("X", "VP"), _p("Y", "Director")], n=1, seen=seen)
    assert a[0]["full_name"] != b[0]["full_name"]   # second call skips the already-picked one


def test_cap_respected():
    primary = _p("Lead", "VP")
    cands = [_p(f"C{i}", "VP") for i in range(10)]
    assert len(pick_colleagues(primary, cands, n=3)) == 3


def test_placeholder_company_detection():
    from app.colleagues import is_placeholder_company
    assert is_placeholder_company("Stealth Startup")
    assert is_placeholder_company("Stealth Mode")
    assert is_placeholder_company("Self-Employed")
    assert is_placeholder_company("Freelance")
    assert is_placeholder_company("", "https://www.linkedin.com/company/stealth-startup")
    assert not is_placeholder_company("Uber")
    assert not is_placeholder_company("Philips", "https://www.linkedin.com/company/philips")
