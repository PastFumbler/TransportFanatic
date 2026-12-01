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


def test_planes_are_carried_along_their_course():
    plane = {"lat": 0.0, "lon": 0.0, "track": 90, "speed": 360}
    after = sw.moved(plane, 60)  # 360 knots for a minute = 6 nautical miles east
    assert after["lat"] == pytest.approx(0.0, abs=1e-6)
    assert after["lon"] == pytest.approx(0.1, rel=0.01)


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
