"""Offline unit tests — no browser, no network. Safe for CI.

    pytest tests/test_offline.py -v
"""
import json
import os
import sys
from datetime import datetime, timezone

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import commute
import config
import dashboard
import parsers
import run


@pytest.fixture(autouse=True)
def _no_real_google_calls(monkeypatch):
    """A real key may sit in output/: tests must never spend it."""
    monkeypatch.setattr(commute, "_google_key", lambda: None)


def _page(payload: dict) -> str:
    return f'<html><script id="__NEXT_DATA__" type="application/json">{json.dumps(payload)}</script></html>'


# ── config ────────────────────────────────────────────────────────────────────

def test_rent_url_island_wide_has_no_zone_filter():
    url = config.build_url(2, listing_type="rent", property_type_group="H", property_type_codes=[],
                           max_price=4500, bedrooms=[3, 4, 5], bathrooms=[3, 4, 5],
                           min_build_year=None, island_wide=True)
    assert url.startswith("https://www.propertyguru.com.sg/property-for-rent?page=2&")
    assert "zoneIds" not in url and "propertyTypeGroup=H" in url
    assert "maxPrice=4500" in url and "bathrooms=3&bathrooms=4&bathrooms=5" in url


def test_sale_url_keeps_original_zone_behaviour():
    url = config.build_url(1)
    assert url.startswith("https://www.propertyguru.com.sg/property-for-sale?") and "zoneIds=40001" in url


def test_type_codes_only_sent_to_their_own_group():
    codes = ["CONDO", "4A"]
    assert "propertyTypeCode=4A" not in config.build_query(property_type_group="N", property_type_codes=codes)
    assert "propertyTypeCode=CONDO" not in config.build_query(property_type_group="H", property_type_codes=codes)


def test_run_tag_distinguishes_rent_and_groups():
    tag = config.run_tag(listing_type="rent", property_type_groups=["N", "H"], property_type_codes=[],
                         max_price=4500, min_build_year=None, island_wide=True)
    assert tag.startswith("rent_NH_sg_price0-4500")
    assert config.run_tag() != tag


# ── parsers ───────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("text,expected", [
    ("1.43 km (17 min) from CR13 Bright Hill MRT", ("Bright Hill MRT", 1430, 17)),
    ("580 m (7 min) from BP8 Pending LRT", ("Pending LRT", 580, 7)),
    ("", (None, None, None)),
    (None, (None, None, None)),
])
def test_parse_mrt(text, expected):
    assert parsers.parse_mrt(text) == expected


def test_parse_page_uses_site_page_count():
    listing = {"id": 1, "localizedTitle": "A", "price": {"value": 5000},
               "mrt": {"nearbyText": "420 m (5 min) from TE3 Woodlands South MRT"},
               "property": {"typeGroup": "N"}, "thumbnail": "https://x/y.jpg"}
    html = _page({"props": {"pageProps": {"pageData": {"resultCount": 423, "data": {
        "listingsData": [{"listingData": listing}, {"metadata": {}}],
        "paginationData": {"totalPages": 22}}}}}})
    count, rows, pages = parsers.parse_page_full(html, 1)
    assert (count, pages, len(rows)) == (423, 22, 1)   # 423/25 would have said 17 pages
    assert rows[0]["mrt_walk_min"] == 5 and rows[0]["property_group"] == "N"
    assert parsers.parse_page(html, 1) == (count, rows)


def test_parse_detail():
    html = _page({"props": {"pageProps": {"pageData": {"data": {
        "listingData": {"listingId": "24766548", "postcode": "670135", "hdbTypeCode": "EM", "developer": "HDB"},
        "listingLocationData": {"data": {"center": {"lat": 1.374, "lng": 103.768}, "nearestMRTs": [
            {"name": "BP8 Pending LRT Station", "distance": {"value": 580}, "duration": {"value": 420}}],
            "schools": [{"name": "Bukit Panjang Primary School", "distanceLabel": "40 m"}]}},
        "detailsData": {"metatable": {"items": [{"value": "Unfurnished"}, {"value": "2 years lease"},
                                                {"value": "Low floor level"}, {"value": "99-year lease"},
                                                {"value": "TOP in 1988"}]}},
        "descriptionBlockData": {"subtitle": "Near market", "description": "Line one<br />Line &amp; two"},
        "contactAgentData": {"contactAgentCard": {"agentInfoProps": {
            "agent": {"mobile": "+6590000000", "name": "Test Agent", "description": "<div>CEA: R000000A / L0000000A</div>"},
            "rating": {"hasReview": True, "score": "5.0", "totalRating": 4}}, "agency": {"name": "ORANGETEE"}}},
        "amenitiesData": {"data": [{"text": "Balcony"}]},
        "mediaGalleryData": {"media": {"images": {"items": [{"src": "https://x/1.jpg"}]},
                                       "floorPlans": {"items": [{"src": "https://x/plan.jpg"}]}}},
    }}}}})
    d = parsers.parse_detail(html)
    assert (d["listing_id"], d["lat"], d["lon"], d["postcode"]) == (24766548, 1.374, 103.768, "670135")
    assert d["furnishing"] == "Unfurnished" and d["floor_level"] == "Low floor level"
    assert d["lease_term"] == "2 years lease"          # not the 99-year tenure line
    assert d["description"] == "Line one\nLine & two"
    assert d["agent_phone"] == "+6590000000" and d["agent_rating"] == "5.0 (4 reviews)"
    assert (d["agent_name"], d["agency_name"], d["agent_license"]) == ("Test Agent", "ORANGETEE", "R000000A / L0000000A")
    assert d["floor_plans"] == ["https://x/plan.jpg"] and d["v"] == parsers.DETAIL_VERSION
    assert d["nearby_mrts"] == [{"name": "BP8 Pending LRT", "m": 580, "min": 7, "future": False}]
    assert d["amenities"] == ["Balcony"] and d["facilities"] == [] and d["photos"] == ["https://x/1.jpg"]


def test_parse_detail_rejects_non_listing_page():
    with pytest.raises(KeyError):
        parsers.parse_detail(_page({"props": {"pageProps": {"pageData": {"data": {}}}}}))


# ── run: strict post-filter ───────────────────────────────────────────────────

def test_matches_drops_promoted_rows_outside_the_filters():
    f = {"min_price": None, "max_price": 4500, "bedrooms": [3, 4, 5], "bathrooms": [3, 4, 5]}
    assert run._matches({"price_sgd": 4500, "bedrooms": 3, "bathrooms": 3}, f)
    assert not run._matches({"price_sgd": 4000, "bedrooms": 3, "bathrooms": 2}, f)
    assert not run._matches({"price_sgd": 4600, "bedrooms": 4, "bathrooms": 3}, f)
    assert run._matches({"price_sgd": None, "bedrooms": None, "bathrooms": None}, f)  # unknown is kept


# ── commute ───────────────────────────────────────────────────────────────────

def _fake_geocoder(monkeypatch, answers: dict):
    monkeypatch.setattr(commute, "_geocode", lambda q: answers.get(q, []))


def test_locate_prefers_exact_listing_coordinates(monkeypatch):
    _fake_geocoder(monkeypatch, {})
    assert commute.locate({"lat": 1.3, "lon": 103.8, "title": "X"}) == (1.3, 103.8, "listing")


def test_locate_rejects_wrong_block_and_similar_name_then_uses_mrt(monkeypatch):
    _fake_geocoder(monkeypatch, {
        # geocoder answers with the neighbouring block and a different condo
        "543 Serangoon North Avenue 3": [{"lat": 1.0, "lon": 103.0, "name": "542B Serangoon North Avenue 3",
                                          "type": "ADDRESS", "street": "Serangoon North Avenue 3", "houseNumber": "542B"}],
        "Double Bay Residences": [{"lat": 2.0, "lon": 104.0, "name": "Q bay Residences", "type": "PLACE",
                                   "street": None, "houseNumber": None}],
        "Simei MRT": [{"lat": 1.343, "lon": 103.953, "name": "Simei", "type": "STOP", "street": None, "houseNumber": None}],
    })
    row = {"full_address": "543 Serangoon North Avenue 3, Hougang", "title": "Double Bay Residences",
           "mrt_station": "Simei MRT"}
    assert commute.locate(row) == (1.343, 103.953, "mrt")


def test_locate_accepts_matching_address(monkeypatch):
    _fake_geocoder(monkeypatch, {"8 Old Upper Thomson Road": [
        {"lat": 1.3696, "lon": 103.8278, "name": "8,10,12 Old Upper Thomson Road", "type": "ADDRESS",
         "street": "Old Upper Thomson Road", "houseNumber": "8,10,12"}]})
    row = {"full_address": "8 Old Upper Thomson Road, Ang Mo Kio", "title": "Adana @ Thomson"}
    assert commute.locate(row) == (1.3696, 103.8278, "address")


def test_commute_day_is_the_next_weekday_in_singapore_time():
    friday_night = datetime(2026, 11, 27, 15, 0, tzinfo=timezone.utc)   # Fri 23:00 SGT
    assert commute.weekday_utc("09:00", friday_night) == "2026-11-30T01:00:00Z"  # Monday 09:00 SGT


def test_parse_place_latlon():
    assert commute.parse_place(" 1.2840, 103.8514 ") == (1.2840, 103.8514)


def test_enrich_survives_a_dead_routing_service(monkeypatch):
    def offline(*a, **k):
        raise OSError("network down")
    monkeypatch.setattr(commute, "_get", offline)
    monkeypatch.setattr(commute, "_route_cache", commute._Cache("test_missing_cache.json"))
    monkeypatch.setattr(commute._Cache, "save", lambda self: None)
    rows = [{"listing_id": 1, "lat": 1.37, "lon": 103.77, "title": "A"}]
    commute.enrich(rows, {"Office": "1.2840,103.8514"})
    assert rows[0]["commute"] == {} and rows[0]["commute_total_min"] is None


def test_summarise_itinerary():
    it = {"duration": 2940, "transfers": 1, "startTime": "2026-11-30T00:05:00Z", "endTime": "2026-11-30T00:54:00Z", "legs": [
        {"mode": "WALK", "duration": 480, "from": {"name": "START"}, "to": {"name": "X"}},
        {"mode": "SUBWAY", "routeShortName": "NS", "duration": 1500, "from": {"name": "BISHAN"}, "to": {"name": "ORCHARD"}},
        {"mode": "WALK", "duration": 90, "from": {"name": "ORCHARD"}, "to": {"name": "ORCHARD"}},   # platform change
    ]}
    s = commute._summarise(it)
    assert (s["min"], s["transfers"], s["walk_min"], s["depart"], s["arrive"]) == (49, 1, 8, "08:05", "08:54")
    assert commute.legs_text(s) == "Walk 8m > NS Bishan→Orchard 25m"


# ── dashboard: request validation ─────────────────────────────────────────────

def test_build_command_from_dashboard_request():
    cmd = dashboard.build_command({"listing_type": "rent", "groups": ["N", "H"], "min_beds": 3, "min_baths": "3",
                                   "min_price": "", "max_price": 4500, "arrive_by": "09:00",
                                   "offices": [{"name": "Work", "address": "1 Raffles Place"}, {"name": "", "address": ""}]})
    joined = " ".join(cmd[2:])
    assert "--listing-type rent --property-group N H --property-types --min-price  --max-price 4500" in joined
    assert "--bedrooms 3 4 5 --bathrooms 3 4 5" in joined and "--island-wide" in joined
    assert cmd[-2:] == ["--office", "Work=1 Raffles Place"]


@pytest.mark.parametrize("bad", [
    {"listing_type": "lease"}, {"groups": ["X"]}, {"arrive_by": "9am"}, {"min_beds": 9}, {"max_price": "abc"},
    {"offices": [{"name": "a=b", "address": "x"}]},
])
def test_build_command_rejects_bad_input(bad):
    with pytest.raises(ValueError):
        dashboard.build_command({"min_beds": 3, "min_baths": 3, **bad})


def test_build_command_without_offices_skips_commute():
    assert "--no-commute" in dashboard.build_command({"min_beds": 3, "min_baths": 3, "offices": []})


def test_route_nudges_an_unroutable_pin_and_never_caches_failure(monkeypatch):
    monkeypatch.setattr(commute, "_route_cache", commute._Cache("test_missing_cache.json"))
    calls = []

    def fake_get(path, **params):
        calls.append(params["fromPlace"])
        if len(calls) < 3:   # the pin itself and the first nudge find nothing
            return {"itineraries": [], "direct": []}
        return {"itineraries": [
            {"duration": 1800, "transfers": 0, "startTime": "2026-11-30T00:10:00Z", "endTime": "2026-11-30T00:40:00Z", "legs": []},
            {"duration": 1500, "transfers": 1, "startTime": "2026-11-30T00:30:00Z", "endTime": "2026-11-30T00:55:00Z", "legs": []}]}

    monkeypatch.setattr(commute, "_get", fake_get)
    best = commute.route((1.424, 103.848), (1.2840, 103.8514))
    assert (best["depart"], best["arrive"], best["min"]) == ("08:30", "08:55", 25)   # the latest leave time wins
    assert len(calls) == 3 and calls[0] == "1.424,103.848"

    monkeypatch.setattr(commute, "_get", lambda path, **p: {"itineraries": []})
    assert commute.route((1.5, 103.9), (1.2840, 103.8514)) is None
    assert not commute._route_cache.get(commute._key((1.5, 103.9), (1.2840, 103.8514), "09:00"))


def test_enrich_adds_leave_time_and_car_distance(monkeypatch):
    monkeypatch.setattr(commute, "_route_cache", commute._Cache("test_missing_cache.json"))
    monkeypatch.setattr(commute._Cache, "save", lambda self: None)

    def fake_get(path, **p):
        if path == "one-to-many":          # driving distance, bulk
            return [{"duration": 600, "distance": 10388.8}]
        if path.endswith("intermodal"):    # transit estimate, bulk
            return {"transit_durations": [[{"duration": 3000, "transfers": 1}]]}
        return {"itineraries": [{"duration": 2640, "transfers": 2, "startTime": "2026-11-30T00:14:00Z",
                                 "endTime": "2026-11-30T00:58:00Z", "legs": []}]}

    monkeypatch.setattr(commute, "_get", fake_get)
    rows = [{"listing_id": 1, "lat": 1.3172, "lon": 103.9105, "title": "A"}]
    commute.enrich(rows, {"Office": "1.2840,103.8514"}, "09:00")
    c = rows[0]["commute"]["Office"]
    assert (c["depart"], c["arrive"], c["min"], c["car_km"]) == ("08:14", "08:58", 44, 10.4)
    assert "estimate" not in c and rows[0]["commute_total_min"] == 44


def test_google_route_is_summarised_door_to_door():
    step = lambda secs: {"travelMode": "WALK", "staticDuration": f"{secs}s"}
    ride = lambda line, kind, a, t1, b, t2: {"travelMode": "TRANSIT", "staticDuration": "1s", "transitDetails": {
        "transitLine": {"nameShort": line, "vehicle": {"type": kind}},
        "stopDetails": {"departureStop": {"name": a}, "departureTime": t1, "arrivalStop": {"name": b}, "arrivalTime": t2}}}
    rt = {"duration": "3146s", "legs": [{"steps": [
        step(300), step(180),                                                       # 8 min walk to the station
        ride("EW", "SUBWAY", "Tanah Merah", "2026-12-01T00:13:00Z", "City Hall", "2026-12-01T00:35:00Z"),
        step(120),                                                                  # platform change: not a leg
        ride("NS", "SUBWAY", "City Hall", "2026-12-01T00:41:00Z", "Orchard", "2026-12-01T00:52:00Z"),
        step(420)]}]}                                                               # 7 min walk to the office
    s = commute._summarise_google(rt, "2026-12-01T01:00:00Z")
    assert (s["depart"], s["arrive"], s["min"], s["transfers"], s["walk_min"]) == ("08:05", "08:59", 54, 1, 15)
    assert commute.legs_text(s) == "Walk 8m > EW Tanah Merah→City Hall 22m > NS City Hall→Orchard 11m > Walk 7m"
    assert s["source"] == "google"


def test_route_prefers_google_and_falls_back_when_it_refuses(monkeypatch):
    import urllib.error
    monkeypatch.setattr(commute, "_route_cache", commute._Cache("test_missing_cache.json"))
    monkeypatch.setattr(commute, "_google_down", False)
    monkeypatch.setattr(commute, "_google_key", lambda: None if commute._google_down else "test-key")
    monkeypatch.setattr(commute, "_get", lambda path, **p: {"itineraries": [
        {"duration": 1800, "transfers": 0, "startTime": "2026-11-30T00:20:00Z", "endTime": "2026-11-30T00:50:00Z", "legs": []}]})
    monkeypatch.setattr(commute, "_google_route", lambda o, d, a, k: {"min": 40, "depart": "08:15", "source": "google"})
    a, office = (1.33, 103.94), (1.2840, 103.8514)
    assert commute.route(a, office)["source"] == "google"
    assert commute.cached_route(a, office, "09:00")["min"] == 40

    def refused(o, d, arr, k):
        raise urllib.error.HTTPError("u", 403, "API not enabled", None, None)
    monkeypatch.setattr(commute, "_google_route", refused)
    b = (1.35, 103.95)
    assert commute.route(b, office)["min"] == 30          # Transitous answered instead
    assert commute._google_down                            # and Google is not asked again this run


def test_history_reports_new_gone_back_and_price_changes():
    import run
    row = lambda i, price: {"listing_id": i, "title": f"Home {i}", "price_sgd": price, "bedrooms": 3, "lat": 1.3, "lon": 103.8}
    seen = {}
    assert run.update_history(seen, [row(1, 4000), row(2, 5000)], 100) == []  # first scrape is the baseline
    events = run.update_history(seen, [row(1, 3800), row(3, 4500)], 200)
    assert sorted((e["type"], e["id"]) for e in events) == [("gone", "2"), ("new", "3"), ("price", "1")]
    assert next(e for e in events if e["type"] == "price")["was"] == 4000
    assert seen["2"]["gone_at"] == 200 and seen["2"]["title"] == "Home 2"  # details survive the listing
    assert (seen["2"]["price_sgd"], seen["2"]["lat"], seen["2"]["lon"]) == (5000, 1.3, 103.8)  # its last price and place too
    assert seen["3"]["first_seen"] == 200 and seen["1"]["first_seen"] == 0
    assert run.update_history(seen, [row(1, 3800), row(3, 4500)], 300) == []  # still gone: reported once
    events = run.update_history(seen, [row(1, 3800), row(2, 5000), row(3, 4500)], 400)
    assert [(e["type"], e["id"]) for e in events] == [("back", "2")] and "gone_at" not in seen["2"]


def test_daily_scrape_is_due_once_after_its_time():
    import time
    import dashboard
    at = lambda hhmm: time.mktime(time.strptime("2026-11-30 " + hhmm, "%Y-%m-%d %H:%M"))
    assert not dashboard.daily_due("09:00", at("01:00"), at("08:59"))
    assert dashboard.daily_due("09:00", at("01:00"), at("09:00"))
    assert dashboard.daily_due("09:00", at("01:00"), at("14:30"))      # Mac was asleep at 9: catch up
    assert not dashboard.daily_due("09:00", at("09:00"), at("09:05"))  # already ran today
    assert not dashboard.daily_due("", 0, at("09:00"))


def test_nearby_measures_to_the_edge_of_big_parks_only(monkeypatch):
    import nearby
    square = lambda lat, lon, d: [{"lat": lat + a, "lon": lon + b} for a, b in ((0, 0), (0, d), (d, d), (d, 0), (0, 0))]
    places = nearby.parse([
        {"type": "node", "lat": 1.3400, "lon": 103.9000, "tags": {"shop": "supermarket", "name": "FairPrice"}},
        {"type": "way", "center": {"lat": 1.3000, "lon": 103.9000}, "tags": {"shop": "supermarket", "name": "FairPrice Xtra"}},
        {"type": "way", "tags": {"leisure": "park", "name": "Pocket Park"}, "geometry": square(1.3001, 103.9001, 0.0005)},
        {"type": "way", "tags": {"natural": "water", "water": "reservoir", "name": "Big Reservoir"},
         "geometry": square(1.3100, 103.9000, 0.01)},
        {"type": "way", "tags": {"natural": "water", "water": "river", "name": "Long River"},
         "geometry": square(1.3002, 103.9002, 0.01)},
        {"type": "way", "tags": {"leisure": "park", "name": "Palace Grounds", "access": "private"},
         "geometry": square(1.3002, 103.9002, 0.01)},
    ])
    assert [n for n, _ in places["parks"]] == ["Big Reservoir"]  # too small, a river and private are left out
    monkeypatch.setattr(nearby, "_places", lambda: places)
    rows = [{"lat": 1.3000, "lon": 103.9050}, {"title": "not located"}]
    nearby.annotate(rows)
    assert rows[0]["fairprice_name"] == "FairPrice Xtra" and 540 <= rows[0]["fairprice_m"] <= 570
    # 0.01 degrees south of the reservoir's edge (not of its centre), halfway along a 1.1 km side
    assert rows[0]["park_name"] == "Big Reservoir" and 1090 <= rows[0]["park_m"] <= 1120
    assert "park_m" not in rows[1]



def test_parse_condo_sums_units_over_every_block():
    html = '<link rel="canonical" href="https://www.propertyguru.com.sg/project/cavendish-park-238">' + _page(
        {"props": {"pageProps": {"pageData": {"data": {
            "projectData": {"projectId": 238, "projectName": "Cavendish Park", "propertyType": "Condominium"},
            "projectDetailsData": {"items": [{"value": "Developed by First Capital\xa0Corporation"},
                                             {"value": "Completion in 1996"}, {"value": "82 total units"}]},
            "buildingDetailsData": {"items": [{"totalFloors": 14, "totalUnits": 82}, {"totalFloors": "16", "totalUnits": "90"},
                                              {"totalFloors": 14, "totalUnits": 82}]},
            "facilitiesData": {"items": [{"value": "Swimming pool"}, {"value": "Wading pool"}, {"value": "Pool Deck"},
                                         {"value": "Tennis courts"}]},
            "customerReviewsData": {"overallRating": 4.3333, "totalItems": 6}}}}}})
    c = parsers.parse_condo(html)
    assert (c["project_id"], c["units"], c["blocks"], c["floors"]) == (238, 254, 3, 16)  # not the headline 82
    assert c["pools"] == ["Swimming pool", "Wading pool"] and len(c["facilities"]) == 4
    assert (c["developer"], c["completion"], c["rating"], c["reviews"]) == ("First Capital Corporation", "1996", 4.3, 6)
    assert c["url"].endswith("/project/cavendish-park-238")
    with pytest.raises(KeyError):
        parsers.parse_condo(_page({"props": {"pageProps": {"pageData": {"data": {"listingData": {}}}}}}))


@pytest.mark.parametrize("blocks, units, n_blocks", [
    ([("N/A", 1232), ("N/A", "N/A"), (11, 176), (11, 176), (11, 176), (11, 176), (11, 176), (11, 176), (11, 176)], 1232, 8),
    ([(13, 72), (14, 82), (16, 95), (15, 88), ("N/A", 944)], 944, 4),         # total row a little off the blocks' sum
    ([(14, 696), ("N/A", "N/A"), (15, 58), (14, 56), (15, 174)], 696, 5),     # total sits on a real block
    ([("N/A", "N/A"), ("N/A", "N/A"), (15, 561)], 561, 3),                    # only one block carries a number
    ([(20, 150), (20, 150)], 300, 2),                                         # two equal towers are not a total row
])
def test_parse_condo_does_not_double_count_a_whole_project_row(blocks, units, n_blocks):
    c = parsers.parse_condo(_page({"props": {"pageProps": {"pageData": {"data": {
        "projectData": {"projectId": 1}, "buildingDetailsData": {"items": [
            {"totalFloors": f, "totalUnits": u} for f, u in blocks]}}}}}}))
    assert (c["units"], c["blocks"]) == (units, n_blocks)


def test_search_rows_carry_the_condo_id():
    assert parsers.extract_listing({"id": 1, "property": {"typeGroup": "N", "id": 25844}}, 1)["project_id"] == 25844


def test_missing_build_year_comes_from_top_date_then_condo():
    import run
    rows = [{"build_year": 2015, "project_id": 7}, {"top": "TOP in Jul 2012", "project_id": 7},
            {"build_year": None, "project_id": 7}, {"project_id": 0}]
    run.fill_build_year(rows, {7: {"completion": "1996"}})
    assert [r["build_year"] for r in rows] == [2015, 2012, 1996, None]


# ── dashboard: pages ──────────────────────────────────────────────────────────

def test_dashboard_serves_map_page_with_browser_key(tmp_path, monkeypatch):
    import threading
    import urllib.request
    from http.server import ThreadingHTTPServer

    monkeypatch.setattr(dashboard, "_OUT", str(tmp_path))
    (tmp_path / "google_maps_key.txt").write_text("server-key\n")
    server = ThreadingHTTPServer(("127.0.0.1", 0), dashboard.Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    get = lambda path: urllib.request.urlopen(f"http://127.0.0.1:{server.server_port}{path}").read().decode()
    try:
        assert 'const KEY = "server-key";' in get("/map")
        (tmp_path / "google_maps_browser_key.txt").write_text("browser-key")
        assert 'const KEY = "browser-key";' in get("/map")          # the restricted key wins
        (tmp_path / "google_maps_browser_key.txt").write_text('x"; alert(1); "')
        assert 'const KEY = "server-key";' in get("/map")           # a key that could break out of the page is ignored
        assert "function filtered()" in get("/shared.js")
        assert '<script src="/shared.js">' in get("/") and "function filtered()" not in get("/")
    finally:
        server.shutdown()
