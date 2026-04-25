"""Preset: Original scraper filter — condos ≤ SGD 2.2M, 3/4/5-bed, built 2010+."""

LISTING_TYPE: str = "sale"
PROPERTY_TYPE_GROUP: str = "N"
PROPERTY_TYPE_CODES: list[str] = ["CONDO"]

MIN_PRICE: int | None = None
MAX_PRICE: int | None = 2_200_000

BEDROOMS: list[int] | None = [3, 4, 5]
BATHROOMS: list[int] | None = None

MIN_FLOOR_SIZE: int | None = None
MAX_FLOOR_SIZE: int | None = None

MIN_BUILD_YEAR: int | None = 2010
MAX_BUILD_YEAR: int | None = None

TENURE: list[str] | None = None
