"""Run once to capture a real page for offline integration tests.

Usage:
    cd /path/to/propertyguru-scrapper
    .venv/bin/python tests/fixtures/save_fixture.py
"""
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))

from scrapling.fetchers import StealthySession
import config

OUT = os.path.join(os.path.dirname(__file__), "sample_page.html")

with StealthySession(
    headless=True,
    solve_cloudflare=True,
    disable_resources=True,
) as s:
    print(f"Fetching {config.build_url(1)[:80]}...")
    page = s.fetch(config.build_url(1), google_search=False)
    raw = page.body if hasattr(page, "body") else page.html_content
    html = raw.decode("utf-8") if isinstance(raw, bytes) else raw
    if "__NEXT_DATA__" not in html:
        print("ERROR: Cloudflare was not bypassed. Try again or run with headless=False.")
        sys.exit(1)
    with open(OUT, "w", encoding="utf-8") as f:
        f.write(html)
    print(f"Saved {len(html):,} chars → {OUT}")
