"""Run the PropertyGuru spider.

Filters default to whatever is set in config.py (or a --config preset file).
Any filter can be overridden on the command line after the preset is loaded.

Usage examples:
    # Use config.py defaults:
    python run.py

    # Use a preset config file:
    python run.py --config configs/hdb.py
    python run.py --config configs/condo_original.py

    # Load a preset then override one value:
    python run.py --config configs/hdb.py --max-price 600000

    # Override price range (using config.py defaults):
    python run.py --min-price 2000001 --max-price 2200000

    # Freehold condos only, 3-bed, 2010-2020 build:
    python run.py --tenure FH --bedrooms 3 --min-build-year 2010 --max-build-year 2020

    # Apartments + condos, any price:
    python run.py --property-types CONDO APT --max-price ""
"""
import argparse
import importlib.util
import os
import json
import re
import logging
import sys
import time
from spider import PropertyGuruSpider, load_condos, load_details
import commute
import config
import exporter
import nearby

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("runner")

_BASE_DIR = os.path.dirname(os.path.abspath(__file__))


DASHBOARD_DATA = os.path.join(_BASE_DIR, "output", "dashboard_data.json")


def _load(path: str) -> list[dict]:
    """Unique rows from an append-only .jsonl log (a torn last line is skipped)."""
    rows, seen = [], set()
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                try:
                    item = json.loads(line)
                    if item["listing_id"] not in seen:
                        rows.append(item)
                        seen.add(item["listing_id"])
                except Exception:
                    continue
    return rows


def _matches(row: dict, f: dict) -> bool:
    """True when a listing satisfies the price / bedroom / bathroom filters."""
    price, beds, baths = row.get("price_sgd"), row.get("bedrooms"), row.get("bathrooms")
    return not (
        (f["max_price"] is not None and price is not None and price > f["max_price"])
        or (f["min_price"] is not None and price is not None and price < f["min_price"])
        or (f["bedrooms"] and beds is not None and beds < min(f["bedrooms"]))
        or (f["bathrooms"] and baths is not None and baths < min(f["bathrooms"]))
    )


# What is remembered about a listing after it leaves the site (for the changelog and rented-fastest stats)
HISTORY_KEEP = ("title", "listing_url", "price_sgd", "bedrooms", "bathrooms", "floor_area_sqft", "unit_type",
                "property_group", "region", "furnishing", "mrt_walk_min", "posted_unix",
                # where it was, so old prices can be looked up by building or area long after the listing is gone
                "project_id", "full_address", "postcode", "lat", "lon", "price_psf")


def update_history(listings: dict, rows: list[dict], now: int) -> list[dict]:
    """Compare a complete scrape with every listing seen before; returns the change events.

    `listings` (id -> snapshot) is updated in place. A listing that is no longer in the
    search gets `gone_at`; the very first scrape is the baseline and reports nothing new."""
    baseline, events = not listings, []
    current = {str(r["listing_id"]): r for r in rows}
    for lid, r in current.items():
        old = listings.get(lid) or {}
        if not old and not baseline:
            events.append({"t": now, "type": "new", "id": lid, "price": r.get("price_sgd")})
        elif old.pop("gone_at", None):
            events.append({"t": now, "type": "back", "id": lid, "price": r.get("price_sgd")})
        if old.get("price_sgd") and r.get("price_sgd") and old["price_sgd"] != r["price_sgd"]:
            events.append({"t": now, "type": "price", "id": lid, "was": old["price_sgd"], "price": r["price_sgd"]})
        listings[lid] = {**old, **{k: r.get(k) for k in HISTORY_KEEP},
                         "first_seen": old.get("first_seen", 0 if baseline else now), "last_seen": now}
    for lid, old in listings.items():
        if lid not in current and not old.get("gone_at"):
            old["gone_at"] = now
            events.append({"t": now, "type": "gone", "id": lid, "price": old.get("price_sgd")})
    return events


def fill_build_year(rows: list[dict], condos: dict) -> None:
    """A listing without a build year takes its TOP date's year, else its condo's completion year."""
    for r in rows:
        if not r.get("build_year"):
            m = re.search(r"\d{4}", str(r.get("top") or ""))
            year = m.group() if m else (condos.get(r.get("project_id")) or {}).get("completion")
            r["build_year"] = int(year) if year else None


def _parse_optional_int(value: str) -> int | None:
    """Allow empty string '' to mean None (no bound)."""
    return int(value) if value else None


def _load_preset(path: str):
    """Load a preset config file and override config module attributes."""
    spec = importlib.util.spec_from_file_location("preset", path)
    preset = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(preset)
    overridable = {
        "LISTING_TYPE", "PROPERTY_TYPE_GROUP", "PROPERTY_TYPE_CODES",
        "MIN_PRICE", "MAX_PRICE", "BEDROOMS", "BATHROOMS",
        "MIN_FLOOR_SIZE", "MAX_FLOOR_SIZE", "MIN_BUILD_YEAR", "MAX_BUILD_YEAR",
        "TENURE", "ISLAND_WIDE", "OFFICES", "ARRIVE_BY",
    }
    for attr in overridable:
        if hasattr(preset, attr):
            setattr(config, attr, getattr(preset, attr))
    logger.info(f"Loaded preset: {path}")


def main():
    # --config must be resolved before the rest of argparse so its values
    # become the defaults for the remaining arguments.
    pre = argparse.ArgumentParser(add_help=False)
    pre.add_argument("--config", default=None)
    known, _ = pre.parse_known_args()
    if known.config:
        _load_preset(known.config)

    parser = argparse.ArgumentParser(description="PropertyGuru Scraper V2")

    parser.add_argument("--config", default=None, metavar="FILE",
                        help="Preset config file to load (e.g. configs/hdb.py)")
    parser.add_argument("--listing-type", default=config.LISTING_TYPE,
                        help=f"sale | rent  (default: {config.LISTING_TYPE})")
    parser.add_argument("--property-group", nargs="+",
                        default=config.PROPERTY_TYPE_GROUP if isinstance(config.PROPERTY_TYPE_GROUP, list)
                        else [config.PROPERTY_TYPE_GROUP],
                        metavar="G",
                        help=f"N=non-landed L=landed H=HDB, several allowed  (default: {config.PROPERTY_TYPE_GROUP})")
    parser.add_argument("--property-types", nargs="*", default=config.PROPERTY_TYPE_CODES,
                        metavar="CODE",
                        help=f"CONDO APT EXECONDOMINIUM …  (default: {config.PROPERTY_TYPE_CODES})")
    parser.add_argument("--min-price", type=_parse_optional_int,
                        default=config.MIN_PRICE,
                        help=f"Min price SGD, blank=none  (default: {config.MIN_PRICE})")
    parser.add_argument("--max-price", type=_parse_optional_int,
                        default=config.MAX_PRICE,
                        help=f"Max price SGD, blank=none  (default: {config.MAX_PRICE})")
    parser.add_argument("--bedrooms", nargs="+", type=int, default=config.BEDROOMS,
                        metavar="N",
                        help=f"e.g. 3 4 5  (default: {config.BEDROOMS})")
    parser.add_argument("--bathrooms", nargs="+", type=int, default=config.BATHROOMS,
                        metavar="N",
                        help=f"e.g. 2 3  (default: {config.BATHROOMS})")
    parser.add_argument("--min-floor-size", type=_parse_optional_int,
                        default=config.MIN_FLOOR_SIZE,
                        help=f"Min sqft  (default: {config.MIN_FLOOR_SIZE})")
    parser.add_argument("--max-floor-size", type=_parse_optional_int,
                        default=config.MAX_FLOOR_SIZE,
                        help=f"Max sqft  (default: {config.MAX_FLOOR_SIZE})")
    parser.add_argument("--min-build-year", type=_parse_optional_int,
                        default=config.MIN_BUILD_YEAR,
                        help=f"Min TOP year  (default: {config.MIN_BUILD_YEAR})")
    parser.add_argument("--max-build-year", type=_parse_optional_int,
                        default=config.MAX_BUILD_YEAR,
                        help=f"Max TOP year  (default: {config.MAX_BUILD_YEAR})")
    parser.add_argument("--tenure", nargs="+", default=config.TENURE,
                        metavar="CODE",
                        help=f"FH L99 L999  (default: {config.TENURE})")

    parser.add_argument("--island-wide", action=argparse.BooleanOptionalAction,
                        default=config.ISLAND_WIDE,
                        help="Search all of Singapore instead of the preset zones")
    parser.add_argument("--office", action="append", metavar="NAME=ADDRESS",
                        help="Commute destination (address or lat,lon); repeatable. "
                             f"Default: {list(config.OFFICES)}")
    parser.add_argument("--no-commute", action="store_true", help="Skip commute times")
    parser.add_argument("--arrive-by", default=config.ARRIVE_BY, metavar="HH:MM",
                        help=f"Be at the office by, next weekday  (default: {config.ARRIVE_BY})")
    parser.add_argument("--no-details", action="store_true",
                        help="Do not open each listing's own page (faster first run, less data)")
    parser.add_argument("--skip-scrape", action="store_true",
                        help="Reuse the last scrape; only redo commute times and exports")

    args = parser.parse_args()
    offices = {} if args.no_commute else (
        dict(o.split("=", 1) for o in args.office) if args.office else config.OFFICES)

    filters = {
        "listing_type":        args.listing_type,
        "property_type_groups": args.property_group,
        "property_type_codes": args.property_types,
        "min_price":           args.min_price,
        "max_price":           args.max_price,
        "bedrooms":            args.bedrooms,
        "bathrooms":           args.bathrooms,
        "min_floor_size":      args.min_floor_size,
        "max_floor_size":      args.max_floor_size,
        "min_build_year":      args.min_build_year,
        "max_build_year":      args.max_build_year,
        "tenure":              args.tenure,
        "island_wide":         args.island_wide,
    }

    tag          = config.run_tag(**filters)
    data_file    = os.path.join(_BASE_DIR, f"listings_{tag}.jsonl")
    output_excel = os.path.join(_BASE_DIR, f"propertyguru_{tag}.xlsx")
    crawl_dir    = os.path.join(_BASE_DIR, f"crawl_data_{tag}")

    logger.info(f"Starting PropertyGuru Scraper V2 | {tag}")
    logger.info(f"  Data      : {data_file}")
    logger.info(f"  Excel     : {output_excel}")
    logger.info(f"  Checkpoint: {crawl_dir}")

    # A scrape is written to <data>.part and only becomes the current result once it is
    # complete; the result it replaces is kept as .prev. So a blocked, killed or half-done
    # scrape never costs data: its rows are merged over the last good result instead.
    part_file = data_file + ".part"
    prev_file = data_file.replace(".jsonl", ".prev.jsonl")
    resuming = os.path.exists(os.path.join(crawl_dir, "checkpoint.pkl"))
    pages_failed = 0
    incomplete = False
    if not args.skip_scrape:
        if not resuming and os.path.exists(part_file) and time.time() - os.path.getmtime(part_file) > 3600:
            os.remove(part_file)  # leftovers of an attempt nobody resumed: start clean
        spider = PropertyGuruSpider(filters=filters, crawldir=crawl_dir, details=not args.no_details)
        completed = False
        try:
            result = spider.start()
            completed = result.completed
            logger.info(f"Spider finished. Items this session: {len(result.items)}")
        except KeyboardInterrupt:
            logger.info("Paused (Ctrl+C). Re-run the same command to resume.")
        except Exception as e:
            logger.exception(f"Spider error: {e}")
            logger.info("Re-run the same command to resume from checkpoint.")
        pages_failed = len(spider.pages_failed)
        if completed and not pages_failed and _load(part_file):
            if os.path.exists(data_file):
                os.replace(data_file, prev_file)
            os.replace(part_file, data_file)
        else:
            incomplete = True
            logger.error(f"INCOMPLETE scrape ({pages_failed} page(s) failed: {spider.pages_failed}) — "
                         "showing it merged with the last complete result; run again to finish it.")

    all_rows = _load(part_file)  # only exists while a scrape is unfinished; its rows are the freshest
    fresh = {r["listing_id"] for r in all_rows}
    all_rows += [r for r in _load(data_file) if r["listing_id"] not in fresh]
    if not all_rows:
        logger.warning(f"No data at {data_file} — nothing to export.")
        sys.exit(1)
    logger.info(f"Loaded {len(all_rows)} unique records")

    # The site pads results with promoted listings that ignore the filters
    rows = [r for r in all_rows if _matches(r, filters)]
    logger.info(f"{len(rows)} match the filters ({len(all_rows) - len(rows)} off-filter promoted listings dropped)")

    # When each listing was first seen, kept across runs: NEW = appeared in the last 48 hours.
    # The very first run is the baseline, so it does not flag everything as new.
    seen_path = os.path.join(os.path.dirname(DASHBOARD_DATA), "first_seen.json")
    try:
        with open(seen_path, encoding="utf-8") as f:
            first_seen, baseline = json.load(f), False
    except (OSError, ValueError):
        first_seen, baseline = {}, True
    now = int(time.time())
    details = load_details()
    for r in rows:
        r["first_seen"] = first_seen.setdefault(str(r["listing_id"]), 0 if baseline else now)
        r["is_new"] = now - r["first_seen"] < 48 * 3600
        r.update({k: v for k, v in details.get(r["listing_id"], {}).items() if v not in (None, [], "")})
    logger.info(f"{sum(r['listing_id'] in details for r in rows)}/{len(rows)} listings have full details")
    os.makedirs(os.path.dirname(seen_path), exist_ok=True)
    with open(seen_path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(first_seen, f)
    os.replace(seen_path + ".tmp", seen_path)

    # Changelog: what appeared, left or changed price since the last complete scrape (kept per search)
    hist_path = os.path.join(os.path.dirname(DASHBOARD_DATA), f"history_{tag}.json")
    try:
        with open(hist_path, encoding="utf-8") as f:
            history = json.load(f)
    except (OSError, ValueError):
        history = {"listings": {}, "events": [], "since": now}
    if not args.skip_scrape and not incomplete:  # a partial scrape would report missing pages as "gone"
        events = update_history(history["listings"], rows, now)
        history["events"] += events
        with open(hist_path + ".tmp", "w", encoding="utf-8") as f:
            json.dump(history, f)
        os.replace(hist_path + ".tmp", hist_path)
        logger.info("Changes since last scrape: " + (", ".join(
            f"{sum(e['type'] == t for e in events)} {t}" for t in ("new", "gone", "back", "price")) or "none"))
    gone = [{"listing_id": int(i), **h} for i, h in history["listings"].items() if h.get("gone_at")]
    all_condos = load_condos()
    condos = {r["project_id"]: all_condos[r["project_id"]] for r in rows if r.get("project_id") in all_condos}
    logger.info(f"{len(condos)} condos / blocks with their own details")
    fill_build_year(rows, condos)

    def write_dashboard():
        """Sort by total commute and publish to the dashboard (atomic: never half-written)."""
        rows.sort(key=lambda r: (r.get("commute_total_min") is None, r.get("commute_total_min") or 0,
                                 r.get("price_sgd") or 0))
        os.makedirs(os.path.dirname(DASHBOARD_DATA), exist_ok=True)
        with open(DASHBOARD_DATA + ".tmp", "w", encoding="utf-8") as f:
            json.dump({"generated_at": int(time.time()), "tag": tag, "filters": filters,
                       "offices": offices, "arrive_by": args.arrive_by, "excel": output_excel,
                       "pages_failed": pages_failed, "changes": history["events"][-1000:], "gone": gone, "condos": condos,
                       "tracking_since": history.get("since"),
                       "rows": rows}, f)
        os.replace(DASHBOARD_DATA + ".tmp", DASHBOARD_DATA)

    write_dashboard()  # listings are browsable while commute times are still being looked up
    extra = []
    if offices:
        try:
            commute.enrich(rows, offices, args.arrive_by, on_update=write_dashboard)
        except Exception as e:
            logger.exception(f"Commute lookup failed ({e}) — exporting without commute times")
        extra = ["commute_total_min", "commute_max_min"]
        for name in offices:
            extra += [f"{name}_leave_by", f"{name}_min", f"{name}_car_km", f"{name}_route"]
    try:
        nearby.annotate(rows)  # after the commute step, which is what locates listings without coordinates
    except Exception as e:
        logger.exception(f"FairPrice / park distances failed ({e}) — exporting without them")
    write_dashboard()

    for r in rows:  # Excel only: the dashboard looks condos up by project_id
        c = condos.get(r.get("project_id")) or {}
        r.update({f"condo_{k}": ", ".join(v) if isinstance(v, list) else v
                  for k, v in c.items() if k in ("units", "blocks", "floors", "pools", "facilities") and v})
    extra += [c for c in ("condo_units", "condo_blocks", "condo_floors", "condo_pools", "condo_facilities",
                          "fairprice_m", "fairprice_name", "park_m", "park_name", "postcode", "furnishing", "floor_level", "lease_term", "agent_phone",
                          "agent_rating", "headline", "description", "lat", "lon")
              if any(r.get(c) for r in rows)]
    flat = [{**r, **{f"{n}_{k}": v for n, c in (r.get("commute") or {}).items()
                     for k, v in (("leave_by", c.get("depart")), ("min", c["min"]), ("car_km", c.get("car_km")),
                                  ("route", commute.legs_text(c) or "estimate"))}}
            for r in rows]
    exporter.export(flat, output_excel, filter_summary=tag, extra_columns=extra)
    logger.info(f"Saved: {output_excel}")
    logger.info(f"DONE {len(rows)} listings -> {DASHBOARD_DATA}")
    if incomplete:
        sys.exit(2)  # everything found was exported, but a supervisor should run this again


if __name__ == "__main__":
    main()
