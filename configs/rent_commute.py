"""Preset: rental ranked by commute — every condo/apartment and HDB flat in Singapore with
2+ bedrooms and 2+ bathrooms up to S$4,500/month, ranked by commute to two example offices.
Copy it, then put in your own budget, sizes and office addresses."""

LISTING_TYPE: str = "rent"
PROPERTY_TYPE_GROUP = ["N", "H"]        # non-landed (condo, apartment, EC, walk-up) + HDB
PROPERTY_TYPE_CODES: list[str] = []     # empty = every type in those groups

MIN_PRICE: int | None = None
MAX_PRICE: int | None = 4500

BEDROOMS: list[int] | None = [2, 3, 4, 5]  # 5 means "5 or more" on the site
BATHROOMS: list[int] | None = [2, 3, 4, 5]

MIN_FLOOR_SIZE: int | None = None
MAX_FLOOR_SIZE: int | None = None

MIN_BUILD_YEAR: int | None = None
MAX_BUILD_YEAR: int | None = None

TENURE: list[str] | None = None
ISLAND_WIDE: bool = True

OFFICES: dict[str, str] = {
    "Raffles Place": "1.2840,103.8514",     # an address works too: "1 Raffles Place"
    "one-north": "1.2995,103.7872",
}
ARRIVE_BY: str = "09:00"   # be at the office by; commute shows when to leave home
