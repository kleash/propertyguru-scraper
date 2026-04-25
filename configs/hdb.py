"""Preset: All HDB flat types, no filters applied — fetch the full HDB dataset."""

LISTING_TYPE: str = "sale"
PROPERTY_TYPE_GROUP: str = "H"
PROPERTY_TYPE_CODES: list[str] = [
    "1R",
    "2A", "2I", "2RF", "2S",
    "3A", "3Am", "3I", "3Im", "3NG", "3NGm", "3PA", "3S", "3STD",
    "4A", "4I", "4NG", "4PA", "4S", "4STD",
    "5A", "5I", "5PA", "5S",
    "6J", "EA", "EM", "MG", "TE",
]

MIN_PRICE: int | None = None
MAX_PRICE: int | None = None

BEDROOMS: list[int] | None = None
BATHROOMS: list[int] | None = None

MIN_FLOOR_SIZE: int | None = None
MAX_FLOOR_SIZE: int | None = None

MIN_BUILD_YEAR: int | None = None
MAX_BUILD_YEAR: int | None = None

TENURE: list[str] | None = None
