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
import logging
from spider import PropertyGuruSpider
import config
import exporter

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("runner")

_BASE_DIR = os.path.dirname(os.path.abspath(__file__))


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
        "TENURE",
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
    parser.add_argument("--property-group", default=config.PROPERTY_TYPE_GROUP,
                        help=f"N=non-landed L=landed  (default: {config.PROPERTY_TYPE_GROUP})")
    parser.add_argument("--property-types", nargs="+", default=config.PROPERTY_TYPE_CODES,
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

    args = parser.parse_args()

    filters = {
        "listing_type":        args.listing_type,
        "property_type_group": args.property_group,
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
    }

    tag          = config.run_tag(**filters)
    data_file    = os.path.join(_BASE_DIR, f"listings_{tag}.jsonl")
    output_excel = os.path.join(_BASE_DIR, f"propertyguru_{tag}.xlsx")
    crawl_dir    = os.path.join(_BASE_DIR, f"crawl_data_{tag}")

    logger.info(f"Starting PropertyGuru Scraper V2 | {tag}")
    logger.info(f"  Data      : {data_file}")
    logger.info(f"  Excel     : {output_excel}")
    logger.info(f"  Checkpoint: {crawl_dir}")

    spider = PropertyGuruSpider(filters=filters, crawldir=crawl_dir)

    try:
        result = spider.start()
        logger.info(f"Spider finished. Items this session: {len(result.items)}")
    except KeyboardInterrupt:
        logger.info("Paused (Ctrl+C). Re-run the same command to resume.")
    except Exception as e:
        logger.exception(f"Spider error: {e}")
        logger.info("Re-run the same command to resume from checkpoint.")

    if not os.path.exists(data_file):
        logger.warning(f"No data at {data_file} — nothing to export.")
        return

    all_rows, seen = [], set()
    with open(data_file, "r", encoding="utf-8") as f:
        for line in f:
            try:
                item = json.loads(line)
                if item["listing_id"] not in seen:
                    all_rows.append(item)
                    seen.add(item["listing_id"])
            except Exception:
                continue

    logger.info(f"Loaded {len(all_rows)} unique records")
    exporter.export(all_rows, output_excel, filter_summary=tag)
    logger.info(f"Saved: {output_excel}")


if __name__ == "__main__":
    main()
