"""Live smoke test against the real APIs (small credit spend).

Run from the backend/ directory:
    python scripts/smoke.py

Checks that your keys parse cleanly, that Blitz answers a count and a small
search, and that whichever email verifier is configured responds. Requires
BLITZ_API_KEY; the verifier section degrades gracefully if no key is set.
"""
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import get_settings                    # noqa: E402
from app.blitz import BlitzClient                      # noqa: E402
from app.models import SearchFilter, PersonFilter      # noqa: E402


def _make_verifier():
    """Return a verifier instance.

    Prefers the pluggable registry; falls back to instantiating MillionVerifier
    directly so this script works both before and after the verifier
    abstraction lands.
    """
    try:
        from app.verifiers import get_verifier
    except ImportError:
        from app.millionverifier import MillionVerifier
        return MillionVerifier(), "millionverifier (direct)"

    s = get_settings()
    name = getattr(s, "email_verifier_provider", None) or (
        "millionverifier" if s.mv_api_key else "none"
    )
    return get_verifier(name), name


def mask(v: str) -> str:
    return f"{v[:6]}…{v[-4:]} (len {len(v)})" if v and len(v) > 12 else ("<empty>" if not v else v)


async def main():
    s = get_settings()
    print("=== ENV parse check (masked) ===")
    print("BLITZ_API_KEY :", mask(s.blitz_api_key))
    print("MV_API_KEY    :", mask(s.mv_api_key))
    # Guard against inline-comment leakage from .env files.
    for name, val in [("blitz", s.blitz_api_key), ("mv", s.mv_api_key)]:
        assert "#" not in val and " " not in val, f"{name} key looks unclean: {val!r}"
    print("keys parse clean ✓\n")

    if not s.blitz_api_key:
        print("!! BLITZ_API_KEY is empty — the Blitz section below will fail.\n")

    # ---- Blitz: TAM count + tiny fetch ----
    print("=== Blitz ===")
    f = SearchFilter(person=PersonFilter(titles=["CEO"], countries=["NL"]))
    async with BlitzClient() as blitz:
        try:
            tam = await blitz.count_people(f)
            print(f"TAM (CEO in NL): {tam:,}")
        except Exception as e:  # noqa: BLE001
            print("Blitz count FAILED:", repr(e))
        try:
            resp = await blitz.search_people(f, max_results=3)
            results = resp.get("results") or []
            print(f"fetched {len(results)} leads; cursor={'yes' if resp.get('cursor') else 'no'}")
            for r in results[:3]:
                exps = r.get("experiences") or [{}]
                title = (exps[0] or {}).get("job_title") or r.get("headline")
                loc = (r.get("location") or {}).get("country_code")
                print(f"  - {r.get('full_name')!r:32} | {title!r:28} | {loc}")
        except Exception as e:  # noqa: BLE001
            print("Blitz search FAILED:", repr(e))
    print()

    # ---- Email verifier (one throwaway address) ----
    verifier, provider = _make_verifier()
    print(f"=== Email verifier: {provider} ===")
    try:
        r = await verifier.verify("support@microsoft.com")
        print("verify support@microsoft.com ->", r)
    except Exception as e:  # noqa: BLE001
        print("verifier FAILED:", repr(e))
    finally:
        aclose = getattr(verifier, "aclose", None)
        if aclose is not None:
            await aclose()


if __name__ == "__main__":
    asyncio.run(main())
