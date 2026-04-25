"""Integration test — parses a saved real page (offline replay)."""
import os
import sys
import pytest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from parsers import parse_page

FIXTURE = os.path.join(os.path.dirname(__file__), "fixtures", "sample_page.html")


@pytest.mark.skipif(not os.path.exists(FIXTURE), reason="fixture not saved yet — run save_fixture.py")
def test_parse_real_page():
    html = open(FIXTURE, encoding="utf-8").read()
    count, rows = parse_page(html, 1)

    assert count > 0, "result count should be positive"
    assert 1 <= len(rows) <= 25, f"expected 1–25 rows, got {len(rows)}"

    for r in rows:
        assert r["listing_id"] is not None, "listing_id missing"
        assert r["bedrooms"] in (3, 4, 5, None), f"unexpected bedroom count: {r['bedrooms']}"
        if r["price_sgd"] is not None:
            # PropertyGuru sometimes returns "featured" or "sponsored" results slightly outside filter range.
            # We'll just check it's a positive number.
            assert r["price_sgd"] > 0, f"price should be positive: {r['price_sgd']}"
        assert r["page_scraped"] == 1
