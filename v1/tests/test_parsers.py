"""Unit tests for parsers.py — all offline, zero network."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest
from parsers import (
    parse_psf, parse_build_year, decode_tenure,
    get_feature, extract_listing, extract_next_data_json,
)


class TestParsePSF:
    def test_standard(self):
        assert parse_psf("S$ 1,747.21 psf") == 1747.21

    def test_no_decimal(self):
        assert parse_psf("S$ 1,500 psf") == 1500.0

    def test_none(self):
        assert parse_psf(None) is None

    def test_empty(self):
        assert parse_psf("") is None

    def test_no_comma(self):
        assert parse_psf("S$ 900 psf") == 900.0


class TestBuildYear:
    def test_built(self):
        assert parse_build_year("Built: 2020") == 2020

    def test_new_project(self):
        assert parse_build_year("New Project: 2026") == 2026

    def test_none(self):
        assert parse_build_year(None) is None

    def test_no_year(self):
        assert parse_build_year("Unknown") is None


class TestTenure:
    def test_fh(self):
        assert decode_tenure("FH") == "Freehold"

    def test_l99(self):
        assert decode_tenure("L99") == "99-year Leasehold"

    def test_l999(self):
        assert decode_tenure("L999") == "999-year Leasehold"

    def test_none(self):
        assert decode_tenure(None) == "Unknown"

    def test_unknown_code(self):
        assert decode_tenure("L30") == "L30"


class TestGetFeature:
    FEATURES_FLAT = [
        {"text": "Condominium", "dataAutomationId": "listing-card-v2-unit-type"},
        {"text": "Built: 2020", "dataAutomationId": "listing-card-v2-build-year"},
    ]
    FEATURES_NESTED = [
        [
            {"text": "Condo", "dataAutomationId": "listing-card-v2-unit-type"},
        ]
    ]

    def test_flat_match(self):
        assert get_feature(self.FEATURES_FLAT, "listing-card-v2-unit-type") == "Condominium"

    def test_flat_build_year(self):
        assert get_feature(self.FEATURES_FLAT, "listing-card-v2-build-year") == "Built: 2020"

    def test_nested_match(self):
        assert get_feature(self.FEATURES_NESTED, "listing-card-v2-unit-type") == "Condo"

    def test_no_match(self):
        assert get_feature(self.FEATURES_FLAT, "listing-card-v2-nonexistent") is None

    def test_empty(self):
        assert get_feature([], "anything") is None

    def test_none(self):
        assert get_feature(None, "anything") is None


class TestExtractListing:
    BASE_LD = {
        "id": 500085887,
        "localizedTitle": "Test Condo",
        "fullAddress": "1 Test Rd",
        "bedrooms": 3,
        "bathrooms": 3,
        "floorArea": 1076,
        "price": {"value": 1880000, "pretty": "S$ 1,880,000"},
        "pricePerArea": {"localeStringValue": "S$ 1,747.21 psf"},
        "additionalData": {
            "tenure": "L99",
            "districtCode": "D19",
            "districtText": "Hougang / Punggol / Sengkang",
            "regionText": "North-East Region",
        },
        "listingFeatures": [
            {"text": "Condominium", "dataAutomationId": "listing-card-v2-unit-type"},
            {"text": "Built: 2020", "dataAutomationId": "listing-card-v2-build-year"},
        ],
        "agent": {"name": "John Doe"},
        "agency": {"name": "PropNex"},
        "mrt": {"nearbyText": "5 min walk to Hougang MRT"},
        "property": {"newProject": False},
        "postedOn": {"text": "22 Apr 2026"},
        "statusCode": "ACT",
        "isVerified": True,
        "isDeveloperListing": False,
        "url": "https://www.propertyguru.com.sg/listing/500085887",
    }

    def test_full_extraction(self):
        row = extract_listing(self.BASE_LD, page_num=1)
        assert row["listing_id"] == 500085887
        assert row["title"] == "Test Condo"
        assert row["price_sgd"] == 1880000
        assert row["price_psf"] == 1747.21
        assert row["tenure"] == "99-year Leasehold"
        assert row["tenure_code"] == "L99"
        assert row["build_year"] == 2020
        assert row["build_year_text"] == "Built: 2020"
        assert row["unit_type"] == "Condominium"
        assert row["bedrooms"] == 3
        assert row["bathrooms"] == 3
        assert row["floor_area_sqft"] == 1076
        assert row["agent_name"] == "John Doe"
        assert row["agency_name"] == "PropNex"
        assert row["nearest_mrt"] == "5 min walk to Hougang MRT"
        assert row["is_verified"] is True
        assert row["is_developer_listing"] is False
        assert row["page_scraped"] == 1

    def test_page_num_recorded(self):
        row = extract_listing(self.BASE_LD, page_num=7)
        assert row["page_scraped"] == 7

    def test_missing_fields_returns_none(self):
        row = extract_listing({}, page_num=5)
        assert row["listing_id"] is None
        assert row["price_sgd"] is None
        assert row["tenure"] == "Unknown"
        assert row["page_scraped"] == 5

    def test_price_psf_none_when_missing(self):
        ld = dict(self.BASE_LD)
        ld["pricePerArea"] = None
        row = extract_listing(ld, page_num=1)
        assert row["price_psf"] is None
        assert row["price_psf_text"] is None


class TestExtractNextDataJson:
    def test_valid(self):
        html = '<script id="__NEXT_DATA__" type="application/json">{"key": "val"}</script>'
        result = extract_next_data_json(html)
        assert result == {"key": "val"}

    def test_missing_raises(self):
        with pytest.raises(ValueError, match="__NEXT_DATA__"):
            extract_next_data_json("<html><body>No data here</body></html>")
