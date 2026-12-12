"""Pure parsing functions — no I/O, no Scrapling dependency."""
import html as html_lib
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
    "posted_unix", "availability", "mrt_station", "mrt_distance_m", "mrt_walk_min",
    "property_group", "is_promoted", "thumbnail", "project_id",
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


def parse_mrt(text: str | None) -> tuple[str | None, int | None, int | None]:
    """'1.43 km (17 min) from CR13 Bright Hill MRT' -> ('Bright Hill MRT', 1430, 17)."""
    m = re.match(r"([\d.]+)\s*(k?m)\s*\((\d+)\s*mins?\)\s*from\s+(?:[A-Z]{2}\d+\s+)?(.+)", text or "")
    if not m:
        return None, None, None
    metres = float(m.group(1)) * (1000 if m.group(2) == "km" else 1)
    return m.group(4).strip(), round(metres), int(m.group(3))


def extract_listing(ld: dict, page_num: int) -> dict:
    ad       = ld.get("additionalData") or {}
    features = ld.get("listingFeatures") or []
    mrt      = ld.get("mrt") or {}
    price    = ld.get("price") or {}
    psf_raw  = (ld.get("pricePerArea") or {}).get("localeStringValue")
    build_raw = get_feature(features, "listing-card-v2-build-year")
    tenure_c = ad.get("tenure")
    mrt_station, mrt_m, mrt_min = parse_mrt(mrt.get("nearbyText"))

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
        "posted_unix":          (ld.get("postedOn") or {}).get("unix"),
        "availability":         ld.get("availabilityInfo"),
        "mrt_station":          mrt_station,
        "mrt_distance_m":       mrt_m,
        "mrt_walk_min":         mrt_min,
        "property_group":       (ld.get("property") or {}).get("typeGroup"),
        "is_promoted":          bool(ld.get("explainerLabel")),
        "thumbnail":            ld.get("thumbnail"),
        "project_id":           (ld.get("property") or {}).get("id"),  # the condo / HDB block it belongs to
    }


def parse_page_full(html: str, page_num: int) -> tuple[int, list[dict], int | None]:
    """Returns (result_count, list_of_listing_rows, total_pages reported by the site)."""
    data  = extract_next_data_json(html)
    pd    = data["props"]["pageProps"]["pageData"]
    count = pd["resultCount"]
    rows  = [
        extract_listing(v["listingData"], page_num)
        for v in pd["data"]["listingsData"]
        if v.get("listingData")
    ]
    return count, rows, (pd["data"].get("paginationData") or {}).get("totalPages")


def html_to_text(s: str | None) -> str | None:
    if not s:
        return None
    s = re.sub(r"<br\s*/?>|</p>|</li>", "\n", s)
    return html_lib.unescape(re.sub(r"<[^>]+>", "", s)).strip()


DETAIL_VERSION = 2  # bump when parse_detail() captures more: older cached listings are re-read


def parse_detail(html: str) -> dict:
    """Fields only a listing's own page has: exact location, furnishing, lease, agent contact…"""
    data = extract_next_data_json(html)["props"]["pageProps"]["pageData"]["data"]
    ld = data["listingData"]  # KeyError here = not a listing page (removed / redirected)
    loc = (data.get("listingLocationData") or {}).get("data") or {}
    center = loc.get("center") or {}
    items = [i.get("value") or "" for i in
             ((data.get("detailsData") or {}).get("metatable") or {}).get("items") or []]
    desc = data.get("descriptionBlockData") or {}
    card = ((data.get("contactAgentData") or {}).get("contactAgentCard") or {}).get("agentInfoProps") or {}
    rating = card.get("rating") or {}
    agent = card.get("agent") or {}
    contact = (data.get("contactAgentData") or {}).get("contactAgentCard") or {}
    media = (data.get("mediaGalleryData") or {}).get("media") or {}
    licence = re.search(r"CEA:\s*([A-Z0-9 /]+)", html_to_text(agent.get("description")) or "")

    def images(kind):
        return [p["src"] for p in ((media.get(kind) or {}).get("items") or [])[:40] if p.get("src")]

    def item(pattern):
        return next((v for v in items if re.search(pattern, v, re.I)), None)

    def texts(key):
        return [x["text"] for x in (data.get(key) or {}).get("data") or [] if x.get("text")]

    return {
        "listing_id":   int(ld["listingId"]),
        "v":            DETAIL_VERSION,
        "lat":          center.get("lat"),
        "lon":          center.get("lng"),
        "postcode":     ld.get("postcode") or None,
        "furnishing":   item(r"furnish"),
        "floor_level":  item(r"floor level"),
        "lease_term":   item(r"^(?!\d+-year).*lease$|short term"),  # "99-year lease" is tenure
        "top":          item(r"^TOP in"),
        "developer":    ld.get("developer") or None,
        "hdb_type":     ld.get("hdbTypeCode") or None,
        "headline":     desc.get("subtitle"),
        "description":  html_to_text(desc.get("description")),
        "agent_name":   agent.get("name"),     # the search page leaves this blank for some listings
        "agency_name":  (contact.get("agency") or {}).get("name"),
        "agent_license": licence.group(1).strip() if licence else None,  # check it on the CEA public register
        "agent_phone":  agent.get("mobile"),
        "agent_rating": f"{rating['score']} ({rating.get('totalRating', 0)} reviews)" if rating.get("hasReview") else None,
        "amenities":    texts("amenitiesData"),
        "facilities":   texts("facilitiesData"),
        "nearby_mrts":  [{"name": re.sub(r"\s+Station$", "", m.get("name") or ""),
                          "m": (m.get("distance") or {}).get("value"),
                          "min": round(((m.get("duration") or {}).get("value") or 0) / 60),
                          "future": bool(m.get("isFutureLine"))}
                         for m in (loc.get("nearestMRTs") or [])[:4]],
        "schools":      [{"name": s.get("name"), "distance": s.get("distanceLabel")}
                         for s in (loc.get("schools") or [])[:8]],
        "photos":       images("images"),
        "floor_plans":  images("floorPlans"),
    }


CONDO_VERSION = 2  # bump when parse_condo() changes what it works out: older cached condos are re-read


def parse_condo(html: str) -> dict:
    """Facts about a whole development from its own /project/ page. KeyError = not a project page.

    Units come from the block list, because the page's headline "N total units" is often just the
    first block. Many pages also list one extra row holding the whole project's total; that row is
    the answer on its own and must not be added to the blocks again."""
    data = extract_next_data_json(html)["props"]["pageProps"]["pageData"]["data"]
    project = data["projectData"]
    details = [str(i.get("value") or "").replace("\xa0", " ")
               for i in (data.get("projectDetailsData") or {}).get("items") or []]

    def item(pattern):
        return next((m.group(1) for d in details if (m := re.search(pattern, d))), None)

    def num(v):  # the site sends counts as 82, "82" or ""
        return int(m.group().replace(",", "")) if (m := re.search(r"[\d,]+", str(v or ""))) else 0

    blocks = (data.get("buildingDetailsData") or {}).get("items") or []
    counts = [num(b.get("totalUnits")) for b in blocks]
    top = max(counts, default=0)
    rest = sum(counts) - top
    no_floors = bool(blocks) and not num(blocks[counts.index(top)].get("totalFloors"))
    # shortcut: a real block holding 90%+ of everyone else's units (in a 3+ block condo) is taken
    # for the total row; compare with the URA unit count if such a condo ever shows up wrong
    total_row = bool(rest) and top >= 0.9 * rest and (len(blocks) > 2 or no_floors)
    facilities = [f.get("value") or f.get("text") for f in (data.get("facilitiesData") or {}).get("items") or []]
    facilities = [f for f in facilities if f]
    reviews = data.get("customerReviewsData") or {}
    canonical = re.search(r'<link rel="canonical" href="([^"]+)"', html)
    return {
        "project_id": int(project["projectId"]),
        "name":       project.get("projectName"),
        "type":       project.get("propertyType"),
        "url":        canonical.group(1) if canonical else None,
        "v":          CONDO_VERSION,
        "units":      (top if total_row else sum(counts)) or num(item(r"([\d,]+) total units")) or None,
        "blocks":     len(blocks) - (1 if total_row and no_floors else 0) or None,
        "floors":     max((num(b.get("totalFloors")) for b in blocks), default=0) or None,
        "facilities": facilities,
        "pools":      [f for f in facilities if re.search(r"pool", f, re.I) and not re.search(r"deck", f, re.I)],
        "developer":  item(r"Developed by (.+)"),
        "completion": item(r"Completion in (\d{4})"),
        "rating":     round(reviews["overallRating"], 1) if reviews.get("totalItems") else None,
        "reviews":    reviews.get("totalItems") or None,
    }


def parse_page(html: str, page_num: int) -> tuple[int, list[dict]]:
    """Returns (result_count, list_of_listing_rows)."""
    return parse_page_full(html, page_num)[:2]
