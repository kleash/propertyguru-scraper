"""Configuration constants for PropertyGuru scraper.

All search filters are at the top of this file. Edit them, then re-run.
"""

BASE_URL = "https://www.propertyguru.com.sg/property-for-sale"
RENT_URL = "https://www.propertyguru.com.sg/property-for-rent"

# Predefined property-type code groups for convenience
HDB_CODES: list[str] = [
    "1R",
    "2A", "2I", "2RF", "2S",
    "3A", "3Am", "3I", "3Im", "3NG", "3NGm", "3PA", "3S", "3STD",
    "4A", "4I", "4NG", "4PA", "4S", "4STD",
    "5A", "5I", "5PA", "5S",
    "6J", "EA", "EM", "MG", "TE",
]

_ZONE_IDS = [
    40001, 40003, 40004, 40005, 40006, 40009, 40010, 40011, 40012, 40013,
    40014, 40016, 40017, 40019, 40020, 40021, 40022, 40025, 40029, 40033,
    40034, 40035, 40036, 40039, 40040, 40043, 40044, 40045, 40046, 40047,
    40048, 40049, 40051, 40052, 40053, 40055,
]
_SUB_ZONE_IDS = [41007, 41015, 41031, 41072, 41162, 41188, 41196]

LISTINGS_PER_PAGE = 25   # fallback only; the site's own totalPages is used when present
DELAY_SECONDS     = 1    # per-request delay; pages are fetched CONCURRENCY at a time
CONCURRENCY       = 4    # browser tabs sharing one Cloudflare-cleared session
MAX_RETRIES       = 3
RETRY_BACKOFF     = 5

# ── Search Filters ────────────────────────────────────────────────────────────
#
# Listing type: "sale" | "rent"
LISTING_TYPE: str = "sale"

# Property type group: "N" (non-landed) | "L" (landed)
PROPERTY_TYPE_GROUP: str = "N"

# Property type codes (list, can combine multiple):
#   Non-landed: CONDO, APT, EXECONDOMINIUM, WALK-UP, CLUSTER
#   Landed    : TERR, SEMI, BUNG, DETAC, CORNER, GOOD
PROPERTY_TYPE_CODES: list[str] = ["CONDO"]

# Price range in SGD (None = no bound)
MIN_PRICE: int | None = None
MAX_PRICE: int | None = 2_000_000

# Bedrooms (list of counts, or None = any)
BEDROOMS: list[int] | None = [3, 4, 5]

# Bathrooms (list of counts, or None = any)
BATHROOMS: list[int] | None = None

# Floor area in sqft (None = no bound)
MIN_FLOOR_SIZE: int | None = None
MAX_FLOOR_SIZE: int | None = None

# TOP / build year range (None = no bound)
MIN_BUILD_YEAR: int | None = 2010
MAX_BUILD_YEAR: int | None = None

# Tenure codes (list, or None = any): "FH", "L99", "L999"
TENURE: list[str] | None = None

# False = only the zones in _ZONE_IDS (original behaviour); True = all of Singapore
ISLAND_WIDE: bool = False

# ── Commute (public transport) ────────────────────────────────────────────────
# name -> address (geocoded) or "lat,lon". Empty dict = skip commute times.
OFFICES: dict[str, str] = {
    "Raffles Place": "1.2840,103.8514",
    "one-north": "1.2995,103.7872",
}
ARRIVE_BY: str = "09:00"  # be at the office by (Singapore time, next weekday)

# ─────────────────────────────────────────────────────────────────────────────


def build_query(
    listing_type: str = LISTING_TYPE,
    property_type_group: str = PROPERTY_TYPE_GROUP,
    property_type_codes: list[str] = PROPERTY_TYPE_CODES,
    min_price: int | None = MIN_PRICE,
    max_price: int | None = MAX_PRICE,
    bedrooms: list[int] | None = BEDROOMS,
    bathrooms: list[int] | None = BATHROOMS,
    min_floor_size: int | None = MIN_FLOOR_SIZE,
    max_floor_size: int | None = MAX_FLOOR_SIZE,
    min_build_year: int | None = MIN_BUILD_YEAR,
    max_build_year: int | None = MAX_BUILD_YEAR,
    tenure: list[str] | None = TENURE,
    island_wide: bool = ISLAND_WIDE,
) -> str:
    # HDB codes only make sense for group H and vice versa (lets one run cover both)
    property_type_codes = [c for c in property_type_codes
                           if (c in HDB_CODES) == (property_type_group == "H")]
    parts = [
        f"listingType={listing_type}",
        f"propertyTypeGroup={property_type_group}",
        "isCommercial=false",
    ]

    for code in property_type_codes:
        parts.append(f"propertyTypeCode={code}")

    if min_price is not None:
        parts.append(f"minPrice={min_price}")
    if max_price is not None:
        parts.append(f"maxPrice={max_price}")

    if bedrooms:
        for b in bedrooms:
            parts.append(f"bedrooms={b}")

    if bathrooms:
        for b in bathrooms:
            parts.append(f"bathrooms={b}")

    if min_floor_size is not None:
        parts.append(f"minFloorSize={min_floor_size}")
    if max_floor_size is not None:
        parts.append(f"maxFloorSize={max_floor_size}")

    if min_build_year is not None:
        parts.append(f"minTopYear={min_build_year}")
    if max_build_year is not None:
        parts.append(f"maxTopYear={max_build_year}")

    if tenure:
        for t in tenure:
            parts.append(f"tenure={t}")

    if not island_wide:
        for z in _ZONE_IDS:
            parts.append(f"zoneIds={z}")
        for s in _SUB_ZONE_IDS:
            parts.append(f"subZoneIds={s}")

    return "&".join(parts)


def build_url(page: int, **filter_overrides) -> str:
    lt = filter_overrides.get("listing_type", LISTING_TYPE)
    return f"{RENT_URL if lt == 'rent' else BASE_URL}?page={page}&{build_query(**filter_overrides)}"


def run_tag(**filter_overrides) -> str:
    """Filename-safe tag identifying the active filter combination."""
    pt   = "_".join(filter_overrides.get("property_type_codes", PROPERTY_TYPE_CODES))
    lo   = filter_overrides.get("min_price", MIN_PRICE)
    hi   = filter_overrides.get("max_price", MAX_PRICE)
    bed  = filter_overrides.get("bedrooms",  BEDROOMS)
    bath = filter_overrides.get("bathrooms", BATHROOMS)
    yr_lo= filter_overrides.get("min_build_year", MIN_BUILD_YEAR)
    yr_hi= filter_overrides.get("max_build_year", MAX_BUILD_YEAR)
    tn   = filter_overrides.get("tenure", TENURE)

    groups = filter_overrides.get("property_type_groups") or []
    parts = [p for p in (pt, "".join(groups) if len(groups) > 1 else "") if p] or ["all"]
    if filter_overrides.get("listing_type", LISTING_TYPE) == "rent":
        parts.insert(0, "rent")
    if filter_overrides.get("island_wide", ISLAND_WIDE):
        parts.append("sg")
    parts.append(f"price{lo or 0}-{hi or 'any'}")
    if bed:
        parts.append(f"bed{'_'.join(map(str, bed))}")
    if bath:
        parts.append(f"bath{'_'.join(map(str, bath))}")
    if yr_lo or yr_hi:
        parts.append(f"yr{yr_lo or 'any'}-{yr_hi or 'any'}")
    if tn:
        parts.append(f"tenure{'_'.join(tn)}")
    return "_".join(parts)
