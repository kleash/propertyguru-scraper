"""Configuration constants for PropertyGuru scraper."""
import os

BASE_URL = "https://www.propertyguru.com.sg/property-for-sale"

FIXED_QUERY = (
    "listingType=sale"
    "&propertyTypeGroup=N"
    "&propertyTypeCode=CONDO"
    "&isCommercial=false"
    "&maxPrice=2000000"
    "&bedrooms=3&bedrooms=4&bedrooms=5"
    "&minTopYear=2010"
    "&zoneIds=40001&zoneIds=40003&zoneIds=40004&zoneIds=40005&zoneIds=40006"
    "&zoneIds=40009&zoneIds=40010&zoneIds=40011&zoneIds=40012&zoneIds=40013"
    "&zoneIds=40014&zoneIds=40016&zoneIds=40017&zoneIds=40019&zoneIds=40020"
    "&zoneIds=40021&zoneIds=40022&zoneIds=40025&zoneIds=40029&zoneIds=40033"
    "&zoneIds=40034&zoneIds=40035&zoneIds=40036&zoneIds=40039&zoneIds=40040"
    "&zoneIds=40043&zoneIds=40044&zoneIds=40045&zoneIds=40046&zoneIds=40047"
    "&zoneIds=40048&zoneIds=40049&zoneIds=40051&zoneIds=40052&zoneIds=40053"
    "&zoneIds=40055"
    "&subZoneIds=41007&subZoneIds=41015&subZoneIds=41031&subZoneIds=41072"
    "&subZoneIds=41162&subZoneIds=41188&subZoneIds=41196"
)

LISTINGS_PER_PAGE = 25
EXPECTED_TOTAL    = 1501
DELAY_SECONDS     = 2.5
MAX_RETRIES       = 3
RETRY_BACKOFF     = 5

OUTPUT_DIR  = "output"
OUTPUT_FILE = os.path.join(OUTPUT_DIR, "propertyguru_condos.xlsx")
LOG_FILE    = "logs/scraper.log"


def build_url(page: int) -> str:
    return f"{BASE_URL}?page={page}&{FIXED_QUERY}"
