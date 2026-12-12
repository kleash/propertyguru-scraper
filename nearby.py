"""Straight-line distance from each listing to the nearest FairPrice supermarket and the
nearest big park or reservoir.

Places come from OpenStreetMap: one Overpass query for all of Singapore, kept in
output/places_cache.json for 30 days (the query takes a minute or two, so it is not run per scrape).
"""
import json
import logging
import math
import os
import re
import time
import urllib.parse
import urllib.request

logger = logging.getLogger("nearby")

_CACHE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "output", "places_cache.json")
_MAX_AGE = 30 * 86400
MIN_PARK_M2 = 50_000  # 5 hectares: room to jog; leaves out playground-sized "parks" and ponds
_NOT_A_LAKE = {"river", "canal", "stream", "drain", "ditch", "basin", "pool", "swimming_pool", "cove"}
_OVERPASS = ("https://overpass-api.de/api/interpreter", "https://overpass.private.coffee/api/interpreter")
_QUERY = """[out:json][timeout:150];
area["ISO3166-1"="SG"][admin_level=2]->.sg;
(nwr["shop"="supermarket"]["name"~"fairprice",i](area.sg);
 nwr["shop"="supermarket"]["brand"~"fairprice",i](area.sg);)->.shops;
(way["leisure"~"^(park|nature_reserve)$"]["name"](area.sg);
 relation["leisure"~"^(park|nature_reserve)$"]["name"](area.sg);
 way["natural"="water"]["name"](area.sg);
 relation["natural"="water"]["name"](area.sg);)->.green;
.shops out center tags;
.green out geom;"""


def _xy(lat: float, lon: float) -> tuple[int, int]:
    """Metres on a flat map; accurate to well under 1% across Singapore."""
    return round(lon * 111_320 * math.cos(math.radians(1.35))), round(lat * 110_574)


def _area(ring: list) -> float:
    return abs(sum(x1 * y2 - x2 * y1 for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1]))) / 2


def parse(elements: list[dict]) -> dict:
    """Overpass elements -> {"shops": [[name, x, y]], "parks": [[name, [ring, ...]]]}, parks of 5 ha and up."""
    shops, parks = [], []
    for e in elements:
        tags = e.get("tags", {})
        if tags.get("shop"):
            at = e.get("center") or e
            shops.append([tags.get("name") or "FairPrice", *_xy(at["lat"], at["lon"])])
            continue
        water = tags.get("natural") == "water"
        if (tags.get("water") in _NOT_A_LAKE or (water and re.search(r"canal|river|sungei|drain", tags["name"], re.I))
                or tags.get("access") in ("private", "no") or "barrier" in tags):  # fenced grounds are no jogging park
            continue
        ways = [e] if e["type"] == "way" else [m for m in e.get("members", []) if m.get("role") != "inner"]
        rings = [[_xy(p["lat"], p["lon"]) for p in w["geometry"]] for w in ways if w.get("geometry")]
        if not rings:
            continue
        if e["type"] == "way":
            size = _area(rings[0])
        else:
            # shortcut: a relation's outline comes in unordered pieces, so its bounding box stands in
            # for its area (overstates it); stitch the pieces if small odd-shaped parks start to show up
            xs, ys = [x for r in rings for x, _ in r], [y for r in rings for _, y in r]
            size = (max(xs) - min(xs)) * (max(ys) - min(ys))
        if size >= MIN_PARK_M2:
            parks.append([tags["name"], rings])
    return {"shops": shops, "parks": parks}


def _places() -> dict | None:
    """Cached places; refreshed when older than 30 days. A failed refresh keeps the old copy."""
    try:
        with open(_CACHE, encoding="utf-8") as f:
            cached = json.load(f)
    except (OSError, ValueError):
        cached = None
    if cached and time.time() - cached.get("fetched", 0) < _MAX_AGE:
        return cached
    body = urllib.parse.urlencode({"data": _QUERY}).encode()
    for url in _OVERPASS:
        logger.info(f"Fetching FairPrice stores and parks from OpenStreetMap ({url.split('/')[2]}), up to 3 minutes")
        try:
            req = urllib.request.Request(url, body, {"User-Agent": "propertyguru-commute-tool/1.0"})
            with urllib.request.urlopen(req, timeout=170) as r:  # under the dashboard's 5-minute stall limit
                places = {"fetched": int(time.time()), **parse(json.load(r)["elements"])}
            if places["shops"] and places["parks"]:
                os.makedirs(os.path.dirname(_CACHE), exist_ok=True)
                with open(_CACHE + ".tmp", "w", encoding="utf-8") as f:
                    json.dump(places, f)
                os.replace(_CACHE + ".tmp", _CACHE)
                return places
        except Exception as e:
            logger.warning(f"OpenStreetMap lookup failed ({type(e).__name__}: {e})")
    return cached


def _to_segment(p, a, b) -> float:
    (px, py), (ax, ay), (bx, by) = p, a, b
    dx, dy = bx - ax, by - ay
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy or 1)))
    return math.hypot(px - ax - t * dx, py - ay - t * dy)


def annotate(rows: list[dict]) -> None:
    """Set fairprice_name/fairprice_m and park_name/park_m (metres, straight line) on located rows."""
    places = _places()
    if not places:
        logger.warning("No FairPrice / park data: distances left out this run")
        return
    parks = []
    for name, rings in places["parks"]:
        xs, ys = [x for r in rings for x, _ in r], [y for r in rings for _, y in r]
        parks.append((name, rings, min(xs), max(xs), min(ys), max(ys)))
    for row in rows:
        if row.get("lat") is None or row.get("lon") is None:
            continue
        p = x, y = _xy(row["lat"], row["lon"])
        m, name = min((math.hypot(x - sx, y - sy), n) for n, sx, sy in places["shops"])
        row["fairprice_name"], row["fairprice_m"] = name, round(m / 10) * 10
        best = (float("inf"), None)
        for name, rings, x0, x1, y0, y1 in parks:
            # the park's bounding box cannot be nearer than this, so most parks are skipped unmeasured
            if math.hypot(max(x0 - x, 0, x - x1), max(y0 - y, 0, y - y1)) >= best[0]:
                continue
            m = min(_to_segment(p, a, b) for r in rings for a, b in zip(r, r[1:] or r))
            best = min(best, (m, name))
        row["park_name"], row["park_m"] = best[1], round(best[0] / 10) * 10
