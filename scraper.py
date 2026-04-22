"""Main scraper — fetch → parse → export."""
import os
import time
import math
import logging

from scrapling.fetchers import StealthySession

import config
import parsers
import exporter

os.makedirs("logs", exist_ok=True)
os.makedirs(config.OUTPUT_DIR, exist_ok=True)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.FileHandler(config.LOG_FILE),
        logging.StreamHandler(),
    ],
)
log = logging.getLogger("pg-scraper")


def fetch_with_retry(session, url: str, page_num: int) -> str:
    last_err = None
    for attempt in range(1, config.MAX_RETRIES + 1):
        try:
            response = session.fetch(url, network_idle=True, google_search=False)
            raw = response.body if hasattr(response, "body") else response.html_content
            html = raw.decode("utf-8") if isinstance(raw, bytes) else raw
            if "__NEXT_DATA__" not in html:
                raise ValueError("Cloudflare challenge or empty response")
            return html
        except Exception as e:
            last_err = e
            wait = config.RETRY_BACKOFF * attempt
            log.warning(f"Page {page_num} attempt {attempt} failed: {e}. Retry in {wait}s")
            time.sleep(wait)
    raise RuntimeError(f"All retries exhausted for page {page_num}: {last_err}")


def run():
    log.info("=" * 60)
    log.info("PropertyGuru scraper starting")
    log.info("=" * 60)

    all_rows: list[dict] = []
    seen_ids: set = set()

    with StealthySession(
        headless=True,
        solve_cloudflare=True,
        disable_resources=True,
        block_webrtc=True,
    ) as session:

        url1 = config.build_url(1)
        log.info(f"Fetching page 1: {url1[:120]}...")
        html = fetch_with_retry(session, url1, 1)
        count, rows = parsers.parse_page(html, 1)
        total_pages = math.ceil(count / config.LISTINGS_PER_PAGE)
        log.info(f"Total results: {count} | Pages: {total_pages}")

        for r in rows:
            if r["listing_id"] not in seen_ids:
                seen_ids.add(r["listing_id"])
                all_rows.append(r)

        for p in range(2, total_pages + 1):
            time.sleep(config.DELAY_SECONDS)
            log.info(f"Fetching page {p}/{total_pages}")
            try:
                html = fetch_with_retry(session, config.build_url(p), p)
                _, rows = parsers.parse_page(html, p)
                new = 0
                for r in rows:
                    if r["listing_id"] not in seen_ids:
                        seen_ids.add(r["listing_id"])
                        all_rows.append(r)
                        new += 1
                log.info(f"  +{new} new (total: {len(all_rows)})")
            except Exception as e:
                log.error(f"  page {p} permanently failed: {e}")

    log.info(f"Done fetching. Unique listings: {len(all_rows)}")
    exporter.export(all_rows, config.OUTPUT_FILE)
    log.info(f"Saved: {config.OUTPUT_FILE}")
    expected_ok = abs(len(all_rows) - config.EXPECTED_TOTAL) <= 25
    log.info(f"Count match expected {config.EXPECTED_TOTAL}? {'YES' if expected_ok else 'NO'}")


if __name__ == "__main__":
    run()
