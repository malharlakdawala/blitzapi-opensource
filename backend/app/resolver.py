"""Domain -> LinkedIn company URL resolver with a name-search fallback.

Blitz's `enrichment/domain-to-linkedin` is the primary path, but it silently misses
a lot of ccTLD domains (notably `.co.uk` — allianz.co.uk, axa.co.uk, atombank.co.uk
all return `found:false` even though the companies are clearly on LinkedIn).

Fallback: search `search/companies` by a name guessed from the domain, then accept a
result ONLY if its own website domain matches the input domain. Because acceptance is
gated on an exact domain match, we can throw several noisy name candidates (raw core +
a word-split of the core, e.g. "atombank" -> "atom bank") at Blitz with zero risk of
binding a domain to the wrong company — a bad guess just fails to match and is dropped.
"""
from __future__ import annotations

import wordninja

from .enrich import normalize_domain

# multi-label public suffixes we strip whole (so "allianz.co.uk" -> "allianz", not "allianz.co")
MULTI_SUFFIXES = (
    "co.uk", "org.uk", "ac.uk", "gov.uk", "ltd.uk", "plc.uk", "me.uk", "net.uk",
    "com.au", "net.au", "org.au", "co.nz", "co.za", "com.br", "com.mx", "com.tr",
    "co.in", "co.jp", "com.sg", "com.hk", "co.kr", "com.cn",
)


def domain_core(d: str) -> str:
    """Registrable label before the public suffix: 'allianz.co.uk' -> 'allianz'."""
    core = (d or "").split("/")[0].strip().lower()
    for suf in MULTI_SUFFIXES:
        if core.endswith("." + suf):
            return core[: -(len(suf) + 1)]
    return core.rsplit(".", 1)[0] if "." in core else core


def name_candidates(d: str) -> list[str]:
    """Name queries to try, in order: the raw core, then a word-split of it."""
    core = domain_core(d)
    cands = [core]
    parts = wordninja.split(core)
    if len(parts) > 1:
        cands.append(" ".join(parts))
    seen: set[str] = set()
    out: list[str] = []
    for c in cands:
        c = c.strip()
        if c and c.lower() not in seen:
            seen.add(c.lower())
            out.append(c)
    return out


def _domain_matches(site: str, target: str) -> bool:
    """site's domain == target, or site is a subdomain of target (careers.acme.com ~ acme.com)."""
    sd = normalize_domain(site or "")
    if not sd:
        return False
    return sd == target or sd.endswith("." + target)


def _norm_name(s: str) -> str:
    """Collapse a company name to a comparable token: 'Atom Bank' -> 'atombank'."""
    return "".join(ch for ch in (s or "").lower() if ch.isalnum())


async def resolve_one(blitz, d: str) -> dict:
    """Resolve a domain to a company LinkedIn URL.

    Returns one of three tiers:
      - method='domain-to-linkedin' / 'name-search'  -> confident, auto-usable match
      - method='suggestion'  -> a likely brand match (name equals the domain) to CONFIRM, not auto-bound
      - method=None          -> unresolved
    """
    # 1) primary: Blitz domain-to-linkedin
    try:
        r = await blitz.domain_to_linkedin(d)
        if r.get("found") and r.get("company_linkedin_url"):
            return {"domain": d, "company_linkedin_url": r["company_linkedin_url"],
                    "company_name": r.get("company_name"), "method": "domain-to-linkedin"}
    except Exception:  # noqa: BLE001
        pass

    # 2) fallback: company name search. Accept auto only on an exact/subdomain website match;
    #    else remember a name-exact brand hit as a suggestion (needs user confirmation).
    core = _norm_name(domain_core(d))
    suggestion: dict | None = None
    for nm in name_candidates(d):
        try:
            results = await blitz.search_companies(nm, max_results=25)
        except Exception:  # noqa: BLE001
            continue
        for c in results:
            if not c.get("linkedin_url"):
                continue
            if _domain_matches(c.get("website") or "", d):
                return {"domain": d, "company_linkedin_url": c["linkedin_url"],
                        "company_name": c.get("name"), "method": "name-search"}
            if suggestion is None and _norm_name(c.get("name")) == core:
                suggestion = {"domain": d, "company_linkedin_url": c["linkedin_url"],
                              "company_name": c.get("name"), "website": c.get("website"),
                              "method": "suggestion"}
    if suggestion:
        return suggestion
    return {"domain": d, "company_linkedin_url": None, "company_name": None, "method": None}
