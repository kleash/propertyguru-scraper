# PropertyGuru Singapore Scraper

Scrapes property listings from [PropertyGuru Singapore](https://www.propertyguru.com.sg) and exports them to a formatted Excel file. Supports all search filters available on the site — property type, price, bedrooms, bathrooms, floor size, build year, and tenure.

Built on [Scrapling](https://github.com/scrapling/scrapling) with a stealth browser that bypasses Cloudflare, automatic pause/resume, and per-listing crash-safe writes so no data is lost if a run is interrupted.

---

## Contents

- [Quick Start](#quick-start)
- [Installation](#installation)
- [Running the Scraper](#running-the-scraper)
- [Preset Config Files](#preset-config-files)
- [Configuring Filters](#configuring-filters)
- [All CLI Options](#all-cli-options)
- [Output Files](#output-files)
- [Pausing and Resuming](#pausing-and-resuming)
- [Merging Multiple Runs](#merging-multiple-runs)
- [Troubleshooting](#troubleshooting)
- [V1 Reference](#v1-reference)

---

## Quick Start

```bash
# 1. Install
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
playwright install chromium

# 2. Run with a preset (pick one)
python run.py --config configs/condo_original.py   # condos ≤ S$2.2M, 3-5 bed, built 2010+
python run.py --config configs/hdb.py              # all HDB flat types
python run.py --config configs/condo.py            # all condos, no filters

# 3. Output lands in the project directory
#    propertyguru_<filter-tag>.xlsx
```

---

## Installation

**Requirements:** Python 3.11+

```bash
# Clone and enter the repo
git clone <repo-url>
cd propertyguru-scrapper

# Create a virtual environment
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate

# Install Python packages
pip install -r requirements.txt

# Install the Chromium browser used for stealth fetching
playwright install chromium
```

---

## Running the Scraper

```bash
# Use defaults from config.py
python run.py

# Use a preset config file (see configs/ directory)
python run.py --config configs/condo_original.py

# Override any filter on the command line after loading a preset
python run.py --config configs/hdb.py --max-price 600000

# Mix and match presets + overrides
python run.py --config configs/condo.py --bedrooms 3 4 --max-price 1500000 --tenure FH L999
```

---

## Preset Config Files

Three ready-made presets are in the `configs/` directory:

| File | Property Type | Filters |
|---|---|---|
| `configs/condo_original.py` | Condo | ≤ S$2.2M · 3/4/5-bed · built 2010+ |
| `configs/condo.py` | Condo | No filters (full dataset) |
| `configs/hdb.py` | HDB (all room types) | No filters (full dataset) |

You can create your own preset by copying one of these files and editing the values. Then pass it with `--config your_preset.py`.

---

## Configuring Filters

### Option A — Edit `config.py` directly

`config.py` holds the default values used when no `--config` or CLI flag is given.

```python
# config.py

# Property type: "N" = non-landed (condo/apt), "L" = landed, "H" = HDB
PROPERTY_TYPE_GROUP: str = "N"

# Property type codes (can combine multiple)
#   Non-landed: CONDO  APT  EXECONDOMINIUM  WALK-UP  CLUSTER
#   Landed    : TERR  SEMI  BUNG  DETAC  CORNER  GOOD
PROPERTY_TYPE_CODES: list[str] = ["CONDO"]

# Price range in SGD — set to None to remove the bound
MIN_PRICE: int | None = None
MAX_PRICE: int | None = 2_000_000

# Bedroom counts to include — None means any number
BEDROOMS: list[int] | None = [3, 4, 5]

# Bathroom counts to include — None means any number
BATHROOMS: list[int] | None = None

# Floor area in sqft — None means no bound
MIN_FLOOR_SIZE: int | None = None
MAX_FLOOR_SIZE: int | None = None

# TOP (completion) year range — None means no bound
MIN_BUILD_YEAR: int | None = 2010
MAX_BUILD_YEAR: int | None = None

# Tenure codes — None means any tenure
# Options: "FH" (freehold), "L99" (99-year), "L999" (999-year)
TENURE: list[str] | None = None
```

### Option B — Create a preset file

Copy any file from `configs/` and edit it:

```bash
cp configs/condo.py configs/my_search.py
# edit configs/my_search.py
python run.py --config configs/my_search.py
```

### Option C — Pass overrides on the command line

```bash
# Freehold condos, 3-bed, 2015 or newer, under S$1.8M
python run.py \
  --property-types CONDO \
  --tenure FH \
  --bedrooms 3 \
  --min-build-year 2015 \
  --max-price 1800000

# HDB 4- and 5-room, S$400k–S$700k
python run.py \
  --config configs/hdb.py \
  --property-types 4A 4I 4NG 4PA 4S 4STD 5A 5I 5PA 5S \
  --min-price 400000 \
  --max-price 700000

# Any price (remove the upper bound by passing an empty string)
python run.py --max-price ""
```

---

## All CLI Options

```
--config FILE           Load a preset config file first, then apply any
                        additional flags below as overrides.

--listing-type          sale | rent                          (default: sale)
--property-group        N=non-landed  L=landed  H=HDB        (default: N)
--property-types CODE…  One or more type codes, e.g.:
                          CONDO APT EXECONDOMINIUM            (non-landed)
                          TERR SEMI BUNG                      (landed)
                          4A 4I 4NG 5A 5I 5PA                 (HDB room types)

--min-price SGD         Minimum listing price. "" = no lower bound
--max-price SGD         Maximum listing price. "" = no upper bound

--bedrooms N…           Include listings with these bedroom counts, e.g. 3 4 5
--bathrooms N…          Include listings with these bathroom counts, e.g. 2 3

--min-floor-size SQFT   Minimum floor area in square feet
--max-floor-size SQFT   Maximum floor area in square feet

--min-build-year YEAR   Earliest TOP / completion year (e.g. 2010)
--max-build-year YEAR   Latest TOP / completion year   (e.g. 2022)

--tenure CODE…          FH (freehold)  L99 (99-year)  L999 (999-year)
                        Omit to include all tenures.
```

---

## Output Files

Each run creates files named with a filter tag so parallel runs never overwrite each other:

```
propertyguru_CONDO_price0-2000000_bed3_4_5_yr2010-any.xlsx   ← formatted Excel report
listings_CONDO_price0-2000000_bed3_4_5_yr2010-any.jsonl      ← raw data (one JSON per line)
crawl_data_CONDO_price0-2000000_bed3_4_5_yr2010-any/         ← pause/resume checkpoint
```

### Excel columns

| Column | Description |
|---|---|
| listing_id | Unique PropertyGuru listing ID |
| title | Listing headline |
| full_address | Street address |
| district_code / district_name | Singapore district |
| region | North / Central / East / West / North-East |
| unit_type | Apartment type label |
| build_year | TOP / completion year |
| tenure | Freehold / 99-year Leasehold / 999-year Leasehold |
| bedrooms / bathrooms | Room counts |
| floor_area_sqft | Floor area |
| price_sgd | Asking price |
| price_psf | Price per square foot |
| nearest_mrt | Closest MRT station |
| agent_name / agency_name | Listing agent |
| listing_url | Direct link to the listing on PropertyGuru |
| page_scraped | Result page the listing appeared on |

---

## Pausing and Resuming

Press **Ctrl+C** at any time. The spider saves every listing immediately to the `.jsonl` file and writes its page queue to the `crawl_data_*/` checkpoint directory.

Re-run the **exact same command** to continue from where you stopped:

```bash
# Interrupted at page 40 of 61
python run.py --config configs/condo_original.py

# Re-run the same command — resumes from page 40
python run.py --config configs/condo_original.py
```

Already-seen listing IDs are tracked in the `.jsonl` file, so duplicates are skipped automatically.

---

## Merging Multiple Runs

Scrape in price bands (to avoid Cloudflare timeouts on large result sets), then merge:

```bash
python run.py --config configs/condo_original.py --max-price 2000000
python run.py --config configs/condo_original.py --min-price 2000001 --max-price 2200000
```

Then combine into one report:

```python
import json, exporter

files = [
    "listings_CONDO_price0-2000000_bed3_4_5_yr2010-any.jsonl",
    "listings_CONDO_price2000001-2200000_bed3_4_5_yr2010-any.jsonl",
]

rows, seen = [], set()
for path in files:
    with open(path) as f:
        for line in f:
            item = json.loads(line)
            if item["listing_id"] not in seen:
                rows.append(item)
                seen.add(item["listing_id"])

exporter.export(rows, "propertyguru_merged.xlsx")
print(f"Merged {len(rows)} unique listings")
```

---

## Troubleshooting

**"No Cloudflare challenge found" in logs**
This is normal — it means the page loaded without a Turnstile widget. The scraper continues normally.

**Spider pauses mid-run (CF block)**
The spider retries automatically with backoff (15s → 30s → 60s) before pausing. Re-run the same command to resume. If it keeps blocking, wait 5–10 minutes before retrying.

**Stale checkpoint after changing filters**
If you change filters and re-run, delete the old checkpoint directory first so the spider starts fresh:

```bash
rm -rf crawl_data_CONDO_price0-2000000_bed3_4_5_yr2010-any/
```

**`playwright install chromium` fails**
Make sure you are inside the virtual environment and that `pip install -r requirements.txt` completed without errors.

---

## V1 Reference

The original V1 scraper (a simple linear loop without pause/resume) lives in the `v1/` directory. It is kept for reference only. See `v1/README.md` for its usage.

Key differences between V1 and V2:

| Feature | V1 (`v1/`) | V2 (root) |
|---|---|---|
| Architecture | Linear loop | Event-driven spider |
| Data persistence | In-memory → xlsx at end | Append to `.jsonl` per listing |
| Resume after crash | Not supported | Automatic via checkpoint |
| Configurable filters | Hardcoded in `config.py` | Config file + full CLI |
| Cloudflare handling | Basic retry | Stealth browser + backoff retry |
