# PropertyGuru Scraper (Singapore)

A specialized Python scraper designed to extract condominium listing data from PropertyGuru Singapore, focusing on investment-grade properties within specific price and location criteria.

## Project Overview

*   **Objective:** Automate the extraction of property listings (Condos for sale, ≤$2M, specific regions) for market analysis.
*   **Target:** [PropertyGuru.com.sg](https://www.propertyguru.com.sg)
*   **Key Features:**
    *   **Cloudflare Bypass:** Uses `scrapling` with `StealthySession` to handle anti-bot protections.
    *   **JSON Extraction:** Directly parses the `__NEXT_DATA__` script tag for high-fidelity data extraction without complex DOM traversal.
    *   **Pagination:** Automatically calculates and iterates through all available result pages.
    *   **Excel Export:** Produces a formatted Excel file (`.xlsx`) with zebra-striping, auto-filters, and a summary dashboard.
    *   **Resiliency:** Implements retry logic with exponential backoff and persistent logging.

## Tech Stack

*   **Language:** Python 3.13+
*   **Scraping:** [Scrapling](https://github.com/scrapling/scrapling) (High-performance, stealth-focused fetcher)
*   **Data Export:** `openpyxl`
*   **Testing:** `pytest`, `pytest-mock`
*   **Dependencies:** Managed via `requirements.txt` (Python) and `package.json` (Puppeteer-related experimental dependencies).

## Project Structure

```text
├── config.py         # Search parameters, URLs, and runtime constants
├── scraper.py        # Orchestration logic (Fetch -> Parse -> Export)
├── parsers.py        # Functional parsing logic (Pure functions, no I/O)
├── exporter.py       # Excel generation and styling
├── requirements.txt  # Python package list
├── output/           # Scraped data destination (.xlsx)
├── logs/             # Execution logs
└── tests/            # Comprehensive test suite (Unit & Integration)
```

## Setup and Usage

### Installation
Ensure you are in a virtual environment, then install dependencies:
```bash
pip install -r requirements.txt
```

### Running the Scraper
The scraper runs as a standalone script:
```bash
python scraper.py
```
*Output will be saved to `output/propertyguru_condos.xlsx`.*

### Running Tests
The project maintains high test coverage for its parsing and export logic:
```bash
pytest
```

## Development Conventions

*   **Parsing Logic:** Keep `parsers.py` decoupled from I/O. It should only take HTML/JSON strings and return Python dictionaries/lists.
*   **Configuration:** All search parameters (Zone IDs, Max Price, etc.) must reside in `config.py`. Avoid hardcoding URLs in the logic.
*   **Resiliency:** Use `fetch_with_retry` for all network calls to handle intermittent blocking or network failures.
*   **Data Integrity:** Listing IDs (`listing_id`) are used for deduplication. Always verify the `__NEXT_DATA__` structure if PropertyGuru updates their frontend.

## Key Files

*   `config.py`: Defines the `FIXED_QUERY` which controls the specific search results (District filters, price caps, etc.).
*   `parsers.py`: Contains the `extract_listing` function which maps raw JSON data to the final column format.
*   `exporter.py`: Handles the visual presentation of the Excel output, including the "Summary" sheet.
