import asyncio
import json
import os
import math
import time
import logging
from typing import AsyncGenerator, Union

from scrapling.spiders import Spider, Request, Response
from scrapling.fetchers import AsyncStealthySession
import config
import parsers

logger = logging.getLogger("spider")

_BASE_DIR = os.path.dirname(os.path.abspath(__file__))
_MAX_PAGE_RETRIES = 3   # retries before pausing for a blocked page
_RETRY_WAIT = [15, 30, 60]  # seconds to wait before each retry attempt


class PropertyGuruSpider(Spider):
    name = "propertyguru"

    # Throttle to avoid re-triggering Cloudflare challenges mid-run
    download_delay = 5       # seconds between requests
    concurrent_requests = 1  # serial — one page at a time

    screenshot_dir = os.path.join(_BASE_DIR, "debug_screenshots")

    def __init__(self, *args, filters: dict | None = None, **kwargs):
        # filters holds any subset of config.build_query() kwargs
        self.filters = filters or {}
        tag = config.run_tag(**self.filters)
        self.data_file = os.path.join(_BASE_DIR, f"listings_{tag}.jsonl")
        if "crawldir" not in kwargs:
            kwargs["crawldir"] = os.path.join(_BASE_DIR, f"crawl_data_{tag}")
        super().__init__(*args, **kwargs)
        os.makedirs(self.screenshot_dir, exist_ok=True)
        self.seen_ids: set = set()
        self._page_retries: dict[str, int] = {}  # url -> retry count
        if os.path.exists(self.data_file):
            with open(self.data_file, "r", encoding="utf-8") as f:
                for line in f:
                    try:
                        self.seen_ids.add(json.loads(line)["listing_id"])
                    except Exception:
                        continue
            logger.info(f"Resumed: loaded {len(self.seen_ids)} existing IDs from {self.data_file}")

    @property
    def start_urls(self):
        return [config.build_url(1, **self.filters)]

    def configure_sessions(self, manager):
        # disable_resources blocks CF challenge images → Turnstile can't render
        # block_ads=True only blocks ad/tracker domains, leaves CF challenge URLs intact
        manager.add("stealth", AsyncStealthySession(
            headless=True,
            solve_cloudflare=True,
            block_ads=True,
            block_webrtc=True,
        ), default=True)

    def _make_request(self, url: str) -> Request:
        return Request(
            url,
            google_search=False,
            wait_selector="script#__NEXT_DATA__",
        )

    async def start_requests(self):
        yield self._make_request(config.build_url(1, **self.filters))

    async def _screenshot(self, response: Response, label: str):
        try:
            if not (hasattr(response, "page") and response.page):
                return
            path = os.path.join(self.screenshot_dir, f"{label}_{int(time.time())}.png")
            await response.page.screenshot(path=path)
            logger.info(f"Screenshot: {path}")
        except Exception as e:
            logger.warning(f"Screenshot failed: {e}")

    async def parse(self, response: Response) -> AsyncGenerator[Union[dict, Request], None]:
        try:
            page_num = int(response.url.split("page=")[1].split("&")[0]) if "page=" in response.url else 1
        except Exception:
            page_num = 0

        logger.info(f"Processing page {page_num} | {response.url[:80]}...")

        html = response.text if hasattr(response, "text") else ""
        if not html:
            raw = getattr(response, "body", None) or getattr(response, "html_content", b"")
            html = raw.decode("utf-8") if isinstance(raw, bytes) else raw

        if "__NEXT_DATA__" not in html:
            url = response.url
            attempt = self._page_retries.get(url, 0)
            dump = os.path.join(self.screenshot_dir, f"blocked_page_{page_num}_attempt{attempt}.html")
            with open(dump, "w", encoding="utf-8") as f:
                f.write(html[:5000])
            await self._screenshot(response, f"blocked_{page_num}_attempt{attempt}")

            if attempt < _MAX_PAGE_RETRIES:
                wait = _RETRY_WAIT[attempt]
                self._page_retries[url] = attempt + 1
                logger.warning(
                    f"Page {page_num}: no __NEXT_DATA__ (CF block), "
                    f"retry {attempt + 1}/{_MAX_PAGE_RETRIES} after {wait}s"
                )
                await asyncio.sleep(wait)
                yield self._make_request(url)
            else:
                logger.error(
                    f"Page {page_num}: CF block persisted after {_MAX_PAGE_RETRIES} retries — pausing"
                )
                self._page_retries.pop(url, None)
                yield self._make_request(url)
                self.pause()
            return

        self._page_retries.pop(response.url, None)  # success — clear retry counter

        try:
            count, rows = parsers.parse_page(html, page_num)
        except Exception as e:
            logger.exception(f"Page {page_num}: parse error — {e}")
            await self._screenshot(response, f"parse_error_{page_num}")
            yield Request(response.url, google_search=False, dont_filter=True)
            return

        logger.info(f"Page {page_num}: {len(rows)} listings (total reported: {count})")

        new_count = 0
        with open(self.data_file, "a", encoding="utf-8") as f:
            for row in rows:
                if row["listing_id"] not in self.seen_ids:
                    self.seen_ids.add(row["listing_id"])
                    f.write(json.dumps(row) + "\n")
                    new_count += 1
                    yield row

        logger.info(f"Page {page_num}: +{new_count} new (running total: {len(self.seen_ids)})")

        if page_num == 1:
            total_pages = math.ceil(count / config.LISTINGS_PER_PAGE)
            logger.info(f"Discovered {total_pages} total pages — queueing pages 2–{total_pages}")
            for p in range(2, total_pages + 1):
                yield self._make_request(config.build_url(p, **self.filters))
