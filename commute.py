"""Public-transport commute times for listings.

Uses the keyless Transitous API (MOTIS router on LTA's published timetables) for
both geocoding and door-to-door transit routing. Everything is cached on disk, so
re-runs only look up addresses/routes that have not been seen before.

If a Google Maps key is present (output/google_maps_key.txt or $GOOGLE_MAPS_API_KEY,
Routes API enabled), exact routes come from Google instead: the same answer Google
Maps gives, and fast. Transitous stays as the fallback and does estimates and car km.

The API allows a short burst, then about one request every 3 seconds. So commute
times come in two passes: a bulk estimate for every listing (a few requests in
total), then exact routes — when to leave home to be at the office by 09:00, with
step-by-step legs — best first. Driving distance comes from one bulk request.
"""
import gzip
import json
import logging
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

logger = logging.getLogger("commute")

API = "https://api.transitous.org/api/v1"
_HEADERS = {"User-Agent": "propertyguru-commute-tool/1.0", "Accept-Encoding": "gzip"}
_WORKERS = 2  # the server queues anything faster than its rate limit, so more does not help
_SGT = timezone(timedelta(hours=8))
_OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "output")


class _Cache(dict):
    """JSON-file-backed dict; saved atomically so a crash never corrupts it."""

    def __init__(self, name: str):
        super().__init__()
        self.path = os.path.join(_OUT_DIR, name)
        self.lock = threading.Lock()
        try:
            with open(self.path, encoding="utf-8") as f:
                self.update(json.load(f))
        except (OSError, ValueError):
            pass

    def save(self):
        with self.lock:
            os.makedirs(_OUT_DIR, exist_ok=True)
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(dict(self), f)  # snapshot: worker threads keep adding while this writes
            os.replace(tmp, self.path)


_geo_cache = _Cache("geocode_cache.json")
_route_cache = _Cache("route_cache.json")

GOOGLE_ROUTES = "https://routes.googleapis.com/directions/v2:computeRoutes"
_GOOGLE_FIELDS = ("routes.duration,routes.legs.steps.travelMode,routes.legs.steps.staticDuration,"
                  "routes.legs.steps.transitDetails.stopDetails,"
                  "routes.legs.steps.transitDetails.transitLine.nameShort,"
                  "routes.legs.steps.transitDetails.transitLine.name,"
                  "routes.legs.steps.transitDetails.transitLine.vehicle.type")
_google_down = False  # set after a failure so one bad key does not cost a failed call per route


def _google_key() -> str | None:
    if _google_down:
        return None
    try:
        with open(os.path.join(_OUT_DIR, "google_maps_key.txt"), encoding="utf-8") as f:
            return f.read().strip() or None
    except OSError:
        return os.environ.get("GOOGLE_MAPS_API_KEY") or None


def _get(path: str, **params):
    """GET JSON with retries. Raises after the last attempt."""
    url = f"{API}/{path}?{urllib.parse.urlencode(params)}"
    for attempt in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=_HEADERS), timeout=45) as r:
                body = r.read()
                return json.loads(gzip.decompress(body) if r.headers.get("Content-Encoding") == "gzip" else body)
        except (urllib.error.URLError, OSError, ValueError) as e:
            # 4xx other than 429 will not get better by retrying
            if isinstance(e, urllib.error.HTTPError) and e.code != 429 and e.code < 500:
                raise
            if attempt == 3:
                raise
            time.sleep(2 ** attempt * 2)


def _geocode(query: str) -> list[dict]:
    """Singapore geocoding candidates for a free-text query (cached)."""
    if query not in _geo_cache:
        hits = _get("geocode", text=f"{query}, Singapore")
        _geo_cache[query] = [
            {k: h.get(k) for k in ("lat", "lon", "name", "type", "street", "houseNumber")}
            for h in hits if h.get("country") == "SG"
        ][:5]
    return _geo_cache[query]


def _nums(s: str | None) -> set[str]:
    return set(re.findall(r"\d+[a-z]?", (s or "").lower()))


def locate(row: dict) -> tuple[float, float, str] | None:
    """(lat, lon, source) for a listing. source is 'listing', 'address', 'name' or 'mrt'.

    The geocoder happily returns a neighbouring block or a similarly named condo,
    so each candidate is checked against the listing before it is trusted.
    """
    if row.get("lat") is not None and row.get("lon") is not None and row.get("geo_source") in (None, "listing"):
        return row["lat"], row["lon"], "listing"  # exact, from the listing's own page
    full = row.get("full_address") or ""
    addr = full.split(",")[0].strip() if "," in full else ""
    title = (row.get("title") or "").strip()

    if addr[:1].isdigit():
        for h in _geocode(addr):
            if h["type"] == "ADDRESS" and (h["street"] or "~").lower() in addr.lower() \
                    and _nums(h["houseNumber"]) & _nums(addr.lower().replace((h["street"] or "~").lower(), "")):
                return h["lat"], h["lon"], "address"
    if title:
        t = title.casefold()
        for h in _geocode(title):
            n = (h["name"] or "").casefold()
            if n and (n.startswith(t) or t.startswith(n)):
                return h["lat"], h["lon"], "name"
    if row.get("mrt_station"):
        # Last resort: route from the nearest station and add the listing's own walk time
        station = re.sub(r"\s*\(U/C\)", "", row["mrt_station"])
        hits = _geocode(station) or _geocode(re.sub(r"\s+(MRT|LRT)$", "", station) + " Station")
        for h in hits:
            if h["type"] == "STOP":
                return h["lat"], h["lon"], "mrt"
    return None


def parse_place(text: str) -> tuple[float, float]:
    """'1.2840,103.8514' or a free-text address -> (lat, lon)."""
    m = re.fullmatch(r"\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*", text)
    if m:
        return float(m.group(1)), float(m.group(2))
    hits = _geocode(text)
    if not hits:
        raise ValueError(f"Could not find '{text}' in Singapore — try a street address or 'lat,lon'")
    return hits[0]["lat"], hits[0]["lon"]


def weekday_utc(hhmm: str = "09:00", now: datetime | None = None) -> str:
    """Next weekday (from tomorrow) at `hhmm` Singapore time, as a UTC ISO string."""
    hh, mm = (int(x) for x in hhmm.split(":"))
    day = (now or datetime.now(_SGT)).astimezone(_SGT) + timedelta(days=1)
    while day.weekday() >= 5:
        day += timedelta(days=1)
    return day.replace(hour=hh, minute=mm, second=0, microsecond=0) \
              .astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _hhmm(iso: str) -> str:
    return datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone(_SGT).strftime("%H:%M")


def _earlier(hhmm: str, minutes: int) -> str:
    return (datetime.strptime(hhmm, "%H:%M") - timedelta(minutes=minutes)).strftime("%H:%M")


def _summarise(it: dict) -> dict:
    legs = []
    for leg in it["legs"]:
        mins = round(leg["duration"] / 60)
        if leg["mode"] == "WALK":
            if mins > 2:  # shorter walks are platform changes
                legs.append({"mode": "WALK", "min": mins})
        else:
            legs.append({
                "mode": leg["mode"], "line": leg.get("routeShortName") or leg["mode"].title(),
                "from": leg["from"]["name"].title(), "to": leg["to"]["name"].title(), "min": mins,
            })
    return {
        "min": round(it["duration"] / 60),
        "transfers": it.get("transfers", 0),
        "walk_min": sum(l["min"] for l in legs if l["mode"] == "WALK"),
        "depart": _hhmm(it["startTime"]),   # leave home at
        "arrive": _hhmm(it["endTime"]),     # at the office door
        "legs": legs,
    }


def _key(origin, dest, arrive: str) -> str:
    return f"{origin[0]:.4f},{origin[1]:.4f}>{dest[0]:.4f},{dest[1]:.4f}@by{arrive}"


def estimate(origins: list[tuple[float, float]], dest: tuple[float, float], arrive: str = "09:00") -> dict:
    """origin -> {'min', 'transfers', 'estimate': True} for many origins in one request per 100.

    Bulk many-to-one search for trips arriving by `arrive`; no legs or leave time, and a
    few minutes pessimistic compared with route(), but good enough to rank on.
    """
    out = {}
    for i in range(0, len(origins), 100):
        chunk = origins[i:i + 100]
        d = _get("../experimental/one-to-many-intermodal", one=f"{dest[0]};{dest[1]}",
                 many=",".join(f"{a};{b}" for a, b in chunk), time=weekday_utc(arrive), arriveBy="true")
        for o, pareto in zip(chunk, d.get("transit_durations") or []):
            best = min(pareto, key=lambda x: x["duration"], default=None)
            if best:
                mins = round(best["duration"] / 60)
                out[o] = {"min": mins, "transfers": best["transfers"], "walk_min": None,
                          "depart": _earlier(arrive, mins), "arrive": arrive, "legs": [], "estimate": True}
    return out


# A map pin can land on a path the router cannot connect to the street network; a point
# ~110 m away then routes fine, so these offsets are tried in turn before giving up.
_NUDGES = ((0, 0), (0.001, 0), (-0.001, 0), (0, 0.001), (0, -0.001))


def car_km(origins: list[tuple[float, float]], dest: tuple[float, float]) -> None:
    """Driving distance from each origin to dest, into the cache (one request per 100 origins)."""
    for dlat, dlon in _NUDGES:
        todo = [o for o in origins if _car_key(o, dest) not in _route_cache]
        for i in range(0, len(todo), 100):
            chunk = todo[i:i + 100]
            d = _get("one-to-many", one=f"{dest[0]};{dest[1]}",
                     many=",".join(f"{a + dlat};{b + dlon}" for a, b in chunk),
                     mode="CAR", max=7200, maxMatchingDistance=250, arriveBy="true", withDistance="true")
            for o, hit in zip(chunk, d):
                if hit.get("distance"):
                    _route_cache[_car_key(o, dest)] = round(hit["distance"] / 1000, 1)


def _car_key(origin, dest) -> str:
    return f"car:{origin[0]:.4f},{origin[1]:.4f}>{dest[0]:.4f},{dest[1]:.4f}"


def _time(iso: str) -> datetime:
    return datetime.fromisoformat(iso.replace("Z", "+00:00"))


def _summarise_google(rt: dict, arrive_utc: str) -> dict:
    """One Google route -> the same shape _summarise() gives."""
    steps = (rt.get("legs") or [{}])[0].get("steps") or []
    secs = lambda st: int((st.get("staticDuration") or "0s").rstrip("s") or 0)
    legs, walk, rides = [], 0, []

    def flush_walk():
        nonlocal walk
        if walk > 150:  # shorter walks are platform changes
            legs.append({"mode": "WALK", "min": round(walk / 60)})
        walk = 0

    for st in steps:
        td = st.get("transitDetails")
        if not td:
            walk += secs(st)
            continue
        flush_walk()
        stops, line = td["stopDetails"], td.get("transitLine") or {}
        rides.append(stops)
        legs.append({"mode": (line.get("vehicle") or {}).get("type") or "TRANSIT",
                     "line": line.get("nameShort") or line.get("name") or "Transit",
                     "from": stops["departureStop"]["name"], "to": stops["arrivalStop"]["name"],
                     "min": round((_time(stops["arrivalTime"]) - _time(stops["departureTime"])).total_seconds() / 60)})
    after = walk
    flush_walk()
    if rides:  # door to door: walk to the first stop ... walk from the last one
        first = next(i for i, st in enumerate(steps) if st.get("transitDetails"))
        start = _time(rides[0]["departureTime"]) - timedelta(seconds=sum(secs(st) for st in steps[:first]))
        end = _time(rides[-1]["arrivalTime"]) + timedelta(seconds=after)
    else:      # close enough to walk
        end = _time(arrive_utc)
        start = end - timedelta(seconds=int(rt["duration"].rstrip("s")))
    return {"min": round((end - start).total_seconds() / 60), "transfers": max(len(rides) - 1, 0),
            "walk_min": sum(l["min"] for l in legs if l["mode"] == "WALK"),
            "depart": start.astimezone(_SGT).strftime("%H:%M"), "arrive": end.astimezone(_SGT).strftime("%H:%M"),
            "legs": legs, "source": "google"}


def _google_route(origin, dest, arrive: str, key: str) -> dict | None:
    def place(p):
        return {"location": {"latLng": {"latitude": p[0], "longitude": p[1]}}}

    when = weekday_utc(arrive)
    body = json.dumps({"origin": place(origin), "destination": place(dest), "travelMode": "TRANSIT",
                       "arrivalTime": when, "computeAlternativeRoutes": True}).encode()
    req = urllib.request.Request(GOOGLE_ROUTES, data=body, headers={
        "Content-Type": "application/json", "X-Goog-Api-Key": key, "X-Goog-FieldMask": _GOOGLE_FIELDS})
    with urllib.request.urlopen(req, timeout=30) as r:
        options = [_summarise_google(rt, when) for rt in json.load(r).get("routes") or []]
    # leave as late as possible; among equals, the shorter trip
    return max(options, key=lambda o: (o["depart"], -o["min"]), default=None)


def cached_route(origin, dest, arrive: str) -> dict | None:
    """Best exact route on file: Google's when there is one, else Transitous'."""
    key = _key(origin, dest, arrive)
    return _route_cache.get(key + "/g") or _route_cache.get(key)


def route(origin: tuple[float, float], dest: tuple[float, float], arrive: str = "09:00") -> dict | None:
    """The public-transport trip with the latest leave time that still reaches dest by `arrive` (cached)."""
    global _google_down
    key = _key(origin, dest, arrive)
    google = _google_key()
    if google and not _route_cache.get(key + "/g"):
        try:
            found = _google_route(origin, dest, arrive, google)
            if found:
                _route_cache[key + "/g"] = found
        except urllib.error.HTTPError as e:
            if e.code in (400, 401, 403, 429):  # bad key, API off, or over quota: stop asking
                _google_down = True
                logger.error(f"Google Routes refused the request (HTTP {e.code}) — using Transitous for the rest")
        except (OSError, ValueError, KeyError) as e:
            logger.warning(f"Google route failed ({e}) — falling back to Transitous for this one")
    if _route_cache.get(key + "/g"):
        return _route_cache[key + "/g"]
    if not _route_cache.get(key):
        for dlat, dlon in _NUDGES:
            d = _get("plan", fromPlace=f"{origin[0] + dlat},{origin[1] + dlon}", toPlace=f"{dest[0]},{dest[1]}",
                     time=weekday_utc(arrive), arriveBy="true", directModes="WALK")
            options = (d.get("itineraries") or []) + (d.get("direct") or [])
            if options:
                # leave as late as possible; among equals, the shorter trip
                best = max(options, key=lambda i: (i["startTime"], -i["duration"]))
                _route_cache[key] = _summarise(best)  # "no route" is never cached: it may be transient
                break
    return _route_cache.get(key)


def legs_text(c: dict) -> str:
    return " > ".join(
        f"Walk {l['min']}m" if l["mode"] == "WALK" else f"{l['line']} {l['from']}→{l['to']} {l['min']}m"
        for l in c["legs"])


def _each(fn, items, label, every=None):
    """Run fn over items in a small thread pool; failures are logged, never fatal.

    `every()` is called after each 25 items so partial results are saved and shown.
    """
    done, failed = 0, 0
    lock = threading.Lock()  # `every` writes files: one at a time

    def one(item):
        nonlocal done, failed
        try:
            return fn(item)
        except Exception as e:
            failed += 1
            logger.warning(f"{label} failed for {item!r}: {e}")
            return None
        finally:
            done += 1
            if done % 25 == 0 or done == len(items):
                logger.info(f"PROGRESS {label} {done}/{len(items)}")
                if every:
                    try:
                        with lock:
                            every()
                    except Exception as e:  # a failed progress save must not cost the routes already found
                        logger.warning(f"Progress save failed: {e}")

    # Google takes requests in parallel; Transitous queues anything beyond its rate limit
    pool = ThreadPoolExecutor(8 if label == "route" and _google_key() else _WORKERS)
    try:
        results = list(pool.map(one, items))
    except BaseException:  # Stop / Ctrl+C: drop the queue instead of working through it
        pool.shutdown(wait=False, cancel_futures=True)
        raise
    pool.shutdown()
    return results, failed


def enrich(rows: list[dict], offices: dict[str, str], arrive: str = "09:00", on_update=None) -> list[dict]:
    """Add lat/lon, per-office commute and total/max commute minutes to each row (in place).

    `on_update()` is called whenever the rows have meaningfully better data: once
    after the bulk estimates, then after every 25 exact routes.
    """
    dests = {name: parse_place(place) for name, place in offices.items()}

    def place_key(r):
        return (r.get("full_address") or "", r.get("title") or "", r.get("mrt_station") or "",
                r.get("lat"), r.get("lon"))

    places = {place_key(r): r for r in rows}
    found, geo_failed = _each(locate, list(places.values()), "geocode", _geo_cache.save)
    located = dict(zip(places, found))
    origins = sorted({loc[:2] for loc in located.values() if loc})

    estimates = {}
    for name, dest in dests.items():
        try:
            estimates[name] = estimate(origins, dest, arrive)
        except Exception as e:
            logger.warning(f"Bulk estimate to {name} failed ({e}) — exact routes only")
            estimates[name] = {}
        try:
            car_km(origins, dest)
        except Exception as e:
            logger.warning(f"Driving distance to {name} failed ({e})")

    def apply():
        for r in rows:
            loc = located[place_key(r)]
            r["lat"], r["lon"], r["geo_source"] = loc or (None, None, None)
            r["commute"] = {}
            for name, dest in dests.items() if loc else ():
                c = cached_route(loc, dest, arrive) or estimates[name].get(loc[:2])
                if not c:
                    continue
                c = {**c, "car_km": _route_cache.get(_car_key(loc, dest))}
                if loc[2] == "mrt":  # routed from the station: add the walk from home
                    walk = r.get("mrt_walk_min") or 0
                    c.update(min=c["min"] + walk, walk_min=(c["walk_min"] or 0) + walk,
                             depart=_earlier(c["depart"], walk), legs=[{"mode": "WALK", "min": walk}] + c["legs"])
                r["commute"][name] = c
            times = [c["min"] for c in r["commute"].values()]
            complete = bool(times) and len(times) == len(dests)
            r["commute_total_min"] = sum(times) if complete else None
            r["commute_max_min"] = max(times) if complete else None
        if on_update:
            on_update()

    apply()
    logger.info(f"Commute estimates ready for {sum(r['commute_total_min'] is not None for r in rows)}"
                f"/{len(rows)} listings — refining with exact routes")

    def est_total(o):  # exact routes for the most promising homes first
        return sum(estimates[n].get(o, {}).get("min", 999) for n in dests)

    jobs = [(o, d) for o in sorted(origins, key=est_total) for d in dests.values()
            if not _route_cache.get(_key(o, d, arrive) + ("/g" if _google_key() else ""))]

    def checkpoint():
        _route_cache.save()
        apply()

    _, route_failed = _each(lambda j: route(j[0], j[1], arrive), jobs, "route", checkpoint)
    _route_cache.save()
    apply()

    missing = sum(1 for r in rows if r.get("commute_total_min") is None)
    logger.info(f"Commute: {len(rows) - missing}/{len(rows)} listings routed to all offices "
                f"({geo_failed} geocode errors, {route_failed} route errors)")
    return rows
