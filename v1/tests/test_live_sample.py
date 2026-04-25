"""Live smoke test — fetches 1 real page. Requires network + Cloudflare bypass."""
import sys
import os
import pytest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from scrapling.fetchers import StealthySession
import config
from parsers import parse_page


@pytest.mark.live
def test_live_one_page():
    with StealthySession(
        headless=True,
        solve_cloudflare=True,
        disable_resources=True,
    ) as session:
        response = session.fetch(config.build_url(1), google_search=False)
        raw = response.body if hasattr(response, "body") else response.html_content
        html = raw.decode("utf-8") if isinstance(raw, bytes) else raw
        assert "__NEXT_DATA__" in html, "Cloudflare was not bypassed — no JSON data in response"
        count, rows = parse_page(html, 1)
        assert count >= 100, f"suspiciously low result count: {count}"
        assert len(rows) > 0, "no rows parsed from page 1"
