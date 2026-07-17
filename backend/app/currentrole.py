"""'Only current role' enforcement (anti-stale-data).

Ported from Brent's server.js/app.js. A lead surfaced by a title they held two jobs ago must not
count as a current match. Bracketed [phrases] require an exact match; plain phrases use tokenized
containment with common title abbreviations expanded on both sides.

Returns 'current' | 'past' | '' (blank = no title filter, nothing to verify).
"""
from __future__ import annotations

import re
import unicodedata

TITLE_ABBREVIATIONS = {
    "ceo": "chief executive officer", "cfo": "chief financial officer",
    "cto": "chief technology officer", "cmo": "chief marketing officer",
    "coo": "chief operating officer", "cro": "chief revenue officer",
    "chro": "chief human resources officer", "ciso": "chief information security officer",
    "cio": "chief information officer", "cpo": "chief product officer",
    "cdo": "chief data officer", "cco": "chief commercial officer",
    "cso": "chief strategy officer",
    "vp": "vice president", "svp": "senior vice president",
    "evp": "executive vice president", "avp": "assistant vice president",
    "hr": "human resources", "pr": "public relations",
    "gm": "general manager", "md": "managing director",
}


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s or "")
    s = "".join(c for c in s if not unicodedata.combining(c))
    return s.lower().strip()


def _expand(text: str) -> str:
    return " ".join(TITLE_ABBREVIATIONS.get(tok, tok) for tok in text.split())


def expand_abbreviations(text: str) -> str:
    """Public: expand title abbreviations token-wise (CFO -> chief financial officer)."""
    return _expand(text)


def title_matches_current_role(include_titles: list[str], current_title: str,
                               current_headline: str = "", include_headline: bool = False) -> bool:
    if not include_titles:
        return True  # nothing to verify
    fields = [_norm(current_title)]
    if include_headline and current_headline:
        fields.append(_norm(current_headline))
    fields = [f for f in fields if f]
    if not fields:
        return False  # can't confirm currency
    for phrase in include_titles:
        p = _norm(phrase)
        if not p:
            continue
        if p.startswith("[") and p.endswith("]"):
            exact = p[1:-1].strip()
            if any(field == exact for field in fields):
                return True
            continue
        pe = _expand(p)
        words = [w for w in pe.split() if w]
        for field in fields:
            fe = _expand(field)
            if words and all(re.search(rf"\b{re.escape(w)}\b", fe) for w in words):
                return True
    return False


def title_match_label(include_titles: list[str], current_title: str,
                      current_headline: str = "", include_headline: bool = False) -> str:
    if not include_titles:
        return ""
    return "current" if title_matches_current_role(
        include_titles, current_title, current_headline, include_headline) else "past"
