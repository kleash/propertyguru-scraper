# PropertyGuru Singapore Scraper

[![CI](https://github.com/kleash/propertyguru-scraper/actions/workflows/ci.yml/badge.svg)](https://github.com/kleash/propertyguru-scraper/actions/workflows/ci.yml)
[![Python](https://img.shields.io/badge/python-3.11%20|%203.12%20|%203.13-blue)](https://www.python.org)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

Scrape **any** PropertyGuru Singapore search into a formatted Excel file, then browse the results in a
local dashboard that ranks every home by its door-to-door commute to your offices.

![Dashboard: listings ranked by total commute](docs/dashboard-list.png)

## Features

**Scraper**

- **Cloudflare bypass** — a stealth browser solves Turnstile challenges automatically
- **All search filters** — rent or sale, property type, price, bedrooms, bathrooms, floor size, build year, tenure
- **Condo + HDB in one run** — searched in parallel browser tabs (~25 result pages in under a minute)
- **Full listing details** — exact location, furnishing, floor level, lease term, description, photos and floor
  plans, agent mobile and CEA licence, facilities, nearby MRT and schools
- **Condo details** — units, blocks, floors, pools, developer, year and review rating for the project behind each listing
- **Crash-safe** — every listing is written to disk immediately; Ctrl+C and resume any time; a stuck run is
  killed and resumed by itself
- **Ready-made presets** — one flag to switch between search profiles
- **Excel report** — one formatted workbook per search

**Commute and surroundings**

- **Leave-by times** — when to leave home to reach each office by 09:00 on public transport, with every
  bus and MRT leg, plus the distance by car
- **No key needed** — routes come from the keyless [Transitous](https://transitous.org) router; add a Google Maps
  key for the same answers as the Google Maps app
- **Nearby** — distance to the nearest FairPrice supermarket and to the nearest large park or reservoir

**Dashboard** (no build step, standard library only)

- **Four views** — cards, sortable table, rent-vs-commute chart, and a daily changelog of what is new, gone,
  back or re-priced
- **Filters** — rent, commute, MRT walk, building age, size; the map page follows the same filters
- **Shortlist** — favourite or hide listings, keep notes and viewing times, message the agent on WhatsApp in one tap
- **Map page** — every listing as a price pin, with "homes near me" and a radius filter
- **Runs from your phone** — reachable over LAN or Tailscale; scrape on demand, every few hours, or daily at a set time

| Map page | Table |
|---|---|
| ![Map with a price pin per building and the offices marked](docs/dashboard-map.png) | ![Sortable table of listings](docs/dashboard-table.png) |

| Rent vs commute | Search settings |
|---|---|
| ![Chart of rent against total commute](docs/dashboard-chart.png) | ![Search settings with two offices](docs/dashboard-settings.png) |

<img src="docs/dashboard-mobile.png" alt="Dashboard on a phone" width="300">

The screenshots use public listings with two example offices (Raffles Place and one-north).

---

## Commute dashboard

```bash
python dashboard.py            # http://localhost:8765  (also reachable over Tailscale / LAN)
```

Press **Scrape**. The defaults find every condo, apartment and HDB flat for rent in Singapore
with 2+ bedrooms and 2+ bathrooms up to S$4,500, then rank them by total public-transport time
to the offices listed under **Settings** — put your own budget, sizes and offices there. The same
thing from the command line:

```bash
python run.py --config configs/rent_commute.py
python run.py --config configs/rent_commute.py --office "Work=1 Raffles Place" --arrive-by 08:30
python run.py --config configs/rent_commute.py --skip-scrape     # redo commute + exports only
```

How a run works:

1. **Search pages** — one stealth browser clears Cloudflare once, then 4 tabs fetch the result pages.
2. **Listing details** — each listing's own page is read once and cached in `output/details.jsonl`
   (exact location, furnishing, floor, lease, description, all photos and floor plans, agent name,
   mobile and CEA licence, facilities, nearby MRT and schools); later runs only open new listings.
   - **Condo details** — the condo (or HDB block) behind each listing is looked up on its own
     PropertyGuru project page, not taken from the listing: total units (summed over every block),
     blocks, floors, pools, facilities, developer, year and review rating. Each condo is read once,
     however many listings it has, and cached in `output/condos.jsonl`. Every card links to the
     other listings in the same condo.
3. **Commute** — for each office: the latest time you can leave home and still be there by 09:00 on
   public transport, door to door, with every bus/MRT leg, plus the distance by car.
   - Without any setup this uses the keyless [Transitous](https://transitous.org) router (LTA timetable
     data): a bulk estimate for every listing within seconds (shown as `~42 min`), then exact routes at
     about one every 3 seconds, most promising homes first. In spot checks it ran 0–9 minutes
     optimistic against Google Maps.
   - With a Google Maps key (Routes API enabled) in `output/google_maps_key.txt` or
     `$GOOGLE_MAPS_API_KEY`, exact routes come from Google instead — the same answer as the Google Maps
     app, ~550 routes in under a minute. Listing and office coordinates are sent to Google, and each
     new route is one billable Routes API call (they are cached, so a re-scrape only pays for new
     addresses). If Google refuses a request the run falls back to Transitous by itself.
   - Routes are cached in `output/route_cache.json`. Every card links to the same trip on Google Maps.
   - **Nearby** — every listing also gets the straight-line distance to the nearest FairPrice
     supermarket and to the nearest park or reservoir of 5 hectares or more (measured to its edge),
     plus the driving distance to each office for estimating a cab fare. Places come from
     OpenStreetMap, fetched once and kept for 30 days in `output/places_cache.json`.
4. **Dashboard** — list, table and rent-vs-commute chart; filter by rent, commute, MRT walk, building age,
   size; shortlist or hide listings; keep notes and viewing times (stored in `output/marks.json`,
   shared by every device); message the agent on WhatsApp in one tap.
5. **Map page** (`/map`, the dashboard's **Map** button) — every listing on Google Maps as a price pin, one pin per
   building; the cards beside it are the homes inside the visible map and follow the dashboard's filters.
   **◎** shows where you are and the nearest homes, with a 500 m to 5 km radius filter (straight-line distance).
   - It uses the same key file as the routes, with **Maps JavaScript API** enabled. The key is sent to the
     browser, so anyone who can open the dashboard can read it: for anything beyond your own devices, put a
     second key restricted to this site and that API in `output/google_maps_browser_key.txt`.
   - Browsers only share your location with pages opened over https (or on localhost). Over Tailscale,
     `tailscale serve --bg 8765` gives the dashboard an https address.

Reliability: every listing is appended to disk as it is parsed; blocked or timed-out pages are retried
with backoff; a run that produces no output for 5 minutes is killed and resumed from its checkpoint
(up to 3 times); a scrape only replaces the previous result once it is complete (until then its rows are merged over
the last good one); and a listing that was
in the previous scrape but not this one drops out, while listings first seen in the last 48 hours get a
**NEW** badge. Set
**Auto re-scrape** in Search settings to refresh every few hours.

**Daily changelog** — set **Scrape daily at** in Settings (e.g. 09:00; a Mac that was asleep then
catches up on wake). Each complete scrape is compared with every listing seen before and the
**Changes** tab shows what is new, gone, back or re-priced, day by day. Listings that left the site
are kept in `output/history_<filter-tag>.json`, so the same tab can rank property kinds (type,
bedrooms, rent band, furnishing, MRT walk, area) by how many were taken and how fast. "Taken" means
it left the search within 30 days of posting (rented, withdrawn, or re-priced out of your filters);
one that leaves later is counted as "expired", because listings drop off the site after about a month.

---

## What you get

Each run produces a formatted Excel report:

| Column | Example |
|---|---|
| listing_id | 12345678 |
| title | Spacious 3BR near Bishan MRT |
| full_address | 123 Bishan Street 12 |
| district_name | Bishan |
| tenure | 99-year Leasehold |
| bedrooms / bathrooms | 3 / 2 |
| floor_area_sqft | 1,076 |
| price_sgd | 1,350,000 |
| price_psf | 1,254.64 |
| build_year | 2015 |
| nearest_mrt | Bishan MRT (0.3 km) |
| listing_url | https://www.propertyguru.com.sg/... |

---

## Quick Start

```bash
# 1. Clone and install
git clone https://github.com/kleash/propertyguru-scraper.git
cd propertyguru-scraper
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
playwright install chromium

# 2. Run a preset
python run.py --config configs/condo_original.py   # condos ≤ S$2.2M, 3-5 bed, built 2010+
python run.py --config configs/hdb.py              # all HDB flat types
python run.py --config configs/condo.py            # all condos, no filters

# 3. Open your Excel report
#    propertyguru_<filter-tag>.xlsx
```

> **Windows:** replace `source .venv/bin/activate` with `.venv\Scripts\activate`

---

## Installation

**Requirements:** Python 3.11+

```bash
git clone https://github.com/kleash/propertyguru-scraper.git
cd propertyguru-scraper

python -m venv .venv
source .venv/bin/activate

pip install -r requirements.txt
playwright install chromium
```

---

## Preset Config Files

Four ready-made search profiles are in `configs/`:

| File | Searches for |
|---|---|
| `configs/condo_original.py` | Condos · ≤ S$2.2M · 3/4/5-bed · built 2010 or later |
| `configs/condo.py` | All condos · no filters |
| `configs/hdb.py` | All HDB flat types · no filters |
| `configs/rent_commute.py` | Rent · condo/apartment + HDB · 2+ bed · 2+ bath · ≤ S$4,500 · all of Singapore · commute to two example offices |

Copy any preset to create your own search profile:

```bash
cp configs/condo.py configs/my_search.py
# edit configs/my_search.py
python run.py --config configs/my_search.py
```

---

## Configuring Filters

### Option A — Edit `config.py`

`config.py` holds the default values used when no `--config` flag is supplied.

```python
# Property type group
# "N" = non-landed (condo/apt)  |  "L" = landed  |  "H" = HDB
PROPERTY_TYPE_GROUP: str = "N"

# Type codes — combine multiple
# Non-landed : CONDO  APT  EXECONDOMINIUM  WALK-UP  CLUSTER
# Landed     : TERR   SEMI  BUNG  DETAC  CORNER  GOOD
# HDB        : 3A 3I 4A 4I 5A 5I EA EM … (full list in config.py)
PROPERTY_TYPE_CODES: list[str] = ["CONDO"]

# Price in SGD — None removes the bound
MIN_PRICE: int | None = None
MAX_PRICE: int | None = 2_000_000

# Bedroom and bathroom counts — None means any
BEDROOMS: list[int] | None = [3, 4, 5]
BATHROOMS: list[int] | None = None

# Floor area in sqft — None means no bound
MIN_FLOOR_SIZE: int | None = None
MAX_FLOOR_SIZE: int | None = None

# TOP (completion) year — None means no bound
MIN_BUILD_YEAR: int | None = 2010
MAX_BUILD_YEAR: int | None = None

# Tenure — None means any; options: "FH"  "L99"  "L999"
TENURE: list[str] | None = None
```

### Option B — Pass filters on the command line

```bash
# Freehold condos, 3-bed, built 2015+, under S$1.8M
python run.py \
  --tenure FH \
  --bedrooms 3 \
  --min-build-year 2015 \
  --max-price 1800000

# HDB 4-room and 5-room, S$400k–S$700k
python run.py \
  --config configs/hdb.py \
  --property-types 4A 4I 4NG 4PA 4S 4STD 5A 5I 5PA 5S \
  --min-price 400000 \
  --max-price 700000

# Remove the upper price limit entirely
python run.py --max-price ""

# Load a preset, then override one value
python run.py --config configs/hdb.py --max-price 600000
```

---

## All CLI Options

```
--config FILE           Load a preset config file (e.g. configs/hdb.py).
                        Any flag below will override the preset.

--listing-type          sale | rent                          (default: sale)
--property-group        N | L | H                            (default: N)
--property-types CODE…  One or more type codes               (default: CONDO)

--min-price SGD         Lower price bound. "" = no bound
--max-price SGD         Upper price bound. "" = no bound

--bedrooms N…           e.g. --bedrooms 3 4 5
--bathrooms N…          e.g. --bathrooms 2 3

--min-floor-size SQFT   Minimum floor area
--max-floor-size SQFT   Maximum floor area

--min-build-year YEAR   Earliest TOP / completion year
--max-build-year YEAR   Latest TOP / completion year

--tenure CODE…          FH  L99  L999  (omit = any tenure)

--island-wide           Search all of Singapore   (--no-island-wide = the preset zones only)

--office NAME=ADDRESS   An office to commute to: an address or "lat,lon". Repeat for more.
--arrive-by HH:MM       Be at the office by this time, next weekday   (default: 09:00)
--no-commute            Skip commute times

--no-details            Skip each listing's own page (faster, fewer columns)
--skip-scrape           Reuse the last scrape; only redo commute times and exports
```

`--property-group` takes more than one group (`--property-group N H` searches condos and HDB together).

---

## Pausing and Resuming

Press **Ctrl+C** at any time. Every listing is already saved to disk.

Re-run the **exact same command** to pick up where you left off:

```bash
python run.py --config configs/condo_original.py   # interrupted at page 35
python run.py --config configs/condo_original.py   # resumes from page 35
```

---

## Merging Multiple Runs

For large result sets, scrape in price bands to avoid long Cloudflare sessions:

```bash
python run.py --config configs/condo_original.py --max-price 2000000
python run.py --config configs/condo_original.py --min-price 2000001 --max-price 2500000
```

Then merge into one report:

```python
import json, exporter

files = [
    "listings_CONDO_price0-2000000_bed3_4_5_yr2010-any.jsonl",
    "listings_CONDO_price2000001-2500000_bed3_4_5_yr2010-any.jsonl",
]

rows, seen = [], set()
for path in files:
    with open(path) as f:
        for line in f:
            item = json.loads(line)
            if item["listing_id"] not in seen:
                rows.append(item)
                seen.add(item["listing_id"])

exporter.export(rows, "merged.xlsx")
print(f"{len(rows)} unique listings")
```

---

## Output Files

Each run creates files tagged with the active filter combination:

```
propertyguru_CONDO_price0-2000000_bed3_4_5_yr2010-any.xlsx    ← formatted Excel
listings_CONDO_price0-2000000_bed3_4_5_yr2010-any.jsonl       ← raw data of the last complete scrape
listings_CONDO_price0-2000000_bed3_4_5_yr2010-any.jsonl.part  ← scrape in progress (crash-safe log)
listings_CONDO_price0-2000000_bed3_4_5_yr2010-any.prev.jsonl  ← the scrape before that
crawl_data_CONDO_price0-2000000_bed3_4_5_yr2010-any/          ← resume checkpoint
```

---

## Troubleshooting

**"No Cloudflare challenge found" in logs**
Normal — means the page loaded without a Turnstile widget. The scraper continues normally.

**Pages blocked mid-run**
Blocked or timed-out pages are retried automatically (5s → 15s → 30s → 60s). Pages that still fail are
reported as `INCOMPLETE` in the log and as a warning in the dashboard header; re-run to pick them up.

**Commute shows `~` or "exact route pending"**
That is the bulk estimate. Exact routes follow in the background: within a minute with a Google Maps
key, at about one every 3 seconds without.

**Stale checkpoint after changing filters**
Delete the old checkpoint before re-running with different filters:
```bash
rm -rf crawl_data_CONDO_price0-2000000_bed3_4_5_yr2010-any/
```

**playwright install fails**
Make sure you are inside the virtual environment when running `playwright install chromium`.

---

## Running Tests

```bash
# Offline tests — fast, no network needed
pytest tests/test_offline.py -v
pytest tests/test_pipeline.py -k "excel" -v

# Full integration suite — live network, ~7 minutes
pytest tests/ -v
```

---

## Project Structure

```
├── run.py              CLI entry point: scrape → details → commute → Excel + dashboard data
├── spider.py           Async spider (Scrapling Spider class): search pages + listing pages
├── commute.py          Leave-by times, routes and car km (Google Routes or keyless Transitous), disk-cached
├── nearby.py           Distance to the nearest FairPrice and big park / reservoir (OpenStreetMap)
├── dashboard.py        Local web server (stdlib only) that runs and supervises scrapes
├── dashboard.html      The dashboard page (no build step)
├── map.html            The map page at /map (Google Maps; needs a Maps key, see below)
├── shared.js           Filters and helpers both pages use, so they show the same listings
├── config.py           All filter constants + URL builder
├── parsers.py          Pure HTML/JSON parsing (no I/O)
├── exporter.py         Excel generation
├── docs/               README screenshots
├── output/             Caches, dashboard data, shortlist/notes, API keys (git-ignored)
├── configs/
│   ├── rent_commute.py     Rent · condo + HDB · 2+ bed/bath · ≤ S$4,500 · commute ranked
│   ├── condo_original.py   Condos ≤2.2M · 3-5 bed · 2010+
│   ├── condo.py            All condos · no filters
│   └── hdb.py              All HDB types · no filters
├── tests/
│   ├── conftest.py         Shared browser fixture
│   ├── test_offline.py     Offline unit tests (parsers, URL builder, commute, dashboard)
│   ├── test_filters.py     47 live filter tests
│   └── test_pipeline.py    End-to-end pipeline + offline Excel tests
└── v1/                 Original V1 scraper (linear, kept for reference)
```

---

## Tech Stack

| Library | Purpose |
|---|---|
| [Scrapling](https://github.com/scrapling/scrapling) | Stealth browser with Cloudflare bypass |
| [Playwright / Patchright](https://github.com/Kaliiiiiiiiii-Vinyzu/patchright) | Browser automation |
| [openpyxl](https://openpyxl.readthedocs.io) | Excel generation |
| [pytest](https://docs.pytest.org) | Test framework |

---

## Contributing

Contributions are welcome! See [CONTRIBUTING.md](CONTRIBUTING.md) for guidelines.

- **Bug?** Open an [issue](https://github.com/kleash/propertyguru-scraper/issues) with the log output and blocked page HTML
- **Filter broken?** PropertyGuru updates their URL parameters occasionally — PRs are appreciated
- **New feature?** Open an issue first to discuss before building

---

## Legal

This tool is for personal research and market analysis only. Use responsibly and in accordance with [PropertyGuru's Terms of Service](https://www.propertyguru.com.sg/terms-and-conditions). The authors are not responsible for how this software is used.

---

## License

[MIT](LICENSE) © 2026 kleash
