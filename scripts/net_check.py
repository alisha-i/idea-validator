#!/usr/bin/env python3
"""Network diagnosis for the LLM endpoint — prints no secrets.

    python scripts/net_check.py

Shows proxy settings, DNS, and what the endpoint answers with and without the system proxy, with and without the
GitHub API headers. Used when an endpoint answers with something that is not the provider (e.g. 'OK' text/plain).
"""

from __future__ import annotations

import os
import socket
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts")]

import httpx  # noqa: E402
from collect_snapshot import load_dotenv  # noqa: E402


def main() -> None:
    load_dotenv()
    base = os.environ.get("LLM_BASE_URL", "").rstrip("/")
    key = os.environ.get("LLM_API_KEY", "")
    model = os.environ.get("LLM_MODEL", "")
    url = base + "/chat/completions" if base.endswith("/inference") else base
    host = httpx.URL(url).host
    print(f"endpoint: {url}   model: {model}   key set: {bool(key)}")

    print("\n-- proxy settings (values only show the host)")
    for k in ("HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy", "ALL_PROXY", "NO_PROXY"):
        if os.environ.get(k):
            print(f"  env {k} = {httpx.URL(os.environ[k]).host if '://' in os.environ[k] else os.environ[k]}")
    sys_px = {k: v for k, v in urllib.request.getproxies().items() if k in ("http", "https", "all")}
    print(f"  system proxies (Windows settings): {sys_px or 'none'}")

    print("\n-- DNS")
    try:
        print(f"  {host} -> {sorted({a[4][0] for a in socket.getaddrinfo(host, 443)})}")
    except OSError as e:
        print(f"  {host} -> FAILED {e}")

    body = {"model": model, "messages": [{"role": "user", "content": "Say ok"}], "max_tokens": 5}
    gh = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
    for trust_env in (True, False):
        for extra in ({}, gh):
            label = f"proxy={'system' if trust_env else 'none'} headers={'github' if extra else 'plain'}"
            try:
                with httpx.Client(trust_env=trust_env, timeout=30, follow_redirects=False) as c:
                    r = c.post(url, json=body, headers={"Authorization": f"Bearer {key}", **extra})
                print(f"\n-- {label}: HTTP {r.status_code}  content-type={r.headers.get('content-type')}  "
                      f"server={r.headers.get('server')}  via={r.headers.get('via')}")
                print(f"   body: {r.text[:250]!r}")
            except httpx.HTTPError as e:
                print(f"\n-- {label}: FAILED {type(e).__name__}: {str(e)[:200]}")


if __name__ == "__main__":
    main()
