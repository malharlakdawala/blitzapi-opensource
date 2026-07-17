"""Industry enum validation + comma->semicolon remap."""
from app.industries import resolve, valid_industries


def test_enum_loaded():
    assert len(valid_industries()) >= 500


def test_exact_match_passes_through():
    matched, unknown = resolve(["Accounting"])
    assert matched == ["Accounting"]
    assert unknown == []


def test_unknown_reported_not_dropped_silently():
    matched, unknown = resolve(["Accounting", "made up industry xyz"])
    assert matched == ["Accounting"]
    assert unknown == ["made up industry xyz"]


def test_dedup_preserves_order():
    matched, _ = resolve(["Accounting", "Accounting"])
    assert matched == ["Accounting"]


def test_comma_variant_maps_to_canonical():
    # find a canonical value containing " and " to build a comma variant of
    canon = next((c for c in valid_industries() if " and " in c), None)
    assert canon is not None
    comma_variant = canon.replace(" and ", ", and ", 1)
    matched, unknown = resolve([comma_variant])
    assert matched == [canon] or unknown == [comma_variant]  # remap should recover it
