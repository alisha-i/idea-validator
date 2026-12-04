#!/usr/bin/env python3
"""One tiny call to the configured LLM (reads .env) — proves the key, base URL and model work before running agents.

    python scripts/check_llm.py            # one tiny call
    python scripts/check_llm.py --list     # model ids this key can use (pick one for LLM_MODEL)
Expected:  ✔ LLM ok: model=<your model>  reply={"ok": true, ...}  tokens in/out=…  latency=…s
"""

from __future__ import annotations

import asyncio
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "libs" / "common"), str(ROOT / "libs" / "contracts"), str(ROOT / "scripts")]

from collect_snapshot import load_dotenv  # noqa: E402

from common.llm import LLMClient  # noqa: E402


async def main() -> int:
    load_dotenv()
    listing = "--list" in sys.argv
    if not os.environ.get("LLM_BASE_URL"):
        print("✘ LLM_BASE_URL is empty in .env")
        return 1
    if not os.environ.get("LLM_API_KEY"):
        print("✘ LLM_API_KEY is empty in .env")
        return 1
    if not listing and not os.environ.get("LLM_MODEL"):
        print("✘ LLM_MODEL is empty in .env - run with --list to see the model ids your key can use")
        return 1
    llm = LLMClient(record_mode="off")
    if listing:
        url = (
            "https://models.github.ai/catalog/models"
            if "models.github.ai" in llm.base_url
            else llm.endpoint().replace("/chat/completions", "/models")
        )
        import httpx

        try:
            r = httpx.get(url, headers={"Authorization": f"Bearer {llm.api_key}"} if llm.api_key else {}, timeout=30)
        except httpx.HTTPError as e:
            print(f"✘ could not reach {url}: {type(e).__name__}: {str(e)[:200]}")
            return 1
        if r.status_code != 200:
            print(f"✘ {url} → HTTP {r.status_code}: {r.text[:200]}")
            return 1
        data = r.json()
        items = data.get("data", data) if isinstance(data, dict) else data
        ids = sorted(str(m.get("id", m.get("name", ""))).removeprefix("models/") for m in items if isinstance(m, dict))
        print("\n".join(ids) or "(no models listed)")
        return 0
    t = time.perf_counter()
    try:
        content, tin, tout = await llm._chat(
            [{"role": "user", "content": 'Reply with JSON only: {"ok": true, "word": "<one word about students>"}'}], 300
        )
    except Exception as e:  # show the real reason (401 bad key, 404 wrong model, …) without printing the key
        print(f"✘ LLM call failed: {type(e).__name__}: {str(e).splitlines()[0][:700]}")
        resp = getattr(e, "response", None)
        if resp is not None:  # the provider's own explanation (never contains the key)
            print(f"  provider says: {resp.text[:600]}")
        return 1
    used = getattr(llm, "last_model", "") or llm.model
    print(f"✔ LLM ok: model={llm.model} (answered by {used})  reply={content.strip()[:120]}  tokens in/out={tin}/{tout}  "
          f"latency={time.perf_counter() - t:.1f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
