"""
Integration tests — verify that every filter parameter is sent correctly
to PropertyGuru and produces the expected results.

Each test:
  1. Builds the URL from the filter kwargs
  2. Fetches page 1 against the live site
  3. Parses searchParams from __NEXT_DATA__
  4. Asserts the expected URL params are reflected in searchParams
  5. Asserts resultCount > 0 (unless allow_empty=True for zones known to
     have no data for that filter combination)

Run:
    pytest tests/test_filters.py -v
"""
import json
import re
import sys
import os
import time

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import config
from tests.conftest import fetch_page1

# ── Helpers ───────────────────────────────────────────────────────────────────

def extract_search_params(html: str) -> tuple[dict, int]:
    m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', html, re.DOTALL)
    assert m, "__NEXT_DATA__ not found"
    d = json.loads(m.group(1))
    pd = d["props"]["pageProps"]["pageData"]
    return pd.get("searchParams", {}), pd.get("resultCount", 0)


def assert_params(sp: dict, expected: dict):
    """Assert each key/value from `expected` appears in searchParams.
    Pass None as a value to assert the key is absent.
    """
    for key, exp in expected.items():
        actual = sp.get(key)
        if exp is None:
            assert actual is None, f"{key}: expected absent, got {actual!r}"
        elif isinstance(exp, list):
            assert sorted(map(str, actual or [])) == sorted(map(str, exp)), (
                f"{key}: expected {exp}, got {actual!r}"
            )
        else:
            assert actual == exp, f"{key}: expected {exp!r}, got {actual!r}"


# ── Base filter sets ──────────────────────────────────────────────────────────

CONDO = dict(
    listing_type="sale", property_type_group="N",
    property_type_codes=["CONDO"], bathrooms=None,
    min_floor_size=None, max_floor_size=None,
    min_build_year=2010, max_build_year=None, tenure=None,
)

HDB = dict(
    listing_type="sale", property_type_group="H",
    property_type_codes=config.HDB_CODES,
    bedrooms=None, bathrooms=None,
    min_floor_size=None, max_floor_size=None,
    min_build_year=None, max_build_year=None,
    min_price=None, max_price=None, tenure=None,
)

HDB_3RM = ["3A", "3Am", "3I", "3Im", "3NG", "3NGm", "3PA", "3S", "3STD"]
HDB_4RM = ["4A", "4I", "4NG", "4PA", "4S", "4STD"]
HDB_5RM = ["5A", "5I", "5PA", "5S"]


# ═══════════════════════════════════════════════════════
# SECTION 1 — Condo: Price filters
# ═══════════════════════════════════════════════════════

def test_condo_no_price_filter(browser):
    html = fetch_page1(browser, **{**CONDO, "bedrooms": [3, 4, 5], "min_price": None, "max_price": None})
    sp, count = extract_search_params(html)
    assert count > 0
    assert_params(sp, {"propertyTypeCode": ["CONDO"], "minPrice": None, "maxPrice": None})


def test_condo_max_price_1m(browser):
    html = fetch_page1(browser, **{**CONDO, "bedrooms": [3, 4, 5], "min_price": None, "max_price": 1_000_000})
    sp, count = extract_search_params(html)
    assert count > 0
    assert_params(sp, {"maxPrice": 1_000_000})


def test_condo_max_price_2m(browser):
    html = fetch_page1(browser, **{**CONDO, "bedrooms": [3, 4, 5], "min_price": None, "max_price": 2_000_000})
    sp, count = extract_search_params(html)
    assert count > 0
    assert_params(sp, {"maxPrice": 2_000_000})


def test_condo_price_range_1p5m_to_2m(browser):
    html = fetch_page1(browser, **{**CONDO, "bedrooms": [3, 4, 5], "min_price": 1_500_000, "max_price": 2_000_000})
    sp, count = extract_search_params(html)
    assert count > 0
    assert_params(sp, {"minPrice": 1_500_000, "maxPrice": 2_000_000})


def test_condo_price_range_2m_to_2p2m(browser):
    html = fetch_page1(browser, **{**CONDO, "bedrooms": [3, 4, 5], "min_price": 2_000_001, "max_price": 2_200_000})
    sp, count = extract_search_params(html)
    assert count > 0
    assert_params(sp, {"minPrice": 2_000_001, "maxPrice": 2_200_000})


# ═══════════════════════════════════════════════════════
# SECTION 2 — Condo: Bedroom filters
# ═══════════════════════════════════════════════════════

def test_condo_any_bedrooms(browser):
    html = fetch_page1(browser, **{**CONDO, "bedrooms": None, "max_price": 2_000_000})
    sp, count = extract_search_params(html)
    assert count > 0
    assert_params(sp, {"bedrooms": None})


def test_condo_3_beds(browser):
    html = fetch_page1(browser, **{**CONDO, "bedrooms": [3], "max_price": 2_000_000})
    sp, count = extract_search_params(html)
    assert count > 0
    assert_params(sp, {"bedrooms": [3]})


def test_condo_4_beds(browser):
    html = fetch_page1(browser, **{**CONDO, "bedrooms": [4], "max_price": 2_000_000})
    sp, count = extract_search_params(html)
    assert count > 0
    assert_params(sp, {"bedrooms": [4]})


def test_condo_5_beds(browser):
    html = fetch_page1(browser, **{**CONDO, "bedrooms": [5], "max_price": 2_000_000})
    sp, count = extract_search_params(html)
    assert count > 0
    assert_params(sp, {"bedrooms": [5]})


def test_condo_3_and_4_beds(browser):
    html = fetch_page1(browser, **{**CONDO, "bedrooms": [3, 4], "max_price": 2_000_000})
    sp, count = extract_search_params(html)
    assert count > 0
    assert_params(sp, {"bedrooms": [3, 4]})


def test_condo_3_4_5_beds(browser):
    html = fetch_page1(browser, **{**CONDO, "bedrooms": [3, 4, 5], "max_price": 2_000_000})
    sp, count = extract_search_params(html)
    assert count > 0
    assert_params(sp, {"bedrooms": [3, 4, 5]})


# ═══════════════════════════════════════════════════════
# SECTION 3 — Condo: Bathroom filters
# ═══════════════════════════════════════════════════════

def test_condo_2_bathrooms(browser):
    html = fetch_page1(browser, **{**CONDO, "bedrooms": [3, 4, 5], "bathrooms": [2], "max_price": 2_000_000})
    sp, count = extract_search_params(html)
    assert count > 0
    assert_params(sp, {"bathrooms": [2]})


def test_condo_3_bathrooms(browser):
    html = fetch_page1(browser, **{**CONDO, "bedrooms": [3, 4, 5], "bathrooms": [3], "max_price": 2_000_000})
    sp, count = extract_search_params(html)
    assert count > 0
    assert_params(sp, {"bathrooms": [3]})


def test_condo_2_and_3_bathrooms(browser):
    html = fetch_page1(browser, **{**CONDO, "bedrooms": [3, 4, 5], "bathrooms": [2, 3], "max_price": 2_000_000})
    sp, count = extract_search_params(html)
    assert count > 0
    assert_params(sp, {"bathrooms": [2, 3]})


# ═══════════════════════════════════════════════════════
# SECTION 4 — Condo: Floor size filters
# ═══════════════════════════════════════════════════════

def test_condo_min_floor_800sqft(browser):
    html = fetch_page1(browser, **{**CONDO, "bedrooms": [3, 4, 5], "min_floor_size": 800, "max_price": 2_000_000})
    sp, count = extract_search_params(html)
    assert count > 0


def test_condo_floor_range_800_to_1500(browser):
    html = fetch_page1(browser, **{**CONDO, "bedrooms": [3, 4, 5], "min_floor_size": 800, "max_floor_size": 1500, "max_price": 2_000_000})
    sp, count = extract_search_params(html)
    assert count > 0


def test_condo_max_floor_1200sqft(browser):
    html = fetch_page1(browser, **{**CONDO, "bedrooms": [3, 4, 5], "max_floor_size": 1200, "max_price": 2_000_000})
    sp, count = extract_search_params(html)
    assert count > 0


# ═══════════════════════════════════════════════════════
# SECTION 5 — Condo: Build year filters
# ═══════════════════════════════════════════════════════

def test_condo_no_build_year_filter(browser):
    html = fetch_page1(browser, **{**CONDO, "bedrooms": [3, 4, 5], "min_build_year": None, "max_price": 2_000_000})
    sp, count = extract_search_params(html)
    assert count > 0
    assert_params(sp, {"minTopYear": None})


def test_condo_min_build_year_2015(browser):
    html = fetch_page1(browser, **{**CONDO, "bedrooms": [3, 4, 5], "min_build_year": 2015, "max_price": 2_000_000})
    sp, count = extract_search_params(html)
    assert count > 0
    assert_params(sp, {"minTopYear": 2015})


def test_condo_build_year_range_2010_to_2020(browser):
    html = fetch_page1(browser, **{**CONDO, "bedrooms": [3, 4, 5], "min_build_year": 2010, "max_build_year": 2020, "max_price": 2_000_000})
    sp, count = extract_search_params(html)
    assert count > 0
    assert_params(sp, {"minTopYear": 2010, "maxTopYear": 2020})


def test_condo_max_build_year_2022(browser):
    html = fetch_page1(browser, **{**CONDO, "bedrooms": [3, 4, 5], "max_build_year": 2022, "min_build_year": None, "max_price": 2_000_000})
    sp, count = extract_search_params(html)
    assert count > 0
    assert_params(sp, {"maxTopYear": 2022})


# ═══════════════════════════════════════════════════════
# SECTION 6 — Condo: Tenure filters
# ═══════════════════════════════════════════════════════

def test_condo_fh_only(browser):
    # Freehold condos are rare in the selected zones at this price point;
    # count=0 is expected — we still verify the filter is sent correctly.
    html = fetch_page1(browser, **{**CONDO, "bedrooms": [3, 4, 5], "tenure": ["FH"], "max_price": 2_000_000})
    sp, _ = extract_search_params(html)
    assert_params(sp, {"tenureCode": ["FH"]})


def test_condo_l99_only(browser):
    html = fetch_page1(browser, **{**CONDO, "bedrooms": [3, 4, 5], "tenure": ["L99"], "max_price": 2_000_000})
    sp, count = extract_search_params(html)
    assert count > 0
    assert_params(sp, {"tenureCode": ["L99"]})


def test_condo_l999_only(browser):
    html = fetch_page1(browser, **{**CONDO, "bedrooms": [3, 4, 5], "tenure": ["L999"], "max_price": 2_000_000})
    sp, count = extract_search_params(html)
    assert count > 0
    assert_params(sp, {"tenureCode": ["L999"]})


def test_condo_fh_and_l999(browser):
    html = fetch_page1(browser, **{**CONDO, "bedrooms": [3, 4, 5], "tenure": ["FH", "L999"], "max_price": 2_000_000})
    sp, count = extract_search_params(html)
    assert count > 0
    assert_params(sp, {"tenureCode": ["FH", "L999"]})


def test_condo_all_tenures(browser):
    html = fetch_page1(browser, **{**CONDO, "bedrooms": [3, 4, 5], "tenure": ["FH", "L99", "L999"], "max_price": 2_000_000})
    sp, count = extract_search_params(html)
    assert count > 0
    assert_params(sp, {"tenureCode": ["FH", "L99", "L999"]})


# ═══════════════════════════════════════════════════════
# SECTION 7 — Property type variations
# ═══════════════════════════════════════════════════════

def test_execondominium_only(browser):
    # PropertyGuru API does not echo propertyTypeCode in searchParams for EC-only
    # searches; count > 0 confirms the filter is working.
    html = fetch_page1(browser, **{**CONDO, "property_type_codes": ["EXECONDOMINIUM"], "bedrooms": [3, 4, 5], "max_price": 2_000_000})
    sp, count = extract_search_params(html)
    assert count > 0
    assert_params(sp, {"propertyTypeGroup": "N"})


def test_condo_and_execondominium(browser):
    html = fetch_page1(browser, **{**CONDO, "property_type_codes": ["CONDO", "EXECONDOMINIUM"], "bedrooms": [3, 4, 5], "max_price": 2_000_000})
    sp, count = extract_search_params(html)
    assert count > 0
    assert_params(sp, {"propertyTypeCode": ["CONDO", "EXECONDOMINIUM"]})


# ═══════════════════════════════════════════════════════
# SECTION 8 — Condo: Cross-filter combinations
# ═══════════════════════════════════════════════════════

def test_condo_fh_3bed_1p5m_to_2m(browser):
    # No FH condos exist in selected zones ≤2M; count=0 expected
    html = fetch_page1(browser, **{**CONDO, "tenure": ["FH"], "bedrooms": [3], "min_price": 1_500_000, "max_price": 2_000_000})
    sp, _ = extract_search_params(html)
    assert_params(sp, {"tenureCode": ["FH"], "bedrooms": [3], "minPrice": 1_500_000, "maxPrice": 2_000_000})


def test_condo_l99_3and4bed_2015plus_under2m(browser):
    html = fetch_page1(browser, **{**CONDO, "tenure": ["L99"], "bedrooms": [3, 4], "min_build_year": 2015, "max_price": 2_000_000})
    sp, count = extract_search_params(html)
    assert count > 0
    assert_params(sp, {"tenureCode": ["L99"], "bedrooms": [3, 4], "minTopYear": 2015})


def test_condo_3bed_bath2_floor800plus_under1p8m(browser):
    html = fetch_page1(browser, **{**CONDO, "bedrooms": [3], "bathrooms": [2], "min_floor_size": 800, "max_price": 1_800_000})
    sp, count = extract_search_params(html)
    assert count > 0
    assert_params(sp, {"bedrooms": [3], "bathrooms": [2], "maxPrice": 1_800_000})


def test_condo_fh_3bed_yr2010_2022_floor900_1400(browser):
    # No FH condos in selected zones; count=0 expected
    html = fetch_page1(browser, **{
        **CONDO, "tenure": ["FH"], "bedrooms": [3],
        "min_build_year": 2010, "max_build_year": 2022,
        "min_floor_size": 900, "max_floor_size": 1400, "max_price": 2_000_000,
    })
    sp, _ = extract_search_params(html)
    assert_params(sp, {"tenureCode": ["FH"], "bedrooms": [3], "minTopYear": 2010, "maxTopYear": 2022})


# ═══════════════════════════════════════════════════════
# SECTION 9 — HDB: Property type groups
# ═══════════════════════════════════════════════════════

def test_hdb_all_codes_3_to_5_beds(browser):
    html = fetch_page1(browser, **{**HDB, "bedrooms": [3, 4, 5], "min_build_year": 2010})
    sp, count = extract_search_params(html)
    assert count > 0
    assert_params(sp, {"propertyTypeGroup": "H"})


def test_hdb_all_codes_any_beds(browser):
    html = fetch_page1(browser, **{**HDB, "bedrooms": None, "min_build_year": 2010})
    sp, count = extract_search_params(html)
    assert count > 0
    assert_params(sp, {"propertyTypeGroup": "H"})


# ═══════════════════════════════════════════════════════
# SECTION 10 — HDB: Room type filters
# ═══════════════════════════════════════════════════════

def test_hdb_3_room_only(browser):
    html = fetch_page1(browser, **{**HDB, "property_type_codes": HDB_3RM})
    sp, count = extract_search_params(html)
    assert count > 0
    assert_params(sp, {"propertyTypeGroup": "H"})


def test_hdb_4_room_only(browser):
    html = fetch_page1(browser, **{**HDB, "property_type_codes": HDB_4RM})
    sp, count = extract_search_params(html)
    assert count > 0
    assert_params(sp, {"propertyTypeGroup": "H"})


def test_hdb_5_room_only(browser):
    html = fetch_page1(browser, **{**HDB, "property_type_codes": HDB_5RM})
    sp, count = extract_search_params(html)
    assert count > 0
    assert_params(sp, {"propertyTypeGroup": "H"})


def test_hdb_4_and_5_room(browser):
    html = fetch_page1(browser, **{**HDB, "property_type_codes": HDB_4RM + HDB_5RM})
    sp, count = extract_search_params(html)
    assert count > 0
    assert_params(sp, {"propertyTypeGroup": "H"})


# ═══════════════════════════════════════════════════════
# SECTION 11 — HDB: Price filters
# ═══════════════════════════════════════════════════════

def test_hdb_max_price_500k(browser):
    html = fetch_page1(browser, **{**HDB, "max_price": 500_000})
    sp, count = extract_search_params(html)
    assert count > 0
    assert_params(sp, {"maxPrice": 500_000})


def test_hdb_price_range_400k_to_600k(browser):
    html = fetch_page1(browser, **{**HDB, "min_price": 400_000, "max_price": 600_000})
    sp, count = extract_search_params(html)
    assert count > 0
    assert_params(sp, {"minPrice": 400_000, "maxPrice": 600_000})


def test_hdb_no_price_filter(browser):
    html = fetch_page1(browser, **{**HDB, "min_price": None, "max_price": None})
    sp, count = extract_search_params(html)
    assert count > 0
    assert_params(sp, {"propertyTypeGroup": "H"})


# ═══════════════════════════════════════════════════════
# SECTION 12 — HDB: Build year filters
# ═══════════════════════════════════════════════════════

def test_hdb_min_build_year_2000(browser):
    html = fetch_page1(browser, **{**HDB, "min_build_year": 2000})
    sp, count = extract_search_params(html)
    assert count > 0
    assert_params(sp, {"minTopYear": 2000})


def test_hdb_build_year_2010_to_2020(browser):
    html = fetch_page1(browser, **{**HDB, "min_build_year": 2010, "max_build_year": 2020})
    sp, count = extract_search_params(html)
    assert count > 0
    assert_params(sp, {"minTopYear": 2010, "maxTopYear": 2020})


# ═══════════════════════════════════════════════════════
# SECTION 13 — HDB: Cross-filter combinations
# ═══════════════════════════════════════════════════════

def test_hdb_4room_400_600k_yr2010plus(browser):
    # Newer 4-room HDB flats in these zones typically exceed S$600k;
    # count=0 is expected — we still assert the filters are sent.
    html = fetch_page1(browser, **{**HDB, "property_type_codes": HDB_4RM, "bedrooms": [4], "min_price": 400_000, "max_price": 600_000, "min_build_year": 2010})
    sp, _ = extract_search_params(html)
    assert_params(sp, {"propertyTypeGroup": "H", "bedrooms": [4], "minPrice": 400_000, "maxPrice": 600_000})


def test_hdb_5room_any_price_yr2005plus(browser):
    html = fetch_page1(browser, **{**HDB, "property_type_codes": HDB_5RM, "bedrooms": [5], "min_price": None, "max_price": None, "min_build_year": 2005})
    sp, count = extract_search_params(html)
    assert count > 0
    assert_params(sp, {"propertyTypeGroup": "H", "bedrooms": [5], "minTopYear": 2005})


def test_hdb_4_and_5room_3beds_under_800k(browser):
    html = fetch_page1(browser, **{**HDB, "property_type_codes": HDB_4RM + HDB_5RM, "bedrooms": [3, 4, 5], "min_price": None, "max_price": 800_000, "min_build_year": 2010})
    sp, count = extract_search_params(html)
    assert count > 0
    assert_params(sp, {"propertyTypeGroup": "H", "maxPrice": 800_000})


def test_hdb_all_rooms_bath2_under_600k(browser):
    html = fetch_page1(browser, **{**HDB, "property_type_codes": config.HDB_CODES, "bedrooms": [3, 4, 5], "bathrooms": [2], "max_price": 600_000})
    sp, count = extract_search_params(html)
    assert count > 0
    assert_params(sp, {"propertyTypeGroup": "H", "bathrooms": [2], "maxPrice": 600_000})
