"""Tests that need no internet: settings, map maths, the ship feed, drawing."""
import json
import time

import pytest
from PIL import Image

import transport_fanatic as sw


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    """No test may touch the network; every download fails like a dead connection."""
    def refuse(url, timeout=25):
        raise OSError("offline in tests")
    monkeypatch.setattr(sw, "download", refuse)
    monkeypatch.setattr(sw.time, "sleep", lambda seconds: None)  # no waiting between retries
    # Photo searches run on a background thread that would outlive the test (and
    # this fixture), so no test may start one by accident.
    monkeypatch.setattr(sw, "queue_photo_search", lambda key, ship, mmsi: None)
    sw._photos.clear()
    sw.use_settings(sw.clean_settings({"latitude": 34.7, "longitude": 33.5}))
    yield


# ----------------------------------------------------------------- settings

def test_defaults_are_already_clean():
    assert sw.clean_settings({}) == sw.DEFAULTS


def test_settings_are_pulled_into_range():
    s = sw.clean_settings({"radius_km": 99999, "ship_update_seconds": "0",
                           "plane_update_seconds": "2.6", "charts": "NOAA",
                           "map_style": "nonsense", "planes": "no",
                           "latitude": "51.9", "longitude": "4.1", "screen_size": "800 x 600"})
    assert s["radius_km"] == 500
    assert s["ship_update_seconds"] == 5
    assert s["plane_update_seconds"] == 3
    assert s["charts"] == "noaa"
    assert s["map_style"] == "topo"
    assert s["planes"] is False
    assert (s["latitude"], s["longitude"]) == (51.9, 4.1)
    assert s["screen_size"] == "800x600"


def test_bad_values_fall_back_to_defaults():
    s = sw.clean_settings({"radius_km": "wide", "latitude": 123, "longitude": 4,
                           "screen_size": "huge"})
    assert s["radius_km"] == sw.DEFAULTS["radius_km"]
    assert s["latitude"] is None and s["longitude"] is None
    assert s["screen_size"] == "auto"
    assert not sw.has_place(s)


def test_save_and_load_round_trip():
    s = sw.clean_settings({"place": "Limassol", "latitude": 34.67, "longitude": 33.04,
                           "radius_km": 25, "api_key": "abc"})
    sw.save_settings(s)
    assert sw.load_settings() == s
    assert json.loads(sw.SETTINGS_FILE.read_text("utf-8"))["place"] == "Limassol"


def test_key_can_come_from_the_environment(monkeypatch):
    sw.save_settings(sw.clean_settings({}))
    monkeypatch.setenv("AISSTREAM_API_KEY", "from-env")
    assert sw.load_settings()["api_key"] == "from-env"


def test_editing_settings_never_writes_an_environment_key_to_disk(monkeypatch):
    sw.save_settings(sw.clean_settings({}))
    monkeypatch.setenv("AISSTREAM_API_KEY", "from-env")
    assert sw.load_settings(use_env=False)["api_key"] == ""


def test_a_null_in_the_settings_file_is_not_the_word_none():
    s = sw.clean_settings({"api_key": None, "place": None})
    assert s["api_key"] == "" and s["place"] == ""


def test_positions_keep_their_digits_when_shown():
    assert sw.shown(139.69171) == "139.69171"
    assert sw.shown(34.7) == "34.7"
    assert sw.shown(40.0) == "40"
    assert sw.shown(None) == "" and sw.shown(60) == "60"
    assert float(sw.shown(-74.02345)) == -74.02345


def test_new_settings_replace_the_old_in_one_step():
    before = sw.CFG
    sw.use_settings(sw.clean_settings({"radius_km": 12}))
    assert sw.CFG is not before and sw.CFG["radius_km"] == 12 and before["radius_km"] != 12


def test_coordinates_typed_as_a_place_need_no_lookup():
    assert sw.find_places("34.7, 33.5") == [{"name": "34.7000, 33.5000", "lat": 34.7, "lon": 33.5}]
    assert sw.find_places("   ") == []


# ---------------------------------------------------------------- the view

@pytest.mark.parametrize("size", [(1920, 1080), (1080, 1920), (3440, 1440)])
def test_radius_reaches_the_nearest_screen_edge(size):
    lat, lon, radius = 51.95, 4.05, 30
    view = sw.View(sw.area_around(lat, lon, radius), *size)
    x, y = view.to_pixel(lat, lon)
    assert x == pytest.approx(size[0] / 2, abs=0.5)
    assert y == pytest.approx(size[1] / 2, abs=0.5)
    south, west, north, east = view.bounds()
    half_height_km = (north - south) / 2 * 111.32
    half_width_km = (east - west) / 2 * 111.32 * sw.math.cos(sw.math.radians(lat))
    assert min(half_height_km, half_width_km) == pytest.approx(radius, rel=0.02)
    assert max(half_height_km, half_width_km) >= radius


def test_view_follows_the_settings():
    sw.use_settings(sw.clean_settings({"latitude": 1.22, "longitude": 103.85,
                                       "radius_km": 20, "screen_size": "1280x720"}))
    view = sw.make_view()
    assert (view.width, view.height) == (1280, 720)
    south, west, north, east = view.bounds()
    assert south < 1.22 < north and west < 103.85 < east


# -------------------------------------------------------------- the ships

def position(mmsi, lat, lon, name="TEST SHIP"):
    return json.dumps({"MessageType": "PositionReport",
                       "MetaData": {"MMSI": mmsi, "ShipName": name},
                       "Message": {"PositionReport": {
                           "Latitude": lat, "Longitude": lon, "Sog": 12.3, "Cog": 90.0,
                           "TrueHeading": 91, "NavigationalStatus": 0}}})


def static(mmsi, ship_type):
    return json.dumps({"MessageType": "ShipStaticData", "MetaData": {"MMSI": mmsi},
                       "Message": {"ShipStaticData": {
                           "Type": ship_type, "Name": "TEST SHIP", "ImoNumber": 9321483,
                           "Dimension": {"A": 200, "B": 100, "C": 20, "D": 20},
                           "MaximumStaticDraught": 11.5, "Destination": "CYLMS",
                           "CallSign": "5BXY2", "Eta": {"Month": 12, "Day": 3, "Hour": 6,
                                                        "Minute": 30}}}})


def test_feed_messages_build_up_a_ship():
    ships, known = {}, {}
    assert sw.handle_message(position(209123456, 34.6, 33.4), ships, known)
    assert sw.handle_message(static(209123456, 80), ships, known)
    ship = ships[209123456]
    assert ship["name"] == "TEST SHIP" and ship["length"] == 300 and ship["beam"] == 40
    assert sw.category_of(ship["type"]) == "tanker"
    assert ship["sog"] == 12.3 and ship["course"] == 90.0
    assert not sw.handle_message(json.dumps({"error": "bad key"}), ships, known)


def test_trail_length_follows_the_setting():
    sw.use_settings(sw.clean_settings({"latitude": 34.7, "longitude": 33.5, "trail_points": 3}))
    ships, known = {}, {}
    for step in range(10):
        sw.handle_message(position(209123456, 34.6 + step / 100, 33.4), ships, known)
    assert len(ships[209123456]["trail"]) == 3
    sw.use_settings(sw.clean_settings({"latitude": 34.7, "longitude": 33.5, "trail_points": 0}))
    sw.handle_message(position(209123456, 34.9, 33.4), ships, known)
    assert ships[209123456]["trail"] == []


def test_destination_codes_become_port_names():
    sw.PORTS["CYLMS"] = "Limassol"
    assert sw.destination_name("EGPSD>CY LMS") == "Limassol, Cyprus"
    assert sw.destination_name("") == ""


# ---------------------------------------------------------------- drawing

def test_wallpaper_draws_ships_and_planes_offline():
    sw.use_settings(sw.clean_settings({"latitude": 34.7, "longitude": 33.5,
                                       "radius_km": 40, "api_key": "x"}))
    view = sw.View(sw.area_around(34.7, 33.5, 40), 1280, 720)
    ships, known = {}, {}
    for number, kind in enumerate((80, 70, 60, 30)):
        mmsi = 209000001 + number
        sw.handle_message(position(mmsi, 34.6 + number / 20, 33.3 + number / 10, f"SHIP {number}"),
                          ships, known)
        sw.handle_message(static(mmsi, kind), ships, known)
    planes = [{"call": "CYP312", "type": "A320", "lat": 34.8, "lon": 33.6, "track": 45,
               "speed": 420}]
    basemap = Image.new("RGB", (1280, 720), sw.NAVY)
    image = sw.draw_wallpaper(basemap, view, ships, "testing", planes, ["map © test"])
    assert image.size == (1280, 720) and image.mode == "RGB"
    assert image.getbbox() is not None
    assert len(image.getcolors(maxcolors=1 << 24)) > 5  # something was drawn on the navy


def test_the_largest_ships_get_a_gold_outline_that_can_be_switched_off():
    view = sw.View(sw.area_around(34.7, 33.5, 40), 1280, 720)
    ships, known = {}, {}
    for number in range(4):
        mmsi = 209000001 + number
        sw.handle_message(position(mmsi, 34.6 + number / 20, 33.3 + number / 10, f"SHIP {number}"),
                          ships, known)
        sw.handle_message(static(mmsi, 70), ships, known)
    basemap = Image.new("RGB", (1280, 720), sw.NAVY)

    def gold_pixels(on, listed=5):
        sw.use_settings(sw.clean_settings({"latitude": 34.7, "longitude": 33.5, "api_key": "x",
                                           "highlight_biggest": on, "biggest_list": listed}))
        image = sw.draw_wallpaper(basemap, view, ships, "", [], [])
        return sum(count for count, colour in image.getcolors(maxcolors=1 << 24)
                   if colour == sw.GOLD)
    assert gold_pixels(True) > 100
    assert gold_pixels(False) == 0
    assert gold_pixels(True, listed=0) == 0  # no list, nothing to pick out


def test_a_length_that_cannot_be_true_is_ignored():
    assert sw.true_length({"length": 400, "beam": 61}) == 400
    assert sw.true_length({"length": 468, "beam": 9}) == 0    # a barge set up wrongly
    assert sw.true_length({"length": 193, "beam": 11}) == 193  # a real coupled river convoy
    assert sw.true_length({"length": 120}) == 120
    assert sw.true_length({}) == 0


def test_a_busy_place_shows_only_the_largest_ships():
    def fleet(coloured, dots):
        ships = [(n, {"length": 50 + n, "beam": 20}, 0, 0, "cargo") for n in range(coloured)]
        return ships + [(1000 + n, {}, 0, 0, None) for n in range(dots)]

    sw.use_settings(sw.clean_settings({"latitude": 34.7, "longitude": 33.5}))
    quiet = fleet(sw.BUSY, 30)
    assert sw.ships_to_show(quiet) == quiet                     # not busy: everything
    shown = sw.ships_to_show(fleet(sw.BUSY + 60, 30))
    assert len(shown) == 10 and all(v[4] for v in shown)        # busy: the ten largest
    assert min(v[1]["length"] for v in shown) == 50 + sw.BUSY + 60 - 10
    sw.use_settings(sw.clean_settings({"latitude": 34.7, "longitude": 33.5,
                                       "ships_when_busy": 0}))
    assert len(sw.ships_to_show(fleet(sw.BUSY + 60, 30))) == sw.BUSY + 90  # switched off
    sw.use_settings(sw.clean_settings({"latitude": 34.7, "longitude": 33.5,
                                       "ships_when_busy": 3, "biggest_list": 5}))
    assert len(sw.ships_to_show(fleet(sw.BUSY + 60, 0))) == 5   # never fewer than the list holds


def test_text_is_the_same_real_size_when_the_screen_diagonal_is_given():
    def scale(size, inches=0):
        sw.use_settings(sw.clean_settings({"latitude": 34.7, "longitude": 33.5,
                                           "screen_size": size, "screen_inches": inches}))
        return sw.ui_scale(sw.make_view())
    assert scale("1920x1080") == 1.0 and scale("3840x2160") == 2.0  # by height when not given
    assert scale("1920x1080", 24) == pytest.approx(1.0, abs=0.02)
    assert scale("3440x1440", 34) == pytest.approx(1.19, abs=0.02)
    assert scale("1920x1080", 13.3) == pytest.approx(1.80, abs=0.03)  # small sharp laptop screen
    assert scale("1920x1080", 200) == 0.6                             # kept within reason


def test_nothing_on_the_map_runs_across_the_list_of_largest_ships():
    sw.use_settings(sw.clean_settings({"latitude": 34.7, "longitude": 33.5, "api_key": "x",
                                       "ship_photos": False}))
    view = sw.View(sw.area_around(34.7, 33.5, 40), 1280, 720)
    ships, known = {}, {}
    sw.handle_message(position(209000001, 34.7, 33.5, "BIG ONE"), ships, known)
    sw.handle_message(static(209000001, 70), ships, known)
    # a second ship sitting right under the list, with a trail running across it
    south, west, north, east = view.bounds()
    # (it ends in the list's right-hand margin, where the list itself draws nothing)
    for step in range(6):
        sw.handle_message(position(209000002, south + (north - south) * 0.10,
                                   east - (east - west) * (0.3094 - step * 0.06), "UNDER"),
                          ships, known)
    sw.handle_message(static(209000002, 80), ships, known)
    navy = Image.new("RGB", (1280, 720), sw.NAVY)
    x, y = (round(v) for v in view.to_pixel(ships[209000002]["lat"], ships[209000002]["lon"]))
    sw.use_settings(dict(sw.CFG, biggest_list=0))  # without the list the marker is there ...
    assert sw.draw_wallpaper(navy, view, ships, "", [], []).getpixel((x, y)) == \
        sw.CATEGORIES["tanker"]["colour"]
    sw.use_settings(dict(sw.CFG, biggest_list=5))  # ... with it, only the list's dark background
    assert max(sw.draw_wallpaper(navy, view, ships, "", [], []).getpixel((x, y))) < 60


def test_every_map_style_on_offer_is_known():
    assert set(sw.CHOICES["map_style"]) == set(sw.MAPS)
    for style in sw.MAPS.values():
        assert "{z}" in style["url"] and "{x}" in style["url"] and "{y}" in style["url"]
        assert style["credit"]


def test_a_flight_is_looked_up_for_where_it_comes_from_and_where_it_goes(monkeypatch):
    reply = {"response": {"flightroute": {
        "origin": {"country_iso_name": "CY"}, "destination": {"country_iso_name": "GB"}}}}
    monkeypatch.setattr(sw, "download", lambda url, timeout=25: sw.json.dumps(reply).encode())
    assert sw.lookup_route("CYP312") == ("cy", "gb")
    reply["response"]["flightroute"].pop("origin")
    assert sw.lookup_route("CYP312") == ("", "gb")
    monkeypatch.setattr(sw, "download", lambda url, timeout=25: b'{"response": "unknown callsign"}')
    assert sw.lookup_route("NOBODY") == ("", "")


def test_plane_labels_show_origin_flag_arrow_and_destination_flag(monkeypatch):
    flags = {"cy": (200, 30, 30), "gb": (30, 30, 200)}

    def flag(country, height):
        return Image.new("RGBA", (height * 2, height), flags[country] + (255,)) if country in flags else None
    monkeypatch.setattr(sw, "flag_image", flag)
    monkeypatch.setitem(sw.ROUTES, "CYP312", {"from": "cy", "to": "gb", "at": 0})
    monkeypatch.setitem(sw.ROUTES, "OLD1", {"to": "gb", "at": 0})  # kept by an earlier version
    sw.use_settings(sw.clean_settings({"latitude": 34.7, "longitude": 33.5, "plane_opacity": 1.0}))
    view = sw.View(sw.area_around(34.7, 33.5, 40), 640, 360)

    def label(call):
        layer = Image.new("RGBA", (640, 360), (0, 0, 0, 0))
        sw.draw_planes(layer, view, [{"call": call, "type": "A20N", "lat": 34.7, "lon": 33.5,
                                      "track": 0, "speed": 400}], 1.0)
        solid = [(x, y) for x in range(640) for y in range(170, 190)
                 if layer.getpixel((x, y))[3] == 255]
        reds = [x for x, y in solid if layer.getpixel((x, y))[:3] == flags["cy"]]
        blues = [x for x, y in solid if layer.getpixel((x, y))[:3] == flags["gb"]]
        return reds, blues
    reds, blues = label("CYP312")
    assert reds and blues and max(reds) < min(blues)  # origin on the left, destination on the right
    assert min(blues) - max(reds) >= 9                # with room for the arrow between them
    reds, blues = label("OLD1")
    assert not reds and blues                         # destination alone still shows


def test_planes_are_carried_along_their_course():
    plane = {"lat": 0.0, "lon": 0.0, "track": 90, "speed": 360}
    after = sw.moved(plane, 60)  # 360 knots for a minute = 6 nautical miles east
    assert after["lat"] == pytest.approx(0.0, abs=1e-6)
    assert after["lon"] == pytest.approx(0.1, rel=0.01)


# ------------------------------------------------------------ ship photos

def page(title, text="", categories=(), where=None, thumb="https://example.invalid/photo.jpg"):
    return {"title": title, "thumb": thumb, "text": title + " " + text,
            "categories": list(categories), "where": where}


def fake_commons(monkeypatch, answers):
    """answers: {(how, search text): [pages]}; anything else finds nothing."""
    asked = []

    def pages(how, text, limit=10):
        asked.append((how, text))
        return answers.get((how, text), [])
    monkeypatch.setattr(sw, "commons_pages", pages)
    monkeypatch.setattr(sw, "wikidata_photo", lambda imo, mmsi: None)
    monkeypatch.setattr(sw, "download", lambda url, timeout=25: b'{"query": {}}')  # no sub-categories
    return asked


CHICAGO = {"lat": 41.88, "lon": -87.62}


def test_names_are_compared_without_dots_and_case():
    assert sw.squash("H. Lee White") == sw.squash("H LEE WHITE") == "h lee white"
    assert sw.says("Lake freighter H. Lee White -a.jpg", "h lee white")
    assert not sw.says("The Sunday boat", "sun")  # whole words only
    assert sw.photo_key({"imo": 7366362}, 366938770) == "7366362"
    assert sw.photo_key({"imo": 0}, 367442380) == "m367442380"


def test_a_local_boat_is_found_by_name_when_the_photo_names_the_place(monkeypatch):
    sw.use_settings(sw.clean_settings({"place": "Chicago", "latitude": 41.88, "longitude": -87.62}))
    fake_commons(monkeypatch, {("search", '"spirit of navy pier"'): [
        page('File:Chicago in 2022 Bow of the "Spirit of Navy Pier" boat.jpg')]})
    ship = dict(CHICAGO, name="SPIRIT OF NAVY PIER", imo=0)
    assert sw.find_photo(ship, 367350360) == ("https://example.invalid/photo.jpg",
                                              "Commons, by name and place")


def test_a_namesake_somewhere_else_is_not_shown(monkeypatch):
    """There is an Emerald Lady in Chicago and another in San Francisco."""
    sw.use_settings(sw.clean_settings({"place": "Chicago", "latitude": 41.88, "longitude": -87.62}))
    for where in (None, (37.80, -122.40)):  # photo with no position, then one taken in California
        fake_commons(monkeypatch, {("search", '"emerald lady"'): [
            page("File:Emerald Lady boat ride - San Francisco, CA.jpg", where=where)]})
        assert sw.find_photo(dict(CHICAGO, name="EMERALD LADY", imo=0), 368156510) is None


def test_a_photo_taken_nearby_counts_even_if_it_does_not_name_the_place(monkeypatch):
    sw.use_settings(sw.clean_settings({"place": "", "latitude": 41.88, "longitude": -87.62}))
    fake_commons(monkeypatch, {("search", '"linnea"'): [
        page("File:June 2015 - 113.jpg", text="Tour boat Linnea on the river",
             categories=["Linnea (boat, 1990)"], where=(41.89, -87.63))]})
    assert sw.find_photo(dict(CHICAGO, name="LINNEA", imo=0), 367442380)[1] == "Commons, by name and place"


def test_a_photo_that_names_the_place_but_was_taken_far_away_is_refused(monkeypatch):
    sw.use_settings(sw.clean_settings({"place": "Chicago", "latitude": 41.88, "longitude": -87.62}))
    fake_commons(monkeypatch, {("search", '"spirit of chicago"'): [
        page("File:Spirit of Chicago boat.jpg", where=(25.77, -80.19))]})  # taken in Miami
    assert sw.find_photo(dict(CHICAGO, name="SPIRIT OF CHICAGO", imo=0), 1) is None


def test_a_photo_must_be_of_the_boat_not_merely_mention_its_name(monkeypatch):
    """A boat called Manhattan must not get any harbour view of Manhattan."""
    sw.use_settings(sw.clean_settings({"place": "New York", "latitude": 40.7, "longitude": -74.02}))
    boat = {"lat": 40.70, "lon": -74.02, "name": "MANHATTAN", "imo": 0}
    views = [page("File:Staten Island Ferry terminal.jpg", text="Lower Manhattan",
                  categories=["Andrew J. Barberi (ship, 1981)", "New York Harbor"]),
             page("File:View of Manhattan from Circle Line Sightseeing boat.jpg",
                  where=(40.70, -74.02))]
    fake_commons(monkeypatch, {("search", '"manhattan"'): views})
    assert sw.find_photo(boat, 367000001) is None
    views.append(page("File:Excursion boat.jpg", text="Manhattan at pier 83",
                      categories=["Manhattan (ship, 2006)"], where=(40.76, -74.00)))
    assert sw.find_photo(boat, 367000001)[1] == "Commons, by name and place"
    # ... and a boat named after the very place being watched cannot be told apart at all
    sw.use_settings(sw.clean_settings({"place": "Manhattan", "latitude": 40.7, "longitude": -74.02}))
    assert sw.find_photo(boat, 367000001) is None


def test_a_numbered_sister_ship_is_a_different_ship(monkeypatch):
    sw.use_settings(sw.clean_settings({"place": "Piraeus", "latitude": 37.94, "longitude": 23.63}))
    fake_commons(monkeypatch, {("search", '"blue star"'): [
        page("File:Blue Star 2 arriving in Rhodes.jpg",
             categories=["Blue Star 2 (ship, 2000) in Rhodes", "Ferries of Greece"])]})
    ship = {"lat": 37.9, "lon": 23.6, "name": "BLUE STAR", "imo": 9241786}
    assert sw.find_photo(ship, 240000001) is None


def test_a_starfish_is_not_a_ship(monkeypatch):
    sw.use_settings(sw.clean_settings({"place": "", "latitude": 34.7, "longitude": 33.5}))
    fake_commons(monkeypatch, {("search", '"sea star"'): [
        page("File:Ochre Sea Star.jpg", categories=["Alaska Maritime National Wildlife Refuge",
                                                    "Asteroidea"])]})
    assert sw.find_photo({"lat": 34.6, "lon": 33.4, "name": "SEA STAR", "imo": 9000001}, 1) is None


def test_a_number_in_a_title_is_not_an_mmsi(monkeypatch):
    sw.use_settings(sw.clean_settings({"place": "", "latitude": 34.7, "longitude": 33.5}))
    boat = {"lat": 34.6, "lon": 33.4, "name": "", "imo": 0}
    fake_commons(monkeypatch, {("search", '"367442380"'): [
        page("File:Fishing boat (367442380).jpg")]})  # a photo site's own picture number
    assert sw.find_photo(boat, 367442380) is None
    fake_commons(monkeypatch, {("search", '"367442380"'): [
        page("File:Tour boat.jpg", text="Linnea, MMSI 367442380, on the Chicago River")]})
    assert sw.find_photo(boat, 367442380)[1] == "Commons, by MMSI number"


def test_only_boat_photos_count(monkeypatch):
    sw.use_settings(sw.clean_settings({"place": "Chicago", "latitude": 41.88, "longitude": -87.62}))
    fake_commons(monkeypatch, {("search", '"linnea"'): [
        page("File:Linnea restaurant, Chicago.jpg", where=(41.89, -87.63))]})
    assert sw.find_photo(dict(CHICAGO, name="LINNEA", imo=0), 367442380) is None


def test_a_sea_going_ship_is_found_by_a_distinctive_name_in_the_title(monkeypatch):
    sw.use_settings(sw.clean_settings({"place": "Limassol", "latitude": 34.7, "longitude": 33.5}))
    found = [page("File:MSC GISELLE (37328307875).jpg", categories=["Container ships"])]
    fake_commons(monkeypatch, {("search", '"msc giselle"'): found})
    ship = {"lat": 34.6, "lon": 33.4, "name": "MSC GISELLE", "imo": 9720196}
    assert sw.find_photo(ship, 255806000)[1] == "Commons, by name in the title"
    # ... but a one-word name is never enough, and neither is a boat without an IMO number
    fake_commons(monkeypatch, {("search", '"admiral"'): [
        page("File:Admiral ship.jpg", categories=["Container ships"])]})
    assert sw.find_photo({"lat": 34.6, "lon": 33.4, "name": "ADMIRAL", "imo": 9421582}, 1) is None
    fake_commons(monkeypatch, {("search", '"msc giselle"'): found})
    assert sw.find_photo({"lat": 34.6, "lon": 33.4, "name": "MSC GISELLE", "imo": 0}, 1) is None


def test_one_category_named_after_the_ship_is_used_but_namesakes_are_a_guess(monkeypatch):
    sw.use_settings(sw.clean_settings({"place": "", "latitude": 34.7, "longitude": 33.5}))
    one = {("categories", 'intitle:"athlos"'): [page("Category:Athlos (ship, 1998)", thumb=None)],
           ("category", "Category:Athlos (ship, 1998)"): [page("File:Tanker at Paros.jpg")]}
    fake_commons(monkeypatch, one)
    assert sw.find_photo({"lat": 34.6, "lon": 33.4, "name": "ATHLOS", "imo": 0}, 248011000)[1] == "Commons, by name"
    two = dict(one)
    two[("categories", 'intitle:"athlos"')] = [page("Category:Athlos (ship, 1998)", thumb=None),
                                               page("Category:Athlos (ship, 1972)", thumb=None)]
    fake_commons(monkeypatch, two)
    assert sw.find_photo({"lat": 34.6, "lon": 33.4, "name": "ATHLOS", "imo": 0}, 248011000) is None
    # a local boat's only namesake, photographed nowhere near: not the same boat
    far = dict(one)
    far[("category", "Category:Athlos (ship, 1998)")] = [
        page("File:Tanker at Ancona.jpg", where=(43.6, 13.5)), page("File:Tanker again.jpg")]
    fake_commons(monkeypatch, far)
    assert sw.find_photo({"lat": 34.6, "lon": 33.4, "name": "ATHLOS", "imo": 0}, 248011000) is None
    assert sw.find_photo({"lat": 34.6, "lon": 33.4, "name": "ATHLOS", "imo": 9000002}, 1)[1] == "Commons, by name"


def test_the_imo_number_is_tried_first_and_wikidata_next(monkeypatch):
    sw.use_settings(sw.clean_settings({"latitude": 34.7, "longitude": 33.5}))
    asked = fake_commons(monkeypatch, {("category", "Category:IMO 9246102"): [page("File:Lirica.jpg")]})
    ship = {"lat": 34.6, "lon": 33.4, "name": "MSC LIRICA", "imo": 9246102}
    assert sw.find_photo(ship, 1) == ("https://example.invalid/photo.jpg", "Commons, by IMO number")
    assert asked == [("category", "Category:IMO 9246102")]
    monkeypatch.setattr(sw, "download", lambda url, timeout=25: b'{"query": {}}')
    fake_commons(monkeypatch, {})
    monkeypatch.setattr(sw, "wikidata_photo", lambda imo, mmsi: "https://example.invalid/wd.jpg")
    assert sw.find_photo(ship, 1) == ("https://example.invalid/wd.jpg", "Wikidata")


def test_wikidata_trusts_the_mmsi_number_only_for_boats_without_an_imo_number(monkeypatch):
    queries = []

    def answer(url, timeout=25):
        queries.append(sw.urllib.parse.unquote(url))
        return sw.json.dumps({"results": {"bindings": [{"image": {"value":
            "http://commons.wikimedia.org/wiki/Special:FilePath/Ship.jpg"}}]}}).encode()
    monkeypatch.setattr(sw, "download", answer)
    assert sw.wikidata_photo(9607629, 256516000) == \
        "https://commons.wikimedia.org/wiki/Special:FilePath/Ship.jpg?width=330"
    assert 'P458 "9607629"' in queries[-1] and "P587" not in queries[-1]
    sw.wikidata_photo(0, 367442380)
    assert 'P587 "367442380"' in queries[-1] and "P458" not in queries[-1]


def test_vesselfinder_is_asked_only_when_switched_on_and_works_without_an_imo_number(monkeypatch):
    html = (b'<img src="https://static.vesselfinder.net/ship-photo/'
            b'0-367442380-d6bee5d2caef920bc81a70e60466c6e2/1">')
    asked = []
    fake_commons(monkeypatch, {})
    monkeypatch.setattr(sw, "download", lambda url, timeout=25: asked.append(url) or html)
    boat = dict(CHICAGO, name="LINNEA", imo=0)
    sw.use_settings(sw.clean_settings({"latitude": 41.88, "longitude": -87.62}))
    assert sw.find_photo(boat, 367442380) is None and not asked
    sw.use_settings(sw.clean_settings({"latitude": 41.88, "longitude": -87.62,
                                       "use_vesselfinder": True}))
    assert sw.find_photo(boat, 367442380)[1] == "VesselFinder"
    assert asked == ["https://www.vesselfinder.com/vessels/details/367442380"]
    assert sw.vesselfinder_photos(9999999) == []  # a photo of some other ship on the page
    both = (b'<img src="https://static.vesselfinder.net/ship-photo/9366362-311000111-abc/1">'
            b'<img src="https://static.vesselfinder.net/ship-photo/7366362-366938770-4d73/1">')
    monkeypatch.setattr(sw, "download", lambda url, timeout=25: both)
    assert sw.vesselfinder_photos(7366362) == [
        "https://static.vesselfinder.net/ship-photo/7366362-366938770-4d73/1"]
    assert sw.vesselfinder_photos(366362) == []  # digits inside another ship's number


def test_switching_vesselfinder_on_gives_photo_less_ships_another_chance(monkeypatch, tmp_path):
    monkeypatch.setattr(sw, "PHOTO_DIR", tmp_path)
    monkeypatch.setattr(sw, "VESSELFINDER_PAUSED", [0.0])
    fake_commons(monkeypatch, {})
    boat = dict(CHICAGO, name="LINNEA", imo=0)
    sw.use_settings(sw.clean_settings({"latitude": 41.88, "longitude": -87.62}))
    assert sw.fetch_photo("m367442380", boat, 367442380) is False
    miss = tmp_path / "m367442380.miss2"
    assert sw.miss_stands(miss)  # nothing found: not asked again for two weeks ...
    sw.use_settings(sw.clean_settings({"latitude": 41.88, "longitude": -87.62,
                                       "use_vesselfinder": True}))
    assert not sw.miss_stands(miss)  # ... unless there is now a new source to ask
    assert sw.fetch_photo("m367442380", boat, 367442380) is False  # it has none either
    assert sw.miss_stands(miss)


def test_a_source_that_could_not_be_asked_is_not_recorded_as_no_photo(monkeypatch, tmp_path):
    monkeypatch.setattr(sw, "PHOTO_DIR", tmp_path)
    monkeypatch.setattr(sw, "VESSELFINDER_PAUSED", [0.0])
    fake_commons(monkeypatch, {})

    def down(imo, mmsi):
        raise OSError("Wikidata is down")
    monkeypatch.setattr(sw, "wikidata_photo", down)
    sw.use_settings(sw.clean_settings({"latitude": 41.88, "longitude": -87.62}))
    boat = dict(CHICAGO, name="LINNEA", imo=0)
    assert sw.fetch_photo("m367442380", boat, 367442380) is None  # try again later
    assert not (tmp_path / "m367442380.miss2").exists()


def test_a_refusal_from_vesselfinder_pauses_it_without_repeating_the_free_searches(monkeypatch, tmp_path):
    monkeypatch.setattr(sw, "PHOTO_DIR", tmp_path)
    monkeypatch.setattr(sw, "VESSELFINDER_PAUSED", [0.0])
    fake_commons(monkeypatch, {})

    def refuse(number):
        raise sw.urllib.error.HTTPError("u", 403, "Forbidden", None, None)
    monkeypatch.setattr(sw, "vesselfinder_photos", refuse)
    sw.use_settings(sw.clean_settings({"latitude": 41.88, "longitude": -87.62,
                                       "use_vesselfinder": True}))
    boat = dict(CHICAGO, name="LINNEA", imo=0)
    assert sw.fetch_photo("m367442380", boat, 367442380) is False
    assert not sw.vesselfinder_wanted()                    # left alone for a while
    assert sw.miss_stands(tmp_path / "m367442380.miss2")   # and the free searches are not redone


def test_the_wallpaper_never_waits_for_a_photo_search(monkeypatch, tmp_path):
    """On the live wallpaper a missing photo is queued; only a one-off picture searches on the spot."""
    queued, searched = [], []
    monkeypatch.setattr(sw, "PHOTO_DIR", tmp_path)
    monkeypatch.setattr(sw, "queue_photo_search", lambda key, ship, mmsi: queued.append(key))
    monkeypatch.setattr(sw, "fetch_photo", lambda key, ship, mmsi: searched.append(key) or False)
    ship = dict(CHICAGO, name="LINNEA", imo=0)
    assert sw.photo_for(ship, 367442380, 150, 100) is None
    assert queued == ["m367442380"] and not searched
    assert sw.photo_for(ship, 367442380, 150, 100, [1]) is None
    assert searched == ["m367442380"]
    Image.new("RGB", (330, 200), (9, 9, 9)).save(tmp_path / "m367442380.jpg")
    sw._photos.clear()
    assert sw.photo_for(ship, 367442380, 150, 100).size == (150, 100)


# ------------------------------------------------- the feeds, side by side

class FakeFeed:
    """Stands in for the websockets module: a server that is slow to answer."""

    def __init__(self, answer_after):
        self.answer_after, self.asked, self.open, self.sent = answer_after, [], 0, []

    async def connect(self, url, **options):
        self.asked.append(options)
        await sw.asyncio.sleep(self.answer_after)
        self.open += 1
        return self

    async def send(self, text):
        self.sent.append(text)

    async def close(self):
        self.open -= 1


def test_the_ship_feed_is_given_time_to_answer(monkeypatch):
    """The service takes 24-45 s to accept a connection; hanging up at 20 s never got through."""
    assert sw.FEED_PATIENCE >= 90
    fake = FakeFeed(answer_after=0.05)
    monkeypatch.setitem(sw.sys.modules, "websockets", fake)
    monkeypatch.setattr(sw, "FEED_STAGGER", (0, 0.01))
    socket = sw.asyncio.run(sw.open_feed("subscribe"))
    assert socket is fake
    assert all(options["open_timeout"] == sw.FEED_PATIENCE for options in fake.asked)
    assert "subscribe" in fake.sent
    assert fake.open == 1  # the spare attempt was closed or never opened, not left hanging


def test_a_slow_ship_feed_does_not_hold_up_the_planes(monkeypatch):
    """Ships and planes are separate jobs: planes must arrive while the feed still waits."""
    fake = FakeFeed(answer_after=30)  # never answers within this test
    monkeypatch.setitem(sw.sys.modules, "websockets", fake)
    monkeypatch.setattr(sw, "fetch_planes", lambda view: [
        {"call": "TEST1", "type": "A320", "lat": 34.7, "lon": 33.5, "track": 90, "speed": 400}])
    sw.use_settings(sw.clean_settings({"latitude": 34.7, "longitude": 33.5, "api_key": "x"}))

    async def scene():
        view = sw.View(sw.area_around(34.7, 33.5, 40), 320, 180)
        state = sw.new_state(view)
        tasks = [sw.asyncio.ensure_future(sw.listen(view, {}, {}, state)),
                 sw.asyncio.ensure_future(sw.plane_loop(view, state))]
        for _ in range(100):
            await sw.asyncio.sleep(0.01)
            if state["planes"]:
                break
        for task in tasks:
            task.cancel()
        await sw.asyncio.gather(*tasks, return_exceptions=True)
        return state
    state = sw.asyncio.run(scene())
    assert len(state["planes"]) == 1
    assert fake.asked and fake.open == 0  # the feed was still being waited for, and was let go


def test_a_name_running_out_over_the_sea_shows_through_the_chart():
    """The chart covers the sea; a town's name that crosses the coast must stay whole."""
    from PIL import ImageDraw
    sw.use_settings(sw.clean_settings({"latitude": 34.7, "longitude": 33.5, "map_style": "street"}))
    sea, paper = (170, 211, 223), (242, 239, 233)
    land = Image.new("RGB", (400, 240), sea)
    draw = ImageDraw.Draw(land)
    draw.rectangle((0, 0, 199, 239), fill=paper)                # land on the left
    draw.line((200, 200, 399, 120), fill=(160, 90, 190), width=2)  # a border out at sea
    draw.rectangle((230, 96, 330, 114), fill=(255, 255, 255))   # a name on the sea: pale rim
    for x in range(236, 326, 12):
        draw.rectangle((x, 100, x + 5, 110), fill=(40, 40, 40))  # ... round dark letters
    chart = Image.new("RGBA", land.size, (0, 0, 0, 0))
    chart.paste((90, 150, 200, 255), (195, 0, 400, 240))         # depths, over all the sea

    names = sw.names_over_water(land, chart)
    shown = Image.alpha_composite(Image.alpha_composite(land.convert("RGBA"), chart), names)
    assert shown.getpixel((238, 105))[:3] == (40, 40, 40)        # the letters are back
    assert shown.getpixel((235, 99))[:3] == (255, 255, 255)      # with the rim next to them
    assert shown.getpixel((300, 160))[:3] == (90, 150, 200)      # the border stays under the chart
    assert shown.getpixel((360, 30))[:3] == (90, 150, 200)       # and open sea is still chart

    # a photograph has no flat sea to tell lettering from: nothing is brought back
    photo = Image.effect_noise(land.size, 60).convert("RGB")
    assert sw.names_over_water(photo, chart) is None
    assert sw.names_over_water(land, Image.new("RGBA", land.size, (0, 0, 0, 0))) is None


def test_planes_come_from_the_spare_source_when_the_first_refuses(monkeypatch):
    """One source running out of its daily allowance must not empty the sky."""
    asked = []

    def download(url, timeout=25):
        asked.append(url)
        if "adsb.fi" in url:
            raise sw.urllib.error.HTTPError(url, 429, "Too Many Requests", {}, None)
        return json.dumps({"ac": [{"flight": "TEST1 ", "t": "A320", "lat": 34.7, "lon": 33.5,
                                   "track": 90, "gs": 400, "alt_baro": 30000}]}).encode()
    monkeypatch.setattr(sw, "download", download)
    monkeypatch.setattr(sw, "log", lambda message: None)
    monkeypatch.setattr(sw, "PLANE_SOURCE", [0])
    view = sw.View(sw.area_around(34.7, 33.5, 40), 320, 180)
    assert [plane["call"] for plane in sw.fetch_planes(view)] == ["TEST1"]
    assert ["adsb.fi" in url for url in asked] == [True, False]
    sw.fetch_planes(view)  # the one that answered is asked first from now on
    assert len(asked) == 3 and "adsb.lol" in asked[2]

    def nobody(url, timeout=25):
        raise TimeoutError("no answer")
    monkeypatch.setattr(sw, "download", nobody)
    with pytest.raises(TimeoutError):
        sw.fetch_planes(view)


def test_a_plane_hiccup_is_retried_at_once_but_a_refusal_backs_off():
    timeout = TimeoutError("handshake timed out")
    assert sw.plane_retry_seconds(timeout, 1, 0) == 5
    assert sw.plane_retry_seconds(timeout, 2, 5) == 5
    assert sw.plane_retry_seconds(timeout, 3, 5) == 15
    assert sw.plane_retry_seconds(timeout, 9, 100) == 120
    refused = sw.urllib.error.HTTPError("u", 429, "Too Many Requests", None, None)
    assert sw.plane_retry_seconds(refused, 1, 0) == 30
    assert sw.plane_retry_seconds(refused, 2, 30) == 60
    assert sw.plane_retry_seconds(refused, 9, 200) == 300
    assert sw.plane_retry_seconds(timeout, 2, 30) == 60  # no quick retry straight after a refusal


def test_planes_keep_gliding_while_a_fetch_hangs(monkeypatch):
    gate, calls = sw.threading.Event(), []

    def fetch(view):
        calls.append(1)
        if len(calls) == 1:
            return [{"call": "TEST1", "type": "A320", "lat": 34.7, "lon": 33.5, "track": 90,
                     "speed": 3600}]
        gate.wait(20)  # the second fetch hangs, like a connection that never answers
        raise OSError("timed out")
    monkeypatch.setattr(sw, "fetch_planes", fetch)
    monkeypatch.setattr(sw, "plane_interval", lambda: 0.1)
    sw.use_settings(dict(sw.clean_settings({"latitude": 34.7, "longitude": 33.5}),
                         plane_fetch_seconds=0.1))

    async def scene():
        view = sw.View(sw.area_around(34.7, 33.5, 40), 320, 180)
        state = sw.new_state(view)
        task = sw.asyncio.ensure_future(sw.plane_loop(view, state))
        try:
            seen = []
            for _ in range(60):  # up to 6 seconds
                await sw.asyncio.sleep(0.1)
                if len(calls) >= 2 and state["planes"]:
                    seen.append(state["planes"][0]["lon"])
                    if len(set(seen)) >= 2:
                        break
            return seen
        finally:
            gate.set()
            task.cancel()
            await sw.asyncio.gather(task, return_exceptions=True)
    seen = sw.asyncio.run(scene())
    assert len(calls) == 2 and len(set(seen)) >= 2 and seen[-1] > seen[0]


def test_ships_and_planes_start_while_the_map_is_still_downloading(monkeypatch):
    """The old order fetched the whole map before connecting to anything."""
    gate, drawn, fetched = sw.threading.Event(), [], []

    def slow_map(view):
        gate.wait(20)
        return Image.new("RGB", (view.width, view.height), sw.NAVY), ["map"], True
    monkeypatch.setattr(sw, "build_basemap", slow_map)
    monkeypatch.setattr(sw, "render_and_set", lambda *args, **more: drawn.append(1))
    monkeypatch.setattr(sw, "fetch_planes", lambda view: fetched.append(1) or [])
    fake = FakeFeed(answer_after=30)
    monkeypatch.setitem(sw.sys.modules, "websockets", fake)
    sw.use_settings(sw.clean_settings({"latitude": 34.7, "longitude": 33.5, "api_key": "x",
                                       "screen_size": "320x200"}))

    async def scene():
        task = sw.asyncio.ensure_future(sw.wallpaper_session(sw.settings_stamp()))
        try:
            for _ in range(300):
                await sw.asyncio.sleep(0.01)
                if fake.asked and fetched:
                    break
            early = (bool(fake.asked), bool(fetched), len(drawn))
            gate.set()  # the map arrives
            for _ in range(500):
                await sw.asyncio.sleep(0.01)
                if drawn:
                    break
            return early
        finally:
            gate.set()
            task.cancel()
            await sw.asyncio.gather(task, return_exceptions=True)
    feed_asked, planes_asked, drawn_before_map = sw.asyncio.run(scene())
    assert feed_asked and planes_asked  # both under way before the map was there
    assert drawn_before_map == 0        # and no plain picture flashed up meanwhile
    assert drawn                        # then the first picture, once the map was in
    assert fake.open == 0


def test_the_map_loads_beside_the_feeds_and_a_failure_still_lets_drawing_start(monkeypatch):
    calls = []

    def build(view):
        calls.append(view)
        raise OSError("offline")
    monkeypatch.setattr(sw, "build_basemap", build)

    async def scene():
        view = sw.View(sw.area_around(34.7, 33.5, 40), 320, 180)
        state = sw.new_state(view)
        task = sw.asyncio.ensure_future(sw.map_loader(view, state))
        await sw.asyncio.wait_for(state["map_tried"].wait(), 5)
        task.cancel()
        await sw.asyncio.gather(task, return_exceptions=True)
        return state
    state = sw.asyncio.run(scene())
    assert len(calls) == 1 and state["map_tried"].is_set()


# ----------------------------------------------------------------- charts

def test_calm_depth_colours_keep_the_see_through_parts():
    picture = Image.new("RGBA", (4, 4), (0, 0, 255, 255))
    picture.putpixel((0, 0), (255, 0, 0, 0))
    calm = sw.calm_depths(picture)
    assert calm.getpixel((0, 0))[3] == 0 and calm.getpixel((2, 2))[3] == 255
    red, green, blue, _ = calm.getpixel((2, 2))
    assert blue > red  # deep water comes out blue


def test_world_depths_leave_the_land_alone(monkeypatch):
    """GEBCO paints land green and sea mint-to-blue; only the sea may be kept."""
    def fake(template, view, layers, size=None):
        picture = Image.new("RGBA", size, (61, 205, 105, 255))            # land
        picture.paste((47, 191, 226, 255), (size[0] // 2, 0, size[0], size[1]))  # deep sea
        return picture
    monkeypatch.setattr(sw, "wms_picture", fake)
    view = sw.View(sw.area_around(1.22, 103.85, 20), 640, 360)
    depths = sw.gebco_depths(view)
    assert depths.size == (640, 360)
    assert depths.getpixel((100, 180))[3] == 0      # land: see-through
    red, green, blue, alpha = depths.getpixel((540, 180))
    assert alpha == 255 and blue > red              # sea: solid blue


def test_auto_charts_pick_the_best_source_that_covers_the_place(monkeypatch):
    asked = []
    monkeypatch.setattr(sw, "covered", lambda view, template, layer:
                        asked.append(layer) or template == sw.EMODNET_WMS)
    monkeypatch.setattr(sw, "wms_picture", lambda template, view, layers, size=None:
                        Image.new("RGBA", (view.width, view.height), (0, 0, 255, 255)))
    monkeypatch.setattr(sw, "tile_mosaic", lambda view, url, overlay=False:
                        Image.new("RGBA", (view.width, view.height), (0, 0, 0, 0)))
    view = sw.View(sw.area_around(34.7, 33.5, 40), 320, 180)
    overlays, credits, complete = sw.chart_overlays(view)
    assert asked == ["2", "emodnet:mean_multicolour"]  # NOAA first, then EMODnet
    assert len(overlays) == 3 and complete
    assert credits == ["depths © EMODnet Bathymetry", "seamarks © OpenSeaMap"]


def test_a_chart_that_cannot_be_fetched_is_tried_again_later():
    sw.use_settings(sw.clean_settings({"latitude": 34.7, "longitude": 33.5, "charts": "gebco"}))
    view = sw.View(sw.area_around(34.7, 33.5, 40), 320, 180)
    overlays, credits, complete = sw.chart_overlays(view)  # offline: every fetch fails
    assert overlays == [] and credits == [] and not complete


def test_seamark_tiles_that_fail_are_reported_not_quietly_dropped(monkeypatch):
    blank = sw.io.BytesIO()
    Image.new("RGBA", (256, 256), (0, 0, 0, 0)).save(blank, "PNG")
    calls = []

    def flaky(url, timeout=25):
        calls.append(url)
        if len(calls) in (3, 4):  # one tile fails, and fails again on its retry
            raise OSError("timed out")
        return blank.getvalue()
    monkeypatch.setattr(sw, "download", flaky)
    view = sw.View(sw.area_around(34.7, 33.5, 40), 640, 360)
    with pytest.raises(OSError):
        sw.tile_mosaic(view, sw.SEAMARK_URL, overlay=True)
    calls.clear()
    monkeypatch.setattr(sw, "download", lambda url, timeout=25: blank.getvalue())
    assert sw.tile_mosaic(view, sw.SEAMARK_URL, overlay=True).size == (640, 360)


def test_a_damaged_map_file_is_downloaded_again(monkeypatch):
    view = sw.View(sw.area_around(34.7, 33.5, 40), 320, 180)
    cache = sw.DATA_DIR / f"basemap_topo_{sw.view_tag(view)}.png"
    cache.write_bytes(b"not a picture")
    monkeypatch.setattr(sw, "tile_mosaic", lambda view, url, overlay=False:
                        Image.new("RGB", (view.width, view.height), (1, 2, 3)))
    assert sw.build_land_map(view).getpixel((0, 0)) == (1, 2, 3)
    assert Image.open(cache).size == (320, 180)  # replaced by a good one


def test_a_view_past_the_top_of_the_map_still_draws(monkeypatch):
    tile = sw.io.BytesIO()
    Image.new("RGB", (256, 256), (9, 9, 9)).save(tile, "PNG")
    asked = []
    monkeypatch.setattr(sw, "download",
                        lambda url, timeout=25: asked.append(url) or tile.getvalue())
    view = sw.View(sw.area_around(84.5, 20.0, 500), 640, 360)
    assert view.y0 < 0  # reaches beyond the top edge of the world map
    assert sw.tile_mosaic(view, "https://example.invalid/{z}/{x}/{y}.png").size == (640, 360)
    assert not any("/-" in url for url in asked)  # no tile above the top was asked for


# --------------------------------------------------- this computer's bits

def test_screen_size_is_sensible():
    width, height = sw.screen_size()
    assert width >= 320 and height >= 200
    sw.use_settings(sw.clean_settings({"screen_size": "1234x567"}))
    assert sw.screen_size() == (1234, 567)


def test_hiding_the_dock_icon_never_stops_the_program():
    sw.mac_stay_out_of_the_dock()  # does its work on macOS, nothing elsewhere; must not raise


def test_battery_check_answers_yes_or_no():
    assert sw.on_battery() in (True, False)


def test_only_one_copy_can_hold_the_running_lock():
    assert not sw.is_running()
    lock = sw.take_lock()
    assert lock is not None
    try:
        if sw.IS_WINDOWS:  # on macOS and Linux the lock is per process, checked by --status
            assert sw.take_lock() is None
    finally:
        lock.close()
    assert not sw.is_running()


def test_background_command_runs_this_script():
    command = sw.background_command()
    assert command[1].endswith("transport_fanatic.py") and command[2] == "--run"


def test_status_and_version_commands(capsys):
    assert sw.main(["--status"]) == 0
    assert "Running:" in capsys.readouterr().out
    with pytest.raises(SystemExit):
        sw.main(["--version"])
    assert time.time() > 0


# ------------------------------------------------- disk space: never fill it

def test_old_macos_wallpaper_copies_are_removed_but_the_newest_stay(monkeypatch, tmp_path):
    copies = tmp_path / sw.MAC_WALLPAPER_COPIES
    (copies / "screen1").mkdir(parents=True)
    now = time.time()
    for number in range(10):
        path = copies / "screen1" / f"copy{number}.bmp"
        path.write_bytes(b"x" * 1000)
        age = 3600 - number * 300  # copy9 is the newest, made just now
        sw.os.utime(path, (now - age, now - age))
    monkeypatch.setattr(sw, "IS_MAC", True)
    monkeypatch.setitem(sw._mac_tidy, "folders", [copies, tmp_path / "missing"])
    monkeypatch.setitem(sw._mac_tidy, "next", 0.0)
    freed = sw.tidy_mac_wallpaper_copies()
    left = sorted(path.name for path in copies.rglob("*.bmp"))
    # the four newest stay (the last is under five minutes old); the rest go
    assert left == ["copy6.bmp", "copy7.bmp", "copy8.bmp", "copy9.bmp"]
    assert freed == 6000
    assert (copies / "screen1").is_dir()  # folders are left alone
    assert sw.tidy_mac_wallpaper_copies() == 0  # not again within the minute


def test_macos_wallpaper_copies_are_left_alone_when_switched_off_or_not_on_a_mac(monkeypatch, tmp_path):
    copies = tmp_path / sw.MAC_WALLPAPER_COPIES
    copies.mkdir()
    for number in range(8):
        path = copies / f"copy{number}.bmp"
        path.write_bytes(b"x")
        sw.os.utime(path, (0, 0))
    monkeypatch.setitem(sw._mac_tidy, "folders", [copies])
    monkeypatch.setattr(sw, "IS_MAC", False)
    assert sw.tidy_mac_wallpaper_copies(force=True) == 0
    monkeypatch.setattr(sw, "IS_MAC", True)
    sw.use_settings(sw.clean_settings({"tidy_mac_wallpaper_cache": False}))
    assert sw.tidy_mac_wallpaper_copies(force=True) == 0
    assert len(list(copies.iterdir())) == 8


def test_only_the_saved_maps_of_the_last_few_places_are_kept(monkeypatch, tmp_path):
    monkeypatch.setattr(sw, "DATA_DIR", tmp_path)
    for number in range(12):
        for name in (f"basemap_topo_{number}.png", f"chart2_topo_{number}.png",
                     f"chart2_topo_{number}.json"):
            (tmp_path / name).write_bytes(b"x")
            sw.os.utime(tmp_path / name, (number, number))
    (tmp_path / "chart_topo_old.png").write_bytes(b"x")  # an earlier version's name
    (tmp_path / "settings.json").write_text("{}")
    sw.tidy_saved_maps(keep=3)
    names = sorted(path.name for path in tmp_path.iterdir())
    assert names == sorted(["basemap_topo_9.png", "basemap_topo_10.png", "basemap_topo_11.png",
                            "chart2_topo_9.png", "chart2_topo_10.png", "chart2_topo_11.png",
                            "chart2_topo_9.json", "chart2_topo_10.json", "chart2_topo_11.json",
                            "settings.json"])


# ---------------------------------------------------- planes: kinds and labels

@pytest.mark.parametrize("category, code, speed, kind", [
    ("A1", "C172", 100, "prop"), ("A3", "B738", 450, "airliner"), ("A5", "B744", 480, "airliner"),
    ("A7", "", 90, "helicopter"), (None, "R44", 90, "helicopter"), ("A2", "C680", 420, "bizjet"),
    ("A1", "PC12", 250, "turboprop"), ("A2", "DH8D", 300, "turboprop"), ("A6", "F5", 400, "fighter"),
    ("B1", "", 50, "glider"), (None, "", 110, "prop"), (None, "", 450, "airliner")])
def test_each_plane_is_given_the_right_kind(category, code, speed, kind):
    assert sw.plane_kind(category, code, speed, 5000) == kind


def test_planes_are_coloured_by_height_speed_type_or_one_colour():
    low = {"alt": 1000, "speed": 90, "kind": "prop"}
    high = {"alt": 38000, "speed": 480, "kind": "airliner"}
    sw.use_settings(sw.clean_settings({"plane_colour_by": "altitude"}))
    assert sw.plane_colour(low) != sw.plane_colour(high)
    assert sw.plane_colour({"alt": None}) == sw.NO_READING
    sw.use_settings(sw.clean_settings({"plane_colour_by": "speed"}))
    assert sw.plane_colour(low) != sw.plane_colour(high)
    sw.use_settings(sw.clean_settings({"plane_colour_by": "type"}))
    assert sw.plane_colour(low) == sw.PLANE_KINDS["prop"]["colour"]
    sw.use_settings(sw.clean_settings({"plane_colour_by": "single"}))
    assert sw.plane_colour(low) == sw.plane_colour(high) == sw.PLANE_COLOUR
    sw.use_settings(sw.clean_settings({"plane_icons_by_type": False, "plane_colour_by": "type"}))
    assert sw.plane_shape(low) == "airliner"


def test_plane_labels_show_what_the_settings_ask_for():
    plane = {"call": "N6869T", "type": "C172", "reg": "N6869T", "alt": 6325, "speed": 99.7}
    assert sw.plane_label(plane) == "N6869T  C172"
    sw.use_settings(sw.clean_settings({"plane_label_registration": True, "plane_label_altitude": True,
                                       "plane_label_speed": True}))
    assert sw.plane_label(plane) == "N6869T  C172  6,325 ft  100 kt"  # tail number not twice
    sw.use_settings(sw.clean_settings({"plane_label_callsign": False, "plane_label_type": False,
                                       "plane_label_registration": True}))
    assert sw.plane_label(plane) == "N6869T"


def test_route_flags_can_be_kept_to_international_flights_or_switched_off():
    home = {"from": "us", "to": "us"}
    abroad = {"from": "us", "to": "mx"}
    assert sw.route_flags_wanted(home) and sw.route_flags_wanted(abroad)
    sw.use_settings(sw.clean_settings({"plane_route_flags": "international"}))
    assert not sw.route_flags_wanted(home) and sw.route_flags_wanted(abroad)
    assert not sw.route_flags_wanted({"to": "mx"})  # half a route says nothing about borders
    sw.use_settings(sw.clean_settings({"plane_route_flags": "off"}))
    assert not sw.route_flags_wanted(abroad)


def test_a_flight_lookup_keeps_the_airports_and_the_airline(monkeypatch):
    reply = {"response": {"flightroute": {
        "airline": {"name": "Southwest Airlines"},
        "origin": {"country_iso_name": "US", "iata_code": "LAS", "municipality": "Las Vegas"},
        "destination": {"country_iso_name": "US", "iata_code": "SFO",
                        "municipality": "San Francisco"}}}}
    monkeypatch.setattr(sw, "download", lambda url, timeout=25: json.dumps(reply).encode())
    found = sw.route_details("SWA1234")
    assert found == {"from": "us", "from_city": "Las Vegas", "from_code": "LAS", "to": "us",
                     "to_city": "San Francisco", "to_code": "SFO",
                     "airline": "Southwest Airlines"}
    monkeypatch.setitem(sw.ROUTES, "SWA1234", dict(found, at=0))
    lines = sw.describe_plane({"call": "SWA1234", "type": "B737", "reg": "N8645A",
                               "desc": "BOEING 737-800", "alt": 35000, "speed": 450, "track": 270})
    assert lines == ["Boeing 737-800 · N8645A", "35,000 ft · 450 knots · heading west",
                     "From Las Vegas (LAS) to San Francisco (SFO)"]
    sw.use_settings(sw.clean_settings({"plane_list_aircraft": False, "plane_list_route": False}))
    assert sw.describe_plane({"call": "SWA1234", "alt": 35000}) == ["35,000 ft"]


def test_the_plane_list_picks_planes_in_the_chosen_order():
    view = sw.View(sw.area_around(34.7, 33.5, 40), 1280, 720)
    planes = [{"call": "MID", "lat": 34.7, "lon": 33.5, "alt": 20000, "speed": 300},
              {"call": "LOW", "lat": 34.8, "lon": 33.7, "alt": 1500, "speed": 100},
              {"call": "FAST", "lat": 34.6, "lon": 33.3, "alt": 39000, "speed": 520},
              {"call": "AWAY", "lat": 10.0, "lon": 10.0, "alt": 100, "speed": 900}]  # off the map

    def listed(**settings):
        sw.use_settings(sw.clean_settings(settings))
        return [plane["call"] for plane in sw.planes_to_list(view, planes)]
    assert listed(plane_list=1) == ["MID"]
    assert listed(plane_list=2, plane_list_order="lowest") == ["LOW", "MID"]
    assert listed(plane_list=1, plane_list_order="highest") == ["FAST"]
    assert listed(plane_list=3, plane_list_order="fastest") == ["FAST", "MID", "LOW"]
    assert listed(plane_list=0) == []
    assert listed(plane_list=3, planes=False) == []


def test_the_ship_list_lines_and_nameplates_follow_the_settings():
    ships, known = {}, {}
    sw.handle_message(position(209000001, 34.6, 33.3, "BIG TANKER"), ships, known)
    sw.handle_message(static(209000001, 80), ships, known)
    ship = ships[209000001]
    assert len(sw.describe(209000001, ship, "tanker")) == 4
    sw.use_settings(sw.clean_settings({"ship_list_details": False, "ship_list_ids": False}))
    lines = sw.describe(209000001, ship, "tanker")
    assert len(lines) == 2 and lines[1].startswith("Destination")
    assert sw.ship_label(ship) == "TEST SHIP"  # the name from its static report
    sw.use_settings(sw.clean_settings({"ship_label_speed": True}))
    assert sw.ship_label(ship).startswith("TEST SHIP  ") and sw.ship_label(ship).endswith(" kn")


@pytest.mark.parametrize("settings", [
    {"planes_first": True, "plane_colour_by": "type", "plane_list": 8, "biggest_list": 8},
    {"ships": False, "plane_colour_by": "speed", "ship_photos": False},
    {"planes": False, "ship_label_name": False, "ship_label_flag": False},
    {"plane_icons_by_type": False, "plane_route_flags": "off", "plane_size": 250}])
def test_every_mix_of_choices_draws(settings):
    sw.use_settings(sw.clean_settings(dict({"latitude": 34.7, "longitude": 33.5, "api_key": "x"},
                                           **settings)))
    view = sw.View(sw.area_around(34.7, 33.5, 40), 1280, 720)
    ships, known = {}, {}
    for number, kind in enumerate((80, 70, 60, 30)):
        mmsi = 209000001 + number
        sw.handle_message(position(mmsi, 34.6 + number / 20, 33.3 + number / 10, f"SHIP {number}"),
                          ships, known)
        sw.handle_message(static(mmsi, kind), ships, known)
    planes = [{"call": f"T{number}", "type": code, "kind": kind, "alt": 3000 * number,
               "speed": 80 * number, "lat": 34.5 + number / 30, "lon": 33.2 + number / 15,
               "track": 40 * number} for number, (code, kind) in enumerate(
                   (("B738", "airliner"), ("C68A", "bizjet"), ("AT76", "turboprop"),
                    ("C172", "prop"), ("R44", "helicopter"), ("F16", "fighter"), ("", "glider")))]
    image = sw.draw_wallpaper(Image.new("RGB", (1280, 720), sw.NAVY), view, ships, "", planes, [])
    assert image.size == (1280, 720)
    assert len(image.getcolors(maxcolors=1 << 24)) > 5
