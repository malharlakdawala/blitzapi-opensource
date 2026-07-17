"""Live smoke test against the real APIs (small credit spend). Run from backend/:
    ./.venv/Scripts/python.exe scripts/smoke.py
"""
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import get_settings          # noqa: E402
from app.blitz import BlitzClient             # noqa: E402
from app.llm import LLMClient, LLMUnavailable # noqa: E402
from app.millionverifier import MillionVerifier  # noqa: E402
from app.icp import score                     # noqa: E402
from app.models import SearchFilter, PersonFilter  # noqa: E402


def mask(v: str) -> str:
    return f"{v[:6]}…{v[-4:]} (len {len(v)})" if v and len(v) > 12 else ("<empty>" if not v else v)


async def main():
    s = get_settings()
    print("=== ENV parse check (masked) ===")
    print("BLITZ_API_KEY :", mask(s.blitz_api_key))
    print("MV_API_KEY    :", mask(s.mv_api_key))
    print("OLLAMA_API_KEY:", mask(s.ollama_api_key), "| model:", s.ollama_model, "| think:", s.ollama_think)
    print("ANTHROPIC     :", mask(s.anthropic_api_key))
    # guard against inline-comment leakage
    for name, val in [("blitz", s.blitz_api_key), ("mv", s.mv_api_key), ("ollama", s.ollama_api_key)]:
        assert "#" not in val and " " not in val, f"{name} key looks unclean: {val!r}"
    print("keys parse clean ✓\n")

    # ---- Ollama Cloud (qwen3.5:cloud, think:false) ----
    print("=== Ollama Cloud ===")
    try:
        llm = LLMClient()
        out = await llm.chat_json(
            "You are a strict JSON API. Reply ONLY with JSON.",
            'Is "Group Chief Financial Officer" a match for target title "CFO"? '
            'Reply {"match": true|false, "reason": "short"}.',
        )
        print("LLM JSON:", out)
        print("Ollama Cloud ✓\n")
    except LLMUnavailable as e:
        print("Ollama FAILED:", e, "\n")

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
                res = score(lead_title=title or "", lead_country=loc, filters=f)
                print(f"  - {r.get('full_name')!r:32} | {title!r:28} | {loc} -> {res.check_cell}")
        except Exception as e:  # noqa: BLE001
            print("Blitz search FAILED:", repr(e))
    print()

    # ---- MillionVerifier (one throwaway address) ----
    print("=== MillionVerifier ===")
    mv = MillionVerifier()
    try:
        r = await mv.verify("support@microsoft.com")
        print("MV support@microsoft.com ->", r)
    except Exception as e:  # noqa: BLE001
        print("MV FAILED:", repr(e))
    finally:
        await mv.aclose()


if __name__ == "__main__":
    asyncio.run(main())
