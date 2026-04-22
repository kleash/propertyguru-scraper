"""Pure parsing functions — no I/O, no Scrapling dependency."""
import json
import re

TENURE_MAP = {
    "FH":   "Freehold",
    "L99":  "99-year Leasehold",
    "L999": "999-year Leasehold",
}

COLUMNS = [
    "listing_id", "title", "full_address", "district_code", "district_name",
    "region", "unit_type", "build_year_text", "build_year", "tenure_code",
    "tenure", "bedrooms", "bathrooms", "floor_area_sqft", "price_sgd",
    "price_pretty", "price_psf_text", "price_psf", "nearest_mrt",
    "is_verified", "is_new_project", "is_developer_listing", "listing_status",
    "posted_on", "agent_name", "agency_name", "listing_url", "page_scraped",
]


def extract_next_data_json(html: str) -> dict:
    match = re.search(
        r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>',
        html, re.DOTALL
    )
    if not match:
        raise ValueError("__NEXT_DATA__ script not found in HTML")
    return json.loads(match.group(1))


def parse_psf(psf_text: str | None) -> float | None:
    if not psf_text:
        return None
    cleaned = psf_text.replace(",", "").replace("S$", "").replace("psf", "").strip()
    m = re.search(r"[\d.]+", cleaned)
    return float(m.group()) if m else None


def parse_build_year(text: str | None) -> int | None:
    if not text:
        return None
    m = re.search(r"\d{4}", text)
    return int(m.group()) if m else None


def decode_tenure(code: str | None) -> str:
    return TENURE_MAP.get(code or "", code or "Unknown")


def get_feature(features: list, automation_id: str) -> str | None:
    if not features:
        return None
    for item in features:
        if isinstance(item, list):
            for sub in item:
                if isinstance(sub, dict) and sub.get("dataAutomationId") == automation_id:
                    return sub.get("text")
        elif isinstance(item, dict) and item.get("dataAutomationId") == automation_id:
            return item.get("text")
    return None


def extract_listing(ld: dict, page_num: int) -> dict:
    ad       = ld.get("additionalData") or {}
    features = ld.get("listingFeatures") or []
    mrt      = ld.get("mrt") or {}
    price    = ld.get("price") or {}
    psf_raw  = (ld.get("pricePerArea") or {}).get("localeStringValue")
    build_raw = get_feature(features, "listing-card-v2-build-year")
    tenure_c = ad.get("tenure")

    return {
        "listing_id":           ld.get("id"),
        "title":                ld.get("localizedTitle"),
        "full_address":         ld.get("fullAddress"),
        "district_code":        ad.get("districtCode"),
        "district_name":        ad.get("districtText"),
        "region":               ad.get("regionText"),
        "unit_type":            get_feature(features, "listing-card-v2-unit-type"),
        "build_year_text":      build_raw,
        "build_year":           parse_build_year(build_raw),
        "tenure_code":          tenure_c,
        "tenure":               decode_tenure(tenure_c),
        "bedrooms":             ld.get("bedrooms"),
        "bathrooms":            ld.get("bathrooms"),
        "floor_area_sqft":      ld.get("floorArea"),
        "price_sgd":            price.get("value"),
        "price_pretty":         price.get("pretty"),
        "price_psf_text":       psf_raw,
        "price_psf":            parse_psf(psf_raw),
        "nearest_mrt":          mrt.get("nearbyText"),
        "is_verified":          ld.get("isVerified"),
        "is_new_project":       (ld.get("property") or {}).get("newProject"),
        "is_developer_listing": ld.get("isDeveloperListing"),
        "listing_status":       ld.get("statusCode"),
        "posted_on":            (ld.get("postedOn") or {}).get("text"),
        "agent_name":           (ld.get("agent") or {}).get("name"),
        "agency_name":          (ld.get("agency") or {}).get("name"),
        "listing_url":          ld.get("url"),
        "page_scraped":         page_num,
    }


def parse_page(html: str, page_num: int) -> tuple[int, list[dict]]:
    """Returns (result_count, list_of_listing_rows)."""
    data  = extract_next_data_json(html)
    pd    = data["props"]["pageProps"]["pageData"]
    count = pd["resultCount"]
    rows  = [
        extract_listing(v["listingData"], page_num)
        for v in pd["data"]["listingsData"].values()
        if v.get("listingData")
    ]
    return count, rows
