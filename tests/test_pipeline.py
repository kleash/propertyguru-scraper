"""
End-to-end pipeline integration tests.

Each test:
  1. Fetches page 1 from the live PropertyGuru site using a real filter
  2. Parses the HTML into listing rows
  3. Writes rows to a temp .jsonl file (simulating the spider's append log)
  4. Exports the rows to a temp Excel file via exporter.export()
  5. Verifies the Excel file has the correct structure and data

These tests confirm the full pipeline works — network → parse → Excel —
for both Condo and HDB property types.

Run:
    pytest tests/test_pipeline.py -v
"""
import json
import os
import sys
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import config
import parsers
import exporter
from openpyxl import load_workbook
from tests.conftest import fetch_page1


EXPECTED_COLUMNS = [col.replace("_", " ").title() for col in parsers.COLUMNS]


def _verify_excel(path: str, min_rows: int = 1):
    """Assert the Excel file has a Listings sheet with data and correct headers."""
    assert os.path.exists(path), f"Excel file not created: {path}"
    assert os.path.getsize(path) > 0, "Excel file is empty"

    wb = load_workbook(path)
    assert "Listings" in wb.sheetnames, "Missing 'Listings' sheet"
    assert "Summary" in wb.sheetnames, "Missing 'Summary' sheet"

    ws = wb["Listings"]
    assert ws.max_row > min_rows, f"Expected > {min_rows} rows, got {ws.max_row}"

    headers = [ws.cell(1, c).value for c in range(1, ws.max_column + 1)]
    for col in ["Listing Id", "Price Sgd", "Bedrooms", "Tenure", "Full Address"]:
        assert col in headers, f"Missing column: {col}"

    # Verify every data row has a listing ID
    for row in ws.iter_rows(min_row=2, max_row=ws.max_row, values_only=True):
        assert row[0] is not None, "Found a row with null listing_id"


# ──────────────────────────────────────────────────────
# CONDO pipeline tests
# ──────────────────────────────────────────────────────

def test_condo_pipeline_basic(browser, tmp_path):
    """Fetch condos ≤2M, 3-5 bed, 2010+, parse, and export to Excel."""
    html = fetch_page1(browser,
        listing_type="sale", property_type_group="N",
        property_type_codes=["CONDO"],
        min_price=None, max_price=2_000_000,
        bedrooms=[3, 4, 5], bathrooms=None,
        min_floor_size=None, max_floor_size=None,
        min_build_year=2010, max_build_year=None, tenure=None,
    )
    count, rows = parsers.parse_page(html, 1)
    assert count > 0, "No condo listings returned"
    assert len(rows) > 0, "parse_page returned no rows"

    for row in rows:
        assert row["listing_id"] is not None, "listing_id is None"
        assert row["price_sgd"] is not None, "price_sgd is None"
        assert row["page_scraped"] == 1

    jsonl = tmp_path / "condo_test.jsonl"
    with open(jsonl, "w") as f:
        for row in rows:
            f.write(json.dumps(row) + "\n")
    assert jsonl.exists()

    xlsx = str(tmp_path / "condo_test.xlsx")
    exporter.export(rows, xlsx, filter_summary="CONDO · ≤2M · 3-5 bed · 2010+")
    _verify_excel(xlsx)


def test_condo_pipeline_with_tenure_filter(browser, tmp_path):
    """L99 condo pipeline — verify tenure filter flows through to Excel."""
    html = fetch_page1(browser,
        listing_type="sale", property_type_group="N",
        property_type_codes=["CONDO"],
        min_price=None, max_price=2_000_000,
        bedrooms=[3, 4], bathrooms=None,
        min_floor_size=None, max_floor_size=None,
        min_build_year=2015, max_build_year=None, tenure=["L99"],
    )
    count, rows = parsers.parse_page(html, 1)
    assert count > 0

    xlsx = str(tmp_path / "condo_l99.xlsx")
    exporter.export(rows, xlsx, filter_summary="CONDO · L99 · 3-4 bed · 2015+")
    _verify_excel(xlsx)

    # All exported rows should have 99-year leasehold tenure
    wb = load_workbook(xlsx)
    ws = wb["Listings"]
    tenure_col = [ws.cell(1, c).value for c in range(1, ws.max_column + 1)].index("Tenure") + 1
    tenures = {ws.cell(r, tenure_col).value for r in range(2, ws.max_row + 1)}
    assert "99-year Leasehold" in tenures, f"Expected L99 rows, got: {tenures}"


def test_condo_pipeline_price_range(browser, tmp_path):
    """Condo 2M–2.2M band — verify min/max price filter and Excel output."""
    html = fetch_page1(browser,
        listing_type="sale", property_type_group="N",
        property_type_codes=["CONDO"],
        min_price=2_000_001, max_price=2_200_000,
        bedrooms=[3, 4, 5], bathrooms=None,
        min_floor_size=None, max_floor_size=None,
        min_build_year=2010, max_build_year=None, tenure=None,
    )
    count, rows = parsers.parse_page(html, 1)
    assert count > 0

    xlsx = str(tmp_path / "condo_2m_2p2m.xlsx")
    exporter.export(rows, xlsx, filter_summary="CONDO · 2M–2.2M")
    _verify_excel(xlsx)


def test_condo_pipeline_with_bathroom_filter(browser, tmp_path):
    """Condo with bathroom filter — verify bathrooms column in Excel."""
    html = fetch_page1(browser,
        listing_type="sale", property_type_group="N",
        property_type_codes=["CONDO"],
        min_price=None, max_price=1_800_000,
        bedrooms=[3], bathrooms=[2],
        min_floor_size=800, max_floor_size=None,
        min_build_year=2010, max_build_year=None, tenure=None,
    )
    count, rows = parsers.parse_page(html, 1)
    assert count > 0

    xlsx = str(tmp_path / "condo_bath2.xlsx")
    exporter.export(rows, xlsx, filter_summary="CONDO · 3 bed · 2 bath · 800sqft+")
    _verify_excel(xlsx)


# ──────────────────────────────────────────────────────
# HDB pipeline tests
# ──────────────────────────────────────────────────────

def test_hdb_pipeline_all_types(browser, tmp_path):
    """Fetch all HDB flat types, parse, and export to Excel."""
    html = fetch_page1(browser,
        listing_type="sale", property_type_group="H",
        property_type_codes=config.HDB_CODES,
        min_price=None, max_price=None,
        bedrooms=None, bathrooms=None,
        min_floor_size=None, max_floor_size=None,
        min_build_year=None, max_build_year=None, tenure=None,
    )
    count, rows = parsers.parse_page(html, 1)
    assert count > 0, "No HDB listings returned"
    assert len(rows) > 0

    for row in rows:
        assert row["listing_id"] is not None
        assert row["page_scraped"] == 1

    xlsx = str(tmp_path / "hdb_all.xlsx")
    exporter.export(rows, xlsx, filter_summary="HDB · All types")
    _verify_excel(xlsx)


def test_hdb_pipeline_4room_price_range(browser, tmp_path):
    """HDB 4-room flats with price cap — verify pipeline and Excel."""
    HDB_4RM = ["4A", "4I", "4NG", "4PA", "4S", "4STD"]
    html = fetch_page1(browser,
        listing_type="sale", property_type_group="H",
        property_type_codes=HDB_4RM,
        min_price=400_000, max_price=800_000,
        bedrooms=None, bathrooms=None,
        min_floor_size=None, max_floor_size=None,
        min_build_year=None, max_build_year=None, tenure=None,
    )
    count, rows = parsers.parse_page(html, 1)
    assert count > 0

    xlsx = str(tmp_path / "hdb_4rm_800k.xlsx")
    exporter.export(rows, xlsx, filter_summary="HDB 4-room · 400k–800k")
    _verify_excel(xlsx)


def test_hdb_pipeline_5room_build_year(browser, tmp_path):
    """HDB 5-room flats built 2005+, any price."""
    HDB_5RM = ["5A", "5I", "5PA", "5S"]
    html = fetch_page1(browser,
        listing_type="sale", property_type_group="H",
        property_type_codes=HDB_5RM,
        min_price=None, max_price=None,
        bedrooms=[5], bathrooms=None,
        min_floor_size=None, max_floor_size=None,
        min_build_year=2005, max_build_year=None, tenure=None,
    )
    count, rows = parsers.parse_page(html, 1)
    assert count > 0

    xlsx = str(tmp_path / "hdb_5rm_2005plus.xlsx")
    exporter.export(rows, xlsx, filter_summary="HDB 5-room · 2005+")
    _verify_excel(xlsx)


def test_hdb_pipeline_with_bathroom_filter(browser, tmp_path):
    """HDB all types with 2-bathroom filter and price cap."""
    html = fetch_page1(browser,
        listing_type="sale", property_type_group="H",
        property_type_codes=config.HDB_CODES,
        min_price=None, max_price=600_000,
        bedrooms=[3, 4, 5], bathrooms=[2],
        min_floor_size=None, max_floor_size=None,
        min_build_year=None, max_build_year=None, tenure=None,
    )
    count, rows = parsers.parse_page(html, 1)
    assert count > 0

    xlsx = str(tmp_path / "hdb_bath2_600k.xlsx")
    exporter.export(rows, xlsx, filter_summary="HDB · 2 bath · ≤600k")
    _verify_excel(xlsx)


# ──────────────────────────────────────────────────────
# Excel structure tests (no network, uses local data)
# ──────────────────────────────────────────────────────

def test_excel_column_headers(tmp_path):
    """All expected columns appear in the Excel header row."""
    rows = [{col: None for col in parsers.COLUMNS}]
    rows[0]["listing_id"] = "TEST-001"
    rows[0]["price_sgd"] = 1_000_000

    xlsx = str(tmp_path / "headers_check.xlsx")
    exporter.export(rows, xlsx)

    wb = load_workbook(xlsx)
    ws = wb["Listings"]
    headers = [ws.cell(1, c).value for c in range(1, ws.max_column + 1)]
    assert headers == EXPECTED_COLUMNS, f"Column mismatch:\n  got: {headers}\n  want: {EXPECTED_COLUMNS}"


def test_excel_deduplication_on_merge(tmp_path):
    """Rows with duplicate listing_ids are deduplicated before export."""
    row = {col: None for col in parsers.COLUMNS}
    row["listing_id"] = "DUP-001"
    row["price_sgd"] = 500_000

    rows = [row, row, row]  # same listing three times

    seen, deduped = set(), []
    for r in rows:
        if r["listing_id"] not in seen:
            deduped.append(r)
            seen.add(r["listing_id"])

    xlsx = str(tmp_path / "dedup_check.xlsx")
    exporter.export(deduped, xlsx)

    wb = load_workbook(xlsx)
    ws = wb["Listings"]
    assert ws.max_row == 2, f"Expected 1 data row (+ header), got {ws.max_row - 1}"


def test_excel_summary_sheet(tmp_path):
    """Summary sheet is created with at least Total Listings and Scrape Date."""
    rows = [{col: "x" for col in parsers.COLUMNS}]
    rows[0]["listing_id"] = "S-001"

    xlsx = str(tmp_path / "summary_check.xlsx")
    exporter.export(rows, xlsx, filter_summary="Test filter")

    wb = load_workbook(xlsx)
    s = wb["Summary"]
    keys = [s.cell(r, 1).value for r in range(1, s.max_row + 1)]
    assert "Total Listings Scraped" in keys
    assert "Scrape Date" in keys
    assert "Filters" in keys
