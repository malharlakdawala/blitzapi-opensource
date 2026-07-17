"""Progressive/resumable delivery primitives.

The pull engine writes to the output tab-by-tab, chunk-by-chunk (not once at the end), and an
interrupted run reopens the SAME workbook to keep going. These tests pin that behaviour:
  - write_tab APPENDS across calls (does not recreate the sheet or re-add the header)
  - a fresh output object on the same run_id reopens the existing file and keeps appending
  - the description/headcount fallbacks never leave those cells blank
"""
from app.jobs import _compose_description, _resolve_headcount
from app.sheets import CANONICAL_HEADER, LocalXlsxOutput


_FN = CANONICAL_HEADER.index("First Name") + 1        # 1-based column of "First Name"


def _row(first):
    return {"First Name": first}


def test_write_tab_appends_across_chunks(tmp_path):
    out = LocalXlsxOutput("runX", base=tmp_path)
    out.write_tab("ICP_Passed_With_Email", [_row("A"), _row("B")])
    out.write_tab("ICP_Passed_With_Email", [_row("C")])          # second chunk -> append
    from openpyxl import load_workbook
    ws = load_workbook(out.path)["ICP_Passed_With_Email"]
    assert ws.max_row == 4                                        # 1 header + 3 data rows
    assert ws[1][0].value == CANONICAL_HEADER[0]                  # header written exactly once
    assert [ws.cell(r, _FN).value for r in (2, 3, 4)] == ["A", "B", "C"]


def test_resume_reopens_same_workbook(tmp_path):
    first = LocalXlsxOutput("runY", base=tmp_path)
    first.write_tab("Manual_Review", [_row("A")])
    # simulate a crash + restart: a brand-new object for the same run_id must reopen, not clobber
    resumed = LocalXlsxOutput("runY", base=tmp_path)
    resumed.write_tab("Manual_Review", [_row("B")])
    from openpyxl import load_workbook
    ws = load_workbook(resumed.path)["Manual_Review"]
    assert [ws.cell(r, _FN).value for r in (2, 3)] == ["A", "B"]  # both survive, one header


def test_run_status_rewrites_not_appends(tmp_path):
    out = LocalXlsxOutput("runZ", base=tmp_path)
    out.write_run_status({"a": 1})
    out.write_run_status({"a": 2, "b": 3})                        # resume -> should replace, not stack
    from openpyxl import load_workbook
    ws = load_workbook(out.path)["Run_Status"]
    assert ws.max_row == 3                                        # header + 2 keys (not 4)


def test_description_fallback_never_blank():
    assert _compose_description({"about": "We do X."}) == "We do X."
    assert _compose_description({"summary": "Only summary."}) == "Only summary."
    assert _compose_description({"specialties": ["Payments", "APIs"]}).startswith("Specialties: Payments")
    assert _compose_description({"industry": "Fintech", "size": 50}) == "Fintech · 50 employees"
    assert _compose_description({}) == ""


def test_headcount_multi_field_resolution():
    assert _resolve_headcount({"employees_on_linkedin": 120}) == 120
    assert _resolve_headcount({"num_employees": "340"}) == 340          # string digits
    assert _resolve_headcount({"headcount": 0, "estimated_num_employees": 12}) == 12  # skip 0
    assert _resolve_headcount({}) is None


def test_copy_ready_location():
    from app.sheets import _copy_ready_location as loc
    assert loc({"city": "Amsterdam", "country": "NL"}) == "Amsterdam"
    assert loc({"city": "", "hq_city": "London", "country": "GB"}) == "London"   # HQ fallback
    assert loc({"city": "", "hq_city": "", "country": "GB"}) == "United Kingdom"  # full name, not GB


def test_surname_variant_dedup_key():
    from app.jobs import _name_company_key as nk
    a = nk({"first_name": "Hope", "last_name": "Kitterman"}, {"company_name": "Tony's"})
    b = nk({"first_name": "Hope", "last_name": "Kitterman-Sinac"}, {"company_name": "Tony's"})
    assert a and a == b                       # surname variants collapse to one key
    c = nk({"first_name": "Jane", "last_name": "Doe"}, {"company_name": "Tony's"})
    assert c != a


def test_company_cap_keep_most_senior():
    from app.jobs import JobManager
    def L(level, sendable=False, passed=True):
        return {"_passed": passed, "company_linkedin_url": "co/x", "job_level": level, "sendable": sendable}
    state = {}
    leads = [L("Staff"), L("C-Team"), L("Manager"), L("VP", sendable=True), L("Director"),
             {"_passed": False, "company_linkedin_url": "co/x"}]     # failed -> untouched
    kept = JobManager._apply_company_cap(state, leads, cap=2)
    passed_kept = [l for l in kept if l.get("_passed")]
    assert len(passed_kept) == 2                                    # capped to 2
    levels = {l["job_level"] for l in passed_kept}
    assert "VP" in levels and "C-Team" in levels                   # sendable VP + most-senior C-Team win
    assert any(not l.get("_passed") for l in kept)                 # failed lead survives
