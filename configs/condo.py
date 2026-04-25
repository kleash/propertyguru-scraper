"""Preset: All condos, no filters applied — fetch the full dataset."""

LISTING_TYPE: str = "sale"
PROPERTY_TYPE_GROUP: str = "N"
PROPERTY_TYPE_CODES: list[str] = ["CONDO"]

MIN_PRICE: int | None = None
MAX_PRICE: int | None = None

BEDROOMS: list[int] | None = None
BATHROOMS: list[int] | None = None

MIN_FLOOR_SIZE: int | None = None
MAX_FLOOR_SIZE: int | None = None

MIN_BUILD_YEAR: int | None = None
MAX_BUILD_YEAR: int | None = None

TENURE: list[str] | None = None
