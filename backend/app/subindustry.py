"""Sub-industry taxonomy for the broad Blitz buckets that otherwise dump to "Fallback".

Brent's CK8 review: Construction, Manufacturing and Wholesale were the large majority of leads
landing in Fallback rather than a specific Target Industry, because those Blitz categories are too
coarse to be buyer-relevant. He hand-built sub-categories in review (residential homebuilders vs
groundworks, consumer-brand manufacturers vs precision engineering, etc.). This encodes those so the
normalize step can assign a specific sub-category from the company's own name/about/keywords instead
of Fallback.

Edit these lists freely — they're the client's segmentation, not load-bearing logic. The matcher is
a simple substring test on the raw industry text, so it also catches variants like "Building
Construction", "Wholesale Building Materials", "Motor Vehicle Manufacturing".
"""
from __future__ import annotations

SUB_INDUSTRY_MAP: dict[str, list[str]] = {
    "construction": [
        "Residential Homebuilders",
        "Commercial & Industrial Construction",
        "Groundworks & Civil Engineering",
        "Specialist Trades (Electrical / Plumbing / HVAC)",
        "Roofing & Cladding",
        "Fit-out & Interior Contractors",
        "Building Materials & Supplies",
        "Property Development",
        "Infrastructure & Utilities",
        "Landscaping & Exterior Works",
    ],
    "manufactur": [   # matches Manufacturing / Manufacturer / Motor Vehicle Manufacturing …
        "Consumer Brands & Goods",
        "Food & Beverage Production",
        "Precision Engineering & Machining",
        "Industrial Machinery & Equipment",
        "Electronics & Electrical",
        "Automotive & Transport Equipment",
        "Chemicals, Plastics & Materials",
        "Textiles, Apparel & Footwear",
        "Packaging",
        "Furniture, Fixtures & Fittings",
        "Building Products & Materials",
        "Medical Devices & Pharma Manufacturing",
    ],
    "wholesale": [
        "Food & Beverage Wholesale",
        "Building & Construction Supplies",
        "Consumer Goods Distribution",
        "Industrial & MRO Supplies",
        "Electronics & Electrical Wholesale",
        "Apparel & Textiles Wholesale",
        "Automotive Parts Distribution",
        "Medical & Pharmaceutical Wholesale",
        "Agricultural & Horticultural Supplies",
    ],
}


def broad_bucket(industry: str) -> str | None:
    """Return the broad-bucket key ('construction'/'manufactur'/'wholesale') a raw industry falls
    under, or None. Substring match so 'Building Construction', 'Wholesale Building Materials', etc.
    all resolve."""
    t = (industry or "").lower()
    for key in SUB_INDUSTRY_MAP:
        if key in t:
            return key
    return None


def sub_options(industry: str) -> list[str]:
    """Sub-category options for a raw industry (empty if it isn't one of the broad buckets)."""
    b = broad_bucket(industry)
    return SUB_INDUSTRY_MAP[b] if b else []


def prompt_block(industries: list[str]) -> str:
    """The instruction + relevant option lists to inject into the normalize prompt — only for the
    broad buckets actually present in this batch (keeps the prompt lean)."""
    present = {b for ind in industries if (b := broad_bucket(ind))}
    if not present:
        return ""
    lines = ["\nFor any lead whose company is in Construction, Manufacturing or Wholesale, ALSO return "
             '"sub_industry" = the SINGLE best-fitting sub-category below (judge from the company name / '
             "about / what they actually do). Omit sub_industry for all other leads."]
    labels = {"construction": "Construction", "manufactur": "Manufacturing", "wholesale": "Wholesale"}
    for key in present:
        lines.append(f"{labels[key]}: {SUB_INDUSTRY_MAP[key]}")
    return "\n".join(lines) + "\n"
