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
_RETRY_WAIT = [5, 15, 30, 60]  # seconds to wait before each retry of a blocked page
DETAILS_FILE = os.path.join(_BASE_DIR, "output", "details.jsonl")  # per-listing cache, all searches


CONDOS_FILE = os.path.join(_BASE_DIR, "output", "condos.jsonl")    # per-condo cache: each project page is read once


def _load_cache(path: str, key: str) -> dict[int, dict]:
    cache = {}
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                try:
                    d = json.loads(line)
                    cache[d[key]] = d
                except Exception:
                    continue
    return cache


def load_details() -> dict[int, dict]:
    return _load_cache(DETAILS_FILE, "listing_id")


def load_condos() -> dict[int, dict]:
    return _load_cache(CONDOS_FILE, "project_id")


def _html(response: Response) -> str:
    raw = getattr(response, "body", None) or getattr(response, "html_content", b"")
    return raw.decode("utf-8", errors="replace") if isinstance(raw, bytes) else (raw or "")


class PropertyGuruSpider(Spider):
    name = "propertyguru"
    logging_level = logging.INFO  # DEBUG logs every blocked ad request

    # One Cloudflare-cleared browser, several tabs: pages after the first load in ~3s each
    download_delay = config.DELAY_SECONDS
    concurrent_requests = config.CONCURRENCY
    max_blocked_retries = len(_RETRY_WAIT)

    screenshot_dir = os.path.join(_BASE_DIR, "debug_screenshots")

    def __init__(self, *args, filters: dict | None = None, details: bool = True, **kwargs):
        # filters holds any subset of config.build_query() kwargs, plus an optional
        # "property_type_groups" list (e.g. ["N", "H"]) to cover several groups in one run
        self.filters = dict(filters or {})
        tag = config.run_tag(**self.filters)
        groups = self.filters.pop("property_type_groups", None) or [
            self.filters.get("property_type_group", config.PROPERTY_TYPE_GROUP)]
        self.searches = [{**self.filters, "property_type_group": g} for g in groups]
        # Scrapes are written to a .part file; run.py promotes it once the scrape is complete,
        # so a blocked or interrupted scrape can never replace the last good result.
        self.data_file = os.path.join(_BASE_DIR, f"listings_{tag}.jsonl.part")
        if "crawldir" not in kwargs:
            kwargs["crawldir"] = os.path.join(_BASE_DIR, f"crawl_data_{tag}")
        super().__init__(*args, **kwargs)
        os.makedirs(self.screenshot_dir, exist_ok=True)
        self.seen_ids: set = set()
        self.pages_total = 0
        self.pages_done = 0
        self.pages_failed: list[str] = []
        # Listing pages already read in an earlier run are never fetched again
        self.fetch_details = details
        self.detail_ids: set = {i for i, d in load_details().items() if d.get("v") == parsers.DETAIL_VERSION}
        self.details_total = 0
        self.details_done = 0
        # Condos already read (in any run) or queued in this one: one request per condo, ever
        self.condo_ids: set = {i for i, c in load_condos().items() if c.get("v") == parsers.CONDO_VERSION}
        self.condos_total = 0
        self.condos_done = 0
        os.makedirs(os.path.dirname(DETAILS_FILE), exist_ok=True)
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
        return [config.build_url(1, **s) for s in self.searches]

    def configure_sessions(self, manager):
        # disable_resources blocks CF challenge images → Turnstile can't render
        # block_ads=True only blocks ad/tracker domains, leaves CF challenge URLs intact
        manager.add("stealth", AsyncStealthySession(
            headless=True,
            solve_cloudflare=True,
            block_ads=True,
            block_webrtc=True,
            max_pages=config.CONCURRENCY,
        ), default=True)

    def _make_request(self, search: int, page: int) -> Request:
        return Request(
            config.build_url(page, **self.searches[search]),
            meta={"search": search, "page": page},
            priority=1,  # finish the search pages before reading individual listings
            google_search=False,
            wait_selector="script#__NEXT_DATA__",
            wait_selector_state="attached",  # a <script> is never "visible"
        )

    async def start_requests(self):
        self.pages_total = len(self.searches)
        # First search alone clears Cloudflare; the rest are queued from its parse()
        yield self._make_request(0, 1)

    async def is_blocked(self, response: Response) -> bool:
        # No listing payload = Cloudflare interstitial or a half-loaded page.
        # The engine re-queues these (dont_filter) up to max_blocked_retries times.
        return await super().is_blocked(response) or "__NEXT_DATA__" not in _html(response)

    async def retry_blocked_request(self, request: Request, response: Response) -> Request:
        wait = _RETRY_WAIT[min(request._retry_count, len(_RETRY_WAIT)) - 1]
        page = request.meta.get("page")
        logger.warning(f"{request.url[-60:]}: blocked (HTTP {response.status}), "
                       f"retry {request._retry_count}/{self.max_blocked_retries} after {wait}s")
        if page and request._retry_count == self.max_blocked_retries:
            self.pages_failed.append(request.url)  # removed again in parse() if this last try works
            with open(os.path.join(self.screenshot_dir, f"blocked_page_{page}.html"), "w", encoding="utf-8") as f:
                f.write(_html(response)[:5000])
        await asyncio.sleep(wait)
        return request

    async def on_error(self, request: Request, error: Exception) -> None:
        # Timeouts / browser errors would otherwise drop the page silently
        if request._retry_count < self.max_blocked_retries and self._engine:
            retry = request.copy()
            retry._retry_count += 1
            retry.dont_filter = True
            logger.warning(f"{request.url[-60:]}: {type(error).__name__}: {error} "
                           f"— retry {retry._retry_count}/{self.max_blocked_retries}")
            await self._engine.scheduler.enqueue(retry)
        else:
            logger.error(f"{request.url[-60:]}: giving up — {error}")
            if request.meta.get("page"):
                self.pages_failed.append(request.url)

    async def parse(self, response: Response) -> AsyncGenerator[Union[dict, Request], None]:
        search, page_num = response.meta.get("search", 0), response.meta.get("page", 1)
        url = config.build_url(page_num, **self.searches[search])
        if url in self.pages_failed:
            self.pages_failed.remove(url)

        try:
            count, rows, total_pages = parsers.parse_page_full(_html(response), page_num)
        except Exception as e:
            logger.exception(f"Page {page_num}: parse error — {e}")
            self.pages_failed.append(url)
            return

        new_count = 0
        with open(self.data_file, "a", encoding="utf-8") as f:
            for row in rows:
                if row["listing_id"] not in self.seen_ids:
                    self.seen_ids.add(row["listing_id"])
                    row["scraped_at"] = int(time.time())
                    f.write(json.dumps(row) + "\n")
                    new_count += 1
                    yield row

        if self.fetch_details:
            for row in rows:
                if row["listing_id"] not in self.detail_ids and row.get("listing_url"):
                    self.detail_ids.add(row["listing_id"])
                    self.details_total += 1
                    yield Request(row["listing_url"], callback=self.parse_detail, google_search=False,
                                  wait_selector="script#__NEXT_DATA__", wait_selector_state="attached")
            for project in {r["project_id"] for r in rows if r.get("project_id")} - self.condo_ids:
                self.condo_ids.add(project)
                self.condos_total += 1
                # the site finds the project by the number alone; the name part of the URL is ignored
                yield Request(f"https://www.propertyguru.com.sg/project/x-{project}", callback=self.parse_condo,
                              google_search=False, wait_selector="script#__NEXT_DATA__",
                              wait_selector_state="attached")

        self.pages_done += 1
        if page_num == 1:
            total_pages = total_pages or math.ceil(count / config.LISTINGS_PER_PAGE)
            self.pages_total += max(total_pages - 1, 0)
            group = self.searches[search]["property_type_group"]
            logger.info(f"Search {group}: {count} results, {total_pages} pages")
            for p in range(2, total_pages + 1):
                yield self._make_request(search, p)
            if search == 0:
                for other in range(1, len(self.searches)):
                    yield self._make_request(other, 1)

        self.pages_total = max(self.pages_total, self.pages_done)  # resumed runs skip start_requests
        logger.info(f"PROGRESS pages {self.pages_done}/{self.pages_total} | "
                    f"page {page_num}: {len(rows)} listings, +{new_count} new | total {len(self.seen_ids)}")

    async def parse_detail(self, response: Response) -> AsyncGenerator[Union[dict, Request], None]:
        self.details_done += 1
        try:
            detail = parsers.parse_detail(_html(response))
            detail["fetched_at"] = int(time.time())
            with open(DETAILS_FILE, "a", encoding="utf-8") as f:
                f.write(json.dumps(detail) + "\n")
        except Exception as e:  # listing removed or page layout changed: the search-page data still stands
            logger.warning(f"{response.url[-60:]}: no details ({type(e).__name__}: {e})")
        if self.details_done % 10 == 0 or self.details_done == self.details_total:
            logger.info(f"PROGRESS details {self.details_done}/{self.details_total}")
        return
        yield  # async generator, as the engine expects

    async def parse_condo(self, response: Response) -> AsyncGenerator[Union[dict, Request], None]:
        self.condos_done += 1
        try:
            condo = parsers.parse_condo(_html(response))
            condo["fetched_at"] = int(time.time())
            with open(CONDOS_FILE, "a", encoding="utf-8") as f:
                f.write(json.dumps(condo) + "\n")
        except Exception as e:  # no project page for this one: it is simply tried again next run
            logger.warning(f"{response.url[-60:]}: no condo details ({type(e).__name__}: {e})")
        if self.condos_done % 10 == 0 or self.condos_done == self.condos_total:
            logger.info(f"PROGRESS condos {self.condos_done}/{self.condos_total}")
        return
        yield
