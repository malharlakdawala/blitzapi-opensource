"""Blitz industry enum validation + comma->semicolon remap.

Blitz validates `company.industry.include/exclude` against a fixed ~530-value enum and 422s the
WHOLE request if any value isn't an exact match. LinkedIn-style pickers use commas inside compound
names ("Retail Appliances, Electrical, and Electronic Equipment") but Blitz's canonical names use
semicolons / "and". We remap commas->semicolons, validate, and drop+report unknowns so a single bad
token never kills the query.
"""
from __future__ import annotations

import json
import unicodedata
from functools import lru_cache
from pathlib import Path

_ENUM_PATH = Path(__file__).parent / "data" / "_blitz_industry_enum.json"


@lru_cache
def valid_industries() -> tuple[str, ...]:
    with open(_ENUM_PATH, encoding="utf-8") as fh:
        return tuple(json.load(fh))


@lru_cache
def _lookup() -> dict[str, str]:
    """normalized form -> canonical Blitz value."""
    out: dict[str, str] = {}
    for canon in valid_industries():
        out[_norm(canon)] = canon
    return out


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s or "")
    s = "".join(c for c in s if not unicodedata.combining(c))
    # unify separators: commas -> semicolons, collapse whitespace, drop trailing punctuation
    s = s.replace(",", ";")
    s = " ".join(s.lower().replace(";", " ; ").split())
    return s


def resolve(values: list[str]) -> tuple[list[str], list[str]]:
    """Return (matched canonical values, unknown originals). Order-preserving, deduped."""
    lut = _lookup()
    matched: list[str] = []
    unknown: list[str] = []
    seen: set[str] = set()
    for v in values or []:
        if not v or not v.strip():
            continue
        key = _norm(v)
        canon = lut.get(key)
        if canon is None:
            # try the raw (comma->semicolon) form directly against canonical spellings
            canon = lut.get(_norm(v.replace(",", ";")))
        if canon is None:
            unknown.append(v)
        elif canon not in seen:
            seen.add(canon)
            matched.append(canon)
    return matched, unknown
