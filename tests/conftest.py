"""Shared fixtures for integration tests.

A single StealthySession is created once per test session and reused across
all tests to avoid re-solving Cloudflare on every request.
"""
import sys
import os
import time
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from scrapling.fetchers import StealthySession


@pytest.fixture(scope="session")
def browser():
    """Stealth browser session, shared for the entire test run."""
    with StealthySession(
        headless=True,
        solve_cloudflare=True,
        block_ads=True,
        block_webrtc=True,
    ) as s:
        yield s


def fetch_page1(session, delay: float = 4.0, **filter_kwargs) -> str:
    """Fetch page 1 for a given filter combination and return HTML."""
    import config
    url = config.build_url(1, **filter_kwargs)
    time.sleep(delay)
    resp = session.fetch(url, google_search=False)
    raw = resp.body if hasattr(resp, "body") else resp.html_content
    html = raw.decode("utf-8") if isinstance(raw, bytes) else raw
    assert "__NEXT_DATA__" in html, (
        f"Cloudflare blocked — no __NEXT_DATA__ in response.\nURL: {url[:120]}"
    )
    return html
