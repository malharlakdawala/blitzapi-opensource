"""ICP-fit scoring + misfit reasons.

Ported from the n8n v50 "Merge All Enrichment" logic, with the documented bug-fixes that caused a
~900-lead search to collapse to ~100:

  FIX 1  Blank country => UNKNOWN -> Manual_Review, never an automatic location FAIL.
  FIX 2  ICP-pass is INDEPENDENT of email. Email coverage never shrinks the ICP-passed set;
         it only affects the Sendable flag / tab routing (handled downstream in enrich/verify).
  FIX 3  Every drop carries a reason + counter so a collapse is always explainable.
  FIX 4  The LLM is advisory only: exact-title match cannot be overturned by the model, and if the
         LLM is unavailable the lead is NOT failed — it goes to Manual_Review.

overall_pass = title_ok AND location_ok  (location_ok is True when target has no countries, or the
person's country is in target; UNKNOWN country is NOT a fail).
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional

from .models import SearchFilter

JUNIOR_GUARD = re.compile(
    r"\b(assistant|assistent|junior|jr|intern|internship|trainee|stagiair|student|aspiring|"
    r"future|former|ex|retired|deputy|pa to|ea to|secretary|secretaresse|office manager|right hand|"
    r"chief of staff|office of|to the)\b"
)

# C-level acronyms whose EXPANDED form ("chief executive officer") can appear as a substring of an
# adjacent-function title ("Head of CEO Communications"). We only trust a *containment* match for
# these when the acronym sits at the head-noun (trailing) position or is immediately followed by a
# neutral connector — never when it's a modifier of one of the nouns below (that's a different role).
_CLEVEL_ACRONYMS = {"ceo", "cfo", "cto", "coo", "cmo", "cro", "chro", "ciso", "cio",
                    "cpo", "cdo", "cco", "cso"}
_EXEC_MODIFIER_NOUNS = {
    "communications", "communication", "comms", "office", "relations", "staff", "support",
    "team", "reporting", "liaison", "advisor", "advisory", "counsel", "secretary", "administrator",
    "coordinator", "manager", "candidate", "hopeful",
}


def _is_modifier_use(lt_exp: str, tn_exp: str) -> bool:
    """True when tn_exp appears in lt_exp immediately followed by an adjacent-function noun,
    i.e. it's modifying another role ('chief executive officer communications') rather than being
    the title itself. Such a containment match should defer to the LLM, not auto-pass."""
    idx = lt_exp.find(tn_exp)
    while idx != -1:
        after = lt_exp[idx + len(tn_exp):].strip()
        if after:
            nxt = after.split()[0]
            if nxt in _EXEC_MODIFIER_NOUNS:
                return True
        idx = lt_exp.find(tn_exp, idx + 1)
    return False


# Non-commercial entity types the client does not want (Tim 2026-06-19: Vereniging Eigen Huis,
# Foundation FSSC, ZDHC advocacy, Carhartt PAC all slipped through). Whole-word, multi-language,
# STRONG signals only — deliberately excludes ambiguous words (institute/council/society/trust/
# alliance) to avoid dropping real companies.
# matched against normalize_title() output (lowercased, punctuation -> spaces), so tokens are spaced.
_NON_COMMERCIAL = re.compile(
    r"\b(association|associations|vereniging|verband|foundation|stichting|fondation|"
    r"fundacion|fundacao|federation|federatie|ngo|nonprofit|non profit|"
    r"charity|charitable|advocacy|coalition|chamber of commerce|trade body|trade union)\b"
)


def is_non_commercial_entity(company_name: str) -> bool:
    return bool(_NON_COMMERCIAL.search(normalize_title(company_name)))


class IcpStatus(str, Enum):
    PASSED = "passed"
    FAILED = "failed"
    MANUAL_REVIEW = "manual_review"


@dataclass
class IcpResult:
    status: IcpStatus
    passed: bool                       # True only when status == PASSED
    reasons: list[str] = field(default_factory=list)
    title_source: str = ""             # "deterministic" | "llm" | ""
    check_cell: str = ""               # value for the sheet's "ICP Check" column

    def finalize(self) -> "IcpResult":
        joined = " | ".join(self.reasons)
        if self.status is IcpStatus.PASSED:
            self.check_cell = f"PASSED: {joined}" if joined else "PASSED"
        elif self.status is IcpStatus.MANUAL_REVIEW:
            self.check_cell = f"MANUAL_REVIEW: {joined}" if joined else "MANUAL_REVIEW"
        else:
            self.check_cell = f"FAILED: {joined}" if joined else "FAILED"
        return self


def normalize_title(x: Optional[str]) -> str:
    s = unicodedata.normalize("NFKD", x or "")
    s = "".join(c for c in s if not unicodedata.combining(c))
    s = re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()
    return s


def deterministic_title_match(lead_title: str, target_titles: list[str]) -> bool:
    """Exact/containment match, with abbreviation expansion on BOTH sides so common exec titles
    never need the LLM (e.g. lead 'Chief Financial Officer' matches target 'CFO', 'MD' matches
    'Managing Director'). Whole-phrase containment is gated by the junior/assistant guard."""
    from .currentrole import expand_abbreviations
    lt = normalize_title(lead_title)
    if not lt:
        return False
    lt_exp = expand_abbreviations(lt)
    guarded = JUNIOR_GUARD.search(lt)
    for t in target_titles:
        tn = normalize_title(t)
        if not tn:
            continue
        tn_exp = expand_abbreviations(tn)
        if lt == tn or lt_exp == tn_exp:
            return True
        if not guarded and (f" {tn_exp} " in f" {lt_exp} "):
            # precision guard: a C-level acronym used as a MODIFIER ("Head of CEO Communications")
            # is not a deterministic pass — defer to the LLM. Real compound titles ("Co-Founder & CEO",
            # "Group CEO", "CEO of Acme") are unaffected.
            if tn in _CLEVEL_ACRONYMS and _is_modifier_use(lt_exp, tn_exp):
                continue
            return True
    return False


def _country_ok(lead_country: Optional[str], target_countries: list[str]) -> tuple[bool, bool]:
    """Return (ok, unknown). unknown=True when the lead has no country (must not hard-fail)."""
    targets = [c.upper() for c in target_countries]
    if not targets:
        return True, False
    lc = (lead_country or "").strip().upper()
    if not lc:
        return False, True          # UNKNOWN — caller routes to Manual_Review, NOT a fail
    return lc in targets, False


def score(
    *,
    lead_title: str,
    lead_country: Optional[str],
    filters: SearchFilter,
    llm_title_match: Optional[bool] = None,
    llm_fail_reason: Optional[str] = None,
    llm_unavailable: bool = False,
) -> IcpResult:
    """Score one lead. Independent of email (FIX 2)."""
    target_titles = filters.person.titles
    target_countries = filters.person.countries

    # ---- title ----
    exact = deterministic_title_match(lead_title, target_titles) if target_titles else True
    title_source = "deterministic" if (exact and target_titles) else ""
    title_ok = exact
    if not title_ok and target_titles:
        if llm_unavailable:
            # can't confirm — do not fail on title; defer to Manual_Review below
            title_ok = None  # type: ignore[assignment]
        elif llm_title_match is True:
            title_ok = True
            title_source = "llm"
        else:
            title_ok = False

    # ---- location ----
    loc_ok, loc_unknown = _country_ok(lead_country, target_countries)

    reasons: list[str] = []

    # ---- Manual_Review conditions (never auto-fail these) ----
    if llm_unavailable and (title_ok is None):
        reasons.append("LLM unavailable — title fit not confirmed.")
        return IcpResult(IcpStatus.MANUAL_REVIEW, False, reasons, title_source).finalize()
    if loc_unknown:
        reasons.append(
            f"Lead country unknown; target countries are {target_countries}. Flagged for review "
            "(not auto-failed)."
        )
        # if the title also fails, it's a genuine fail; otherwise review
        if title_ok is False:
            reasons.insert(0, _title_reason(lead_title, target_titles, llm_fail_reason))
            return IcpResult(IcpStatus.FAILED, False, reasons, title_source).finalize()
        return IcpResult(IcpStatus.MANUAL_REVIEW, False, reasons, title_source).finalize()

    # ---- deterministic pass/fail ----
    if title_ok and loc_ok:
        bits = []
        if target_titles:
            bits.append(f"title '{lead_title}' matches target titles")
        if target_countries:
            bits.append(f"located in {(lead_country or '').upper()}")
        reason = "; ".join(bits) if bits else "matches ICP (no title/geo constraints)"
        return IcpResult(IcpStatus.PASSED, True, [reason], title_source).finalize()

    if not title_ok:
        reasons.append(_title_reason(lead_title, target_titles, llm_fail_reason))
    if not loc_ok:
        reasons.append(
            f"Lead is in '{(lead_country or 'unknown')}' but target countries are {target_countries}."
        )
    return IcpResult(IcpStatus.FAILED, False, reasons, title_source).finalize()


def _title_reason(lead_title: str, targets: list[str], llm_reason: Optional[str]) -> str:
    if llm_reason:
        return llm_reason
    return f"Title '{lead_title}' did not match target titles {targets}."
