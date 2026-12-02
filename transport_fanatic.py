"""
TransportFanatic
----------------
A live desktop wallpaper for Windows and macOS. Pick any place in the world and
a radius; the wallpaper becomes a nautical chart of that area with the ships
(and, if you like, the planes) that are really there right now.

Tankers, cargo ships and passenger ships get a coloured marker and a small
nameplate with their flag. Everything else is a plain dot.

Everyday use:
    python transport_fanatic.py --settings     choose the place, radius, update rates
    python transport_fanatic.py --start        start it in the background
    python transport_fanatic.py --stop         stop it
    python transport_fanatic.py --help         everything else

Settings live in settings.json in the data folder (see --status). Ships need a
free API key from https://aisstream.io; planes and charts need nothing.

The charts are for decoration only. Never use them for navigation.
"""

import argparse
import asyncio
import csv
import ctypes
import io
import json
import math
import os
import random
import re
import signal
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from PIL import (Image, ImageChops, ImageDraw, ImageEnhance, ImageFilter, ImageFont,
                 ImageOps)

__version__ = "2.0.0"
PROJECT_URL = "https://github.com/PastFumbler/TransportFanatic"
IS_WINDOWS = sys.platform == "win32"
IS_MAC = sys.platform == "darwin"


def _data_dir():
    """Where settings, the log and downloaded map pieces are kept."""
    custom = os.environ.get("TRANSPORTFANATIC_HOME")
    if custom:
        return Path(custom)
    if IS_WINDOWS:
        return Path(os.environ.get("LOCALAPPDATA", Path.home())) / "TransportFanatic"
    if IS_MAC:
        return Path.home() / "Library" / "Application Support" / "TransportFanatic"
    return Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / "TransportFanatic"


DATA_DIR = _data_dir()
DATA_DIR.mkdir(parents=True, exist_ok=True)
SETTINGS_FILE = DATA_DIR / "settings.json"

# ----------------------------------------------------------------- settings

# Every setting and its starting value. Change them in the settings window
# (--settings) or by editing settings.json; a running wallpaper notices within
# a few seconds.
DEFAULTS = {
    # Where to look.
    "place": "",                 # the name you searched for, kept for display
    "latitude": None,            # centre of the map, decimal degrees
    "longitude": None,
    "radius_km": 40.0,           # how far the map reaches from the centre to the
                                 # nearest screen edge
    # Ships.
    "api_key": "",               # free key from https://aisstream.io
    "ship_update_seconds": 60,   # how often ship positions are redrawn
    "forget_after_minutes": 20,  # drop a ship if it has been silent this long
    "trail_points": 30,          # how many past positions to keep per ship
    "biggest_list": 5,           # how many of the largest ships to list (0 = off)
    "highlight_biggest": True,   # thin gold outline on those ships on the map
    "biggest_list_size": 100,    # size of that list, in percent of normal
    "ships_when_busy": 10,       # in a busy place, show only this many of the largest
                                 # ships on the map and hide the rest (0 = show all)
    "ship_photos": True,         # look up a photo for each listed ship
    "use_vesselfinder": False,   # if Wikimedia Commons has no photo, try vesselfinder.com
                                 # (those photos are copyrighted: private desktops only)
    "ships": True,               # False = no ships at all, even with a key
    # What a ship's nameplate on the map shows.
    "ship_label_name": True,
    "ship_label_flag": True,
    "ship_label_speed": False,
    "ship_label_destination": False,
    # The detail lines under each ship in the list.
    "ship_list_details": True,      # country, kind and size
    "ship_list_status": True,       # under way / at anchor, speed and heading
    "ship_list_destination": True,  # where it is going and when
    "ship_list_ids": True,          # IMO number and call sign
    # Planes.
    "planes": True,
    "plane_update_seconds": 15 if IS_MAC else 2,              # how often planes move, on mains
    "plane_update_seconds_on_battery": 60 if IS_MAC else 30,  # ... and on battery
    "plane_fetch_seconds": 15,   # how often real positions are fetched; in between,
                                 # each plane is moved along its own course and speed
    "plane_opacity": 0.6,        # 1.0 = solid, lower = more see-through
    "plane_size": 100,           # size of the plane icons, in percent of normal
    "planes_first": False,       # planes drawn on top of the ships, and listed above them
    "plane_icons_by_type": True, # airliner, business jet, turboprop, light plane, helicopter...
    "plane_colour_by": "altitude",  # "altitude", "speed", "type" or "single" (one colour)
    # What a plane's label on the map shows.
    "plane_label_callsign": True,   # flight number, or the tail number of a private plane
    "plane_label_type": True,       # type code, e.g. C172 or B738
    "plane_label_registration": False,
    "plane_label_altitude": False,
    "plane_label_speed": False,
    "plane_route_flags": "all",     # flags of where it flies from and to: "all",
                                    # "international" (only when the countries differ) or "off"
    # The list of planes, bottom right beside the ships (0 = no list).
    "plane_list": 3,
    "plane_list_order": "nearest",  # "nearest" the middle of the map, "lowest", "highest", "fastest"
    "plane_list_aircraft": True,    # aircraft type and registration
    "plane_list_flight": True,      # height, speed and heading
    "plane_list_route": True,       # the airports it flies from and to
    # The map.
    "map_style": "topo",         # "topo" = terrain map, "dark" = plain dark navy map
    "map_brightness": 1.0,       # e.g. 0.7 dims the map so it is calmer behind icons
    "charts": "auto",            # nautical chart over the sea: "auto" picks the best
                                 # source for the place; or "noaa", "emodnet", "gebco", "off"
    "chart_depth_colours": True,   # sea shaded by depth
    "chart_depth_style": "blue",   # "blue" = calm blues, darker with depth; "rainbow" = as supplied
    "chart_depth_contours": True,  # depth contour lines
    "chart_seamarks": True,        # buoys, lights and harbour symbols
    # Other.
    "pause_drawing_on_battery": False,  # True = only redraw while plugged in
    "screen_size": "auto",       # or e.g. "2560x1440"
    "screen_inches": 0.0,        # the screen's diagonal, e.g. 27; text and markers are then
                                 # drawn the same real size on any screen (0 = not given)
    "tidy_mac_wallpaper_cache": True,  # macOS keeps a full-size copy of every wallpaper
                                       # ever shown; remove the old copies (macOS only)
}
LIMITS = {"radius_km": (1, 500), "ship_update_seconds": (5, 3600),
          "plane_update_seconds": (1, 3600), "plane_update_seconds_on_battery": (1, 3600),
          "plane_fetch_seconds": (5, 3600), "plane_opacity": (0.1, 1.0),
          "map_brightness": (0.2, 1.5), "forget_after_minutes": (1, 240),
          "trail_points": (0, 500), "biggest_list": (0, 8),
          "biggest_list_size": (50, 200), "ships_when_busy": (0, 500),
          "screen_inches": (0, 200), "plane_size": (50, 250), "plane_list": (0, 8)}
CHOICES = {"map_style": ("topo", "dark", "light", "street", "atlas", "satellite", "ocean",
                         "natgeo"), "chart_depth_style": ("blue", "rainbow"),
           "charts": ("auto", "noaa", "emodnet", "gebco", "off"),
           "plane_colour_by": ("altitude", "speed", "type", "single"),
           "plane_route_flags": ("all", "international", "off"),
           "plane_list_order": ("nearest", "lowest", "highest", "fastest")}

CFG = dict(DEFAULTS)  # the settings in use; replaced by use_settings()


def clean_settings(raw):
    """Fill in anything missing and pull odd values back into range."""
    settings = dict(DEFAULTS)
    for key, default in DEFAULTS.items():
        if key not in raw:
            continue
        value = raw[key]
        try:
            if key in LIMITS:
                low, high = LIMITS[key]
                value = min(high, max(low, float(value)))
                if isinstance(default, int):
                    value = int(round(value))
            elif key in CHOICES:
                value = str(value).strip().lower()
                if value not in CHOICES[key]:
                    value = default
            elif isinstance(default, bool):
                if not isinstance(value, bool):
                    value = str(value).strip().lower() in ("1", "true", "yes", "on", "y")
            elif key in ("latitude", "longitude"):
                value = None if value is None or str(value).strip() == "" else float(value)
            elif key == "screen_size":
                value = str(value).strip().lower().replace(" ", "")
                if not re.fullmatch(r"\d{3,5}x\d{3,5}", value):
                    value = "auto"
            else:
                value = "" if value is None else str(value).strip()
        except (TypeError, ValueError):
            value = default
        settings[key] = value
    lat, lon = settings["latitude"], settings["longitude"]
    if lat is None or lon is None or not (abs(lat) <= 85 and abs(lon) <= 180):
        settings["latitude"] = settings["longitude"] = None
    return settings


def load_settings(use_env=True):
    """The saved settings. use_env=False leaves out a key that only comes from the
    AISSTREAM_API_KEY environment variable, so editing settings never writes it to disk."""
    try:
        raw = json.loads(SETTINGS_FILE.read_text("utf-8"))
    except FileNotFoundError:
        raw = {}
    except Exception as error:
        log(f"settings.json could not be read, using the defaults: {error!r}")
        raw = {}
    settings = clean_settings(raw if isinstance(raw, dict) else {})
    if use_env:
        settings["api_key"] = (settings["api_key"]
                               or os.environ.get("AISSTREAM_API_KEY", "").strip())
    return settings


def save_settings(settings):
    text = json.dumps({key: settings[key] for key in DEFAULTS}, indent=2)
    spare = SETTINGS_FILE.with_suffix(".tmp")
    spare.write_text(text + "\n", "utf-8")
    os.replace(spare, SETTINGS_FILE)  # never leaves a half-written file behind


def use_settings(settings):
    global CFG
    CFG = dict(settings)  # swapped in one step: nothing ever sees half-changed settings


def has_place(settings):
    return settings["latitude"] is not None and settings["longitude"] is not None


def area_around(lat, lon, radius_km):
    """(south, west, north, east) of the square reaching radius_km from a point."""
    up = radius_km / 111.32  # kilometres in one degree of latitude
    across = radius_km / (111.32 * max(0.05, math.cos(math.radians(lat))))
    # The map stretches towards the poles, so north and south are set the same
    # distance away on the map, which keeps the chosen point dead centre.
    reach = merc_y(lat - up) - merc_y(lat)
    return (merc_lat(merc_y(lat) + reach), lon - across,
            merc_lat(merc_y(lat) - reach), lon + across)


# ------------------------------------------------------------- ship colours

# The feed only gives a coarse type: container ships and bulk carriers both
# arrive as "cargo", cruise ships and ferries both as "passenger".
CATEGORIES = {
    "tanker":    {"label": "Tankers",   "colour": (235, 64, 52)},
    "cargo":     {"label": "Cargo",     "colour": (46, 184, 92)},
    "passenger": {"label": "Passenger", "colour": (58, 134, 255)},
}
OTHER_DOT = (238, 242, 246)
GOLD = (255, 200, 40)
OUTLINE = (8, 14, 24)
PLATE_FILL = (10, 18, 30, 225)
PLATE_TEXT = (236, 240, 245)


def true_length(ship):
    """The ship's length in metres, or 0 when what it broadcasts cannot be right:
    a barge 468 m long and 9 m wide has simply been set up wrongly."""
    length, beam = ship.get("length") or 0, ship.get("beam") or 0
    if not 0 < length <= 460 or (beam and length / beam > 20):
        return 0
    return length


def category_of(ais_type):
    """AIS ship type number -> one of the CATEGORIES keys, or None."""
    if ais_type is None:
        return None
    if 60 <= ais_type <= 69:
        return "passenger"
    if 70 <= ais_type <= 79:
        return "cargo"
    if 80 <= ais_type <= 89:
        return "tanker"
    return None


# First three digits of a ship's MMSI number -> country of registration.
MID_TABLE = (
    "201AL202AD203AT204PT205BE206BY207BG208VA209CY210CY211DE212CY213GE214MD"
    "215MT216AM218DE219DK220DK224ES225ES226FR227FR228FR229MT230FI231FO232GB"
    "233GB234GB235GB236GI237GR238HR239GR240GR241GR242MA243HU244NL245NL246NL"
    "247IT248MT249MT250IE251IS252LI253LU254MC255PT256MT257NO258NO259NO261PL"
    "262ME263PT264RO265SE266SE267SK268SM269CH270CZ271TR272UA273RU274MK275LV"
    "276EE277LT278SI279RS301AI303US304AG305AG306CW307AW308BS309BS310BM311BS"
    "312BZ314BB316CA319KY321CR323CU325DM327DO329GP330GD331GL332GT334HN336HT"
    "338US339JM341KN343LC345MX347MQ348MS350NI351PA352PA353PA354PA355PA356PA"
    "357PA358PR359SV361PM362TT364TC366US367US368US369US370PA371PA372PA373PA"
    "374PA375VC376VC377VC378VG379VI401AF403SA405BD408BH410BT412CN413CN414CN"
    "416TW417LK419IN422IR423AZ425IQ428IL431JP432JP434TM436KZ437UZ438JO440KR"
    "441KR443PS445KP447KW450LB451KG453MO455MV457MN459NP461OM463PK466QA468SY"
    "470AE471AE472TJ473YE475YE477HK478BA501FR503AU506MM508BN510FM511PW512NZ"
    "514KH515KH516CX518CK520FJ523CC525ID529KI531LA533MY536MP538MH540NC542NU"
    "544NR546PF548PH550TL553PG555PN557SB559AS561WS563SG564SG565SG566SG567TH"
    "570TO572TV574VN576VU577VU578WF601ZA603AO605DZ607FR608GB609BI610BJ611BW"
    "612CF613CM615CG616KM617CV618FR619CI620KM621DJ622EG624ET625ER626GA627GH"
    "629GM630GW631GQ632GN633BF634KE635FR636LR637LR638SS642LY644LS645MU647MG"
    "649ML650MZ654MR655MW656NE657NG659NA660RE661RW662SD663SN664SC665SH666SO"
    "667SL668ST669SZ670TD671TG672TN674TZ675UG676CD677TZ678ZM679ZW701AR710BR"
    "720BO725CL730CO735EC740FK745GF750GY755PY760PE765SR770UY775VE")
MID_TO_COUNTRY = {MID_TABLE[i:i + 3]: MID_TABLE[i + 3:i + 5].lower()
                  for i in range(0, len(MID_TABLE), 5)}

COUNTRY_NAMES = dict(item.split("=") for item in (
    "ad=Andorra|ae=United Arab Emirates|af=Afghanistan|ag=Antigua & "
    "Barbuda|ai=Anguilla|al=Albania|am=Armenia|ao=Angola|ar=Argentina|as=American"
    " Samoa|at=Austria|au=Australia|aw=Aruba|az=Azerbaijan|ba=Bosnia & "
    "Herzegovina|bb=Barbados|bd=Bangladesh|be=Belgium|bf=Burkina "
    "Faso|bg=Bulgaria|bh=Bahrain|bi=Burundi|bj=Benin|bm=Bermuda|bn=Brunei|bo=Bolivia|br=Brazil|bs=Bahamas|bt=Bhutan|bw=Botswana|by=Belarus|bz=Belize|ca=Canada|cc=Cocos"
    " Islands|cd=DR Congo|cf=Central African "
    "Republic|cg=Congo|ch=Switzerland|ci=Ivory Coast|ck=Cook "
    "Islands|cl=Chile|cm=Cameroon|cn=China|co=Colombia|cr=Costa "
    "Rica|cu=Cuba|cv=Cape Verde|cw=Curacao|cx=Christmas "
    "Island|cy=Cyprus|cz=Czechia|de=Germany|dj=Djibouti|dk=Denmark|dm=Dominica|do=Dominican"
    " "
    "Republic|dz=Algeria|ec=Ecuador|ee=Estonia|eg=Egypt|er=Eritrea|es=Spain|et=Ethiopia|fi=Finland|fj=Fiji|fk=Falkland"
    " Islands|fm=Micronesia|fo=Faroe Islands|fr=France|ga=Gabon|gb=United "
    "Kingdom|gd=Grenada|ge=Georgia|gf=French "
    "Guiana|gh=Ghana|gi=Gibraltar|gl=Greenland|gm=Gambia|gn=Guinea|gp=Guadeloupe|gq=Equatorial"
    " Guinea|gr=Greece|gt=Guatemala|gw=Guinea-Bissau|gy=Guyana|hk=Hong "
    "Kong|hn=Honduras|hr=Croatia|ht=Haiti|hu=Hungary|id=Indonesia|ie=Ireland|il=Israel|in=India|iq=Iraq|ir=Iran|is=Iceland|it=Italy|jm=Jamaica|jo=Jordan|jp=Japan|ke=Kenya|kg=Kyrgyzstan|kh=Cambodia|ki=Kiribati|km=Comoros|kn=St"
    " Kitts & Nevis|kp=North Korea|kr=South Korea|kw=Kuwait|ky=Cayman "
    "Islands|kz=Kazakhstan|la=Laos|lb=Lebanon|lc=St "
    "Lucia|li=Liechtenstein|lk=Sri "
    "Lanka|lr=Liberia|ls=Lesotho|lt=Lithuania|lu=Luxembourg|lv=Latvia|ly=Libya|ma=Morocco|mc=Monaco|md=Moldova|me=Montenegro|mg=Madagascar|mh=Marshall"
    " Islands|mk=North "
    "Macedonia|ml=Mali|mm=Myanmar|mn=Mongolia|mo=Macao|mp=Northern Mariana "
    "Islands|mq=Martinique|mr=Mauritania|ms=Montserrat|mt=Malta|mu=Mauritius|mv=Maldives|mw=Malawi|mx=Mexico|my=Malaysia|mz=Mozambique|na=Namibia|nc=New"
    " "
    "Caledonia|ne=Niger|ng=Nigeria|ni=Nicaragua|nl=Netherlands|no=Norway|np=Nepal|nr=Nauru|nu=Niue|nz=New"
    " Zealand|om=Oman|pa=Panama|pe=Peru|pf=French Polynesia|pg=Papua New "
    "Guinea|ph=Philippines|pk=Pakistan|pl=Poland|pm=St Pierre & "
    "Miquelon|pn=Pitcairn|pr=Puerto "
    "Rico|ps=Palestine|pt=Portugal|pw=Palau|py=Paraguay|qa=Qatar|re=Reunion|ro=Romania|rs=Serbia|ru=Russia|rw=Rwanda|sa=Saudi"
    " Arabia|sb=Solomon "
    "Islands|sc=Seychelles|sd=Sudan|se=Sweden|sg=Singapore|sh=St "
    "Helena|si=Slovenia|sk=Slovakia|sl=Sierra Leone|sm=San "
    "Marino|sn=Senegal|so=Somalia|sr=Suriname|ss=South Sudan|st=Sao Tome & "
    "Principe|sv=El Salvador|sy=Syria|sz=Eswatini|tc=Turks & "
    "Caicos|td=Chad|tg=Togo|th=Thailand|tj=Tajikistan|tl=Timor-Leste|tm=Turkmenistan|tn=Tunisia|to=Tonga|tr=Turkey|tt=Trinidad"
    " & "
    "Tobago|tv=Tuvalu|tw=Taiwan|tz=Tanzania|ua=Ukraine|ug=Uganda|us=United "
    "States|uy=Uruguay|uz=Uzbekistan|va=Vatican City|vc=St Vincent & "
    "Grenadines|ve=Venezuela|vg=British Virgin Islands|vi=US Virgin "
    "Islands|vn=Vietnam|vu=Vanuatu|wf=Wallis & "
    "Futuna|ws=Samoa|ye=Yemen|za=South Africa|zm=Zambia|zw=Zimbabwe").split("|"))

# -------------------------------------------------------------------- paths

FLAG_DIR = DATA_DIR / "flags"
FLAG_DIR.mkdir(parents=True, exist_ok=True)
PHOTO_DIR = DATA_DIR / "photos"
PHOTO_DIR.mkdir(parents=True, exist_ok=True)
# Free-licensed ship photos from Wikimedia Commons. Each ship has a category
# named after its IMO number; the photos usually sit one level down, in a
# sub-category named after the ship.
COMMONS_API = "https://commons.wikimedia.org/w/api.php?action=query&format=json"
# The official list of port codes (UN/LOCODE), so "CYLMS" can be shown as Limassol.
PORTS_URL = "https://raw.githubusercontent.com/datasets/un-locode/main/data/code-list.csv"
PORTS_FILE = DATA_DIR / "ports.json"
LOG_FILE = DATA_DIR / "log.txt"
LOCK_FILE = DATA_DIR / "running.lock"
PID_FILE = DATA_DIR / "running.pid"
KNOWN_FILE = DATA_DIR / "known_ships.json"
SHIPS_FILE = DATA_DIR / "last_positions.json"
STREAM_URL = "wss://stream.aisstream.io/v0/stream"
ESRI = "https://server.arcgisonline.com/ArcGIS/rest/services/"
MAPS = {
    "topo": {"url": "https://tile.opentopomap.org/{z}/{x}/{y}.png",
             "credit": "map © OpenStreetMap contributors, SRTM · style © OpenTopoMap (CC-BY-SA)"},
    "dark": {"url": "https://tile.openstreetmap.org/{z}/{x}/{y}.png",
             "credit": "map © OpenStreetMap contributors"},
    # the same map, in pale greys: the calmest background of all
    "light": {"url": "https://tile.openstreetmap.org/{z}/{x}/{y}.png",
              "credit": "map © OpenStreetMap contributors"},
    "street": {"url": "https://tile.openstreetmap.org/{z}/{x}/{y}.png",
               "credit": "map © OpenStreetMap contributors"},
    # Esri's free basemaps. "zoom" is the finest level they hold everywhere; a
    # closer view is drawn from that level, a little softer.
    "atlas": {"url": ESRI + "World_Topo_Map/MapServer/tile/{z}/{y}/{x}",
              "credit": "map © Esri and its data providers"},
    "satellite": {"url": ESRI + "World_Imagery/MapServer/tile/{z}/{y}/{x}",
                  "credit": "imagery © Esri, Maxar, Earthstar Geographics"},
    "ocean": {"url": ESRI + "Ocean/World_Ocean_Base/MapServer/tile/{z}/{y}/{x}", "zoom": 12,
              "credit": "map © Esri, GEBCO, NOAA, Garmin"},
    "natgeo": {"url": ESRI + "NatGeo_World_Map/MapServer/tile/{z}/{y}/{x}", "zoom": 12,
               "credit": "map © National Geographic, Esri"},
}
FLAG_URLS = ("https://flagcdn.com/w80/{cc}.png",
             "https://raw.githubusercontent.com/google/region-flags/gh-pages/png/{CC}.png")
# Free chart data. Each service draws one see-through picture of exactly the
# area on screen:
#   NOAA     the official electronic nautical charts, United States waters only
#   EMODnet  detailed sea depths and depth contours, European seas
#   GEBCO    coarser sea depths, the whole world
# Buoys, lights and harbour symbols outside the US come from OpenSeaMap.
WMS = ("?service=WMS&version=1.1.1&request=GetMap&styles=&format=image/png&transparent=true"
       "&srs=EPSG:3857&layers={layers}&bbox={bbox}&width={width}&height={height}")
NOAA_WMS = ("https://gis.charttools.noaa.gov/arcgis/rest/services/MCS/ENCOnline/MapServer/exts/"
            "MaritimeChartService/WMSServer" + WMS)
EMODNET_WMS = "https://ows.emodnet-bathymetry.eu/wms" + WMS
GEBCO_WMS = "https://wms.gebco.net/mapserv" + WMS
SEAMARK_URL = "https://tiles.openseamap.org/seamark/{z}/{x}/{y}.png"
# Place names -> coordinates, from OpenStreetMap's Nominatim. Only asked when
# you press Find in the settings.
GEOCODE_URL = "https://nominatim.openstreetmap.org/search?format=json&limit={limit}&q={query}"
# Free aircraft data: live positions and aircraft types from adsb.fi or adsb.lol
# (the same kind of reply from both), and the usual route for a flight number from
# adsbdb.com (used for the destination flag). adsb.lol answers only 500 times a
# day, far fewer than a day of plane fetches, so it is the spare and not the first.
PLANE_SOURCES = (
    ("adsb.fi", "https://opendata.adsb.fi/api/v3/lat/{lat:.4f}/lon/{lon:.4f}/dist/{nm}"),
    ("adsb.lol", "https://api.adsb.lol/v2/lat/{lat:.4f}/lon/{lon:.4f}/dist/{nm}"),
)
PLANE_SOURCE = [0]  # which of them answered last, and so is asked first
ROUTE_URL = "https://api.adsbdb.com/v0/callsign/{call}"
ROUTES_FILE = DATA_DIR / "routes.json"
USER_AGENT = f"TransportFanatic/{__version__} (desktop wallpaper; +{PROJECT_URL})"
NAVY = (6, 16, 30)


def log(message):
    try:
        if LOG_FILE.exists() and LOG_FILE.stat().st_size > 200_000:
            LOG_FILE.unlink()
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S  ") + str(message) + "\n")
    except OSError:
        pass


def download(url, timeout=25):
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


def find_places(text, limit=5):
    """Places matching what was typed: [{"name", "lat", "lon"}, ...], best first.

    "34.7, 33.5" is taken as latitude and longitude without asking anyone."""
    typed = re.fullmatch(r"\s*(-?\d+(?:\.\d+)?)\s*[,; ]\s*(-?\d+(?:\.\d+)?)\s*", text)
    if typed:
        lat, lon = float(typed.group(1)), float(typed.group(2))
        if abs(lat) <= 85 and abs(lon) <= 180:
            return [{"name": f"{lat:.4f}, {lon:.4f}", "lat": lat, "lon": lon}]
    if not text.strip():
        return []
    reply = json.loads(download(
        GEOCODE_URL.format(query=urllib.parse.quote(text.strip()), limit=limit), timeout=15))
    return [{"name": place["display_name"], "lat": float(place["lat"]),
             "lon": float(place["lon"])} for place in reply]


# ------------------------------------------------- windows and macOS bits

def screen_size():
    """Width and height of the main screen in pixels."""
    fixed = re.fullmatch(r"(\d+)x(\d+)", CFG["screen_size"])
    if fixed:
        return int(fixed.group(1)), int(fixed.group(2))
    try:
        if IS_WINDOWS:
            user32 = ctypes.windll.user32
            try:
                user32.SetProcessDPIAware()
            except Exception:
                pass
            size = user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)
        elif IS_MAC:
            size = _mac_screen_size()
        else:
            size = None
        if size and size[0] >= 320 and size[1] >= 200:
            return size
    except Exception as error:
        log(f"screen size not found, assuming 1920x1080: {error!r}")
    return 1920, 1080


def _mac_screen_size():
    size = None
    try:  # real pixels, so Retina screens stay sharp
        report = json.loads(subprocess.run(
            ["system_profiler", "SPDisplaysDataType", "-json"],
            capture_output=True, text=True, timeout=30).stdout)
        screens = [screen for card in report.get("SPDisplaysDataType", [])
                   for screen in card.get("spdisplays_ndrvs", [])]
        screens.sort(key=lambda screen: screen.get("spdisplays_main") != "spdisplays_yes")
        for screen in screens:
            found = re.search(r"(\d+)\s*x\s*(\d+)", screen.get("_spdisplays_pixels", ""))
            if found:
                size = int(found.group(1)), int(found.group(2))
                break
    except Exception:
        pass
    if not size:
        bounds = subprocess.run(
            ["osascript", "-e", 'tell application "Finder" to get bounds of window of desktop'],
            capture_output=True, text=True, timeout=30).stdout
        numbers = [int(n) for n in re.findall(r"-?\d+", bounds)]
        if len(numbers) == 4:
            size = numbers[2] - numbers[0], numbers[3] - numbers[1]
    if size and max(size) > 3840:  # 5K and 6K screens: plenty sharp at 4K, much lighter
        shrink = 3840 / max(size)
        size = round(size[0] * shrink), round(size[1] * shrink)
    return size


_mac_way = [None]  # which way of setting the wallpaper worked last time


def _mac_bridge():
    """(send, cls): the two calls needed to talk to macOS's own programming interface."""
    objc = ctypes.cdll.LoadLibrary("/usr/lib/libobjc.A.dylib")
    ctypes.cdll.LoadLibrary("/System/Library/Frameworks/AppKit.framework/AppKit")
    objc.objc_getClass.restype = ctypes.c_void_p
    objc.objc_getClass.argtypes = [ctypes.c_char_p]
    objc.sel_registerName.restype = ctypes.c_void_p
    objc.sel_registerName.argtypes = [ctypes.c_char_p]

    def send(target, selector, *args, result=ctypes.c_void_p, kinds=()):
        call = ctypes.CFUNCTYPE(result, ctypes.c_void_p, ctypes.c_void_p, *kinds)(
            ("objc_msgSend", objc))
        return call(target, objc.sel_registerName(selector.encode()), *args)

    def cls(name):
        return objc.objc_getClass(name.encode())

    return send, cls


def mac_stay_out_of_the_dock():
    """Tell macOS this is a background helper with no window of its own.

    A program that talks to the screen (as setting the wallpaper does) is taken
    for an ordinary app: macOS puts a Python icon in the Dock and bounces it,
    waiting for a window that never comes. Must be called first thing, before
    anything else touches the screen."""
    if not IS_MAC:
        return
    try:
        send, cls = _mac_bridge()
        app = send(cls("NSApplication"), "sharedApplication")
        # 2 = "prohibited": no Dock icon, no menu bar, never comes to the front
        send(app, "setActivationPolicy:", 2, result=ctypes.c_bool, kinds=[ctypes.c_long])
    except Exception as error:
        log(f"could not hide the Dock icon: {error!r}")


def _mac_wallpaper_native(path):
    """Ask macOS directly (the NSWorkspace call), for every screen. Needs no permission."""
    send, cls = _mac_bridge()
    pointer = ctypes.c_void_p
    pool = send(send(cls("NSAutoreleasePool"), "alloc"), "init")
    try:
        text = send(cls("NSString"), "stringWithUTF8String:", str(path).encode("utf-8"),
                    kinds=[ctypes.c_char_p])
        url = send(cls("NSURL"), "fileURLWithPath:", text, kinds=[pointer])
        workspace = send(cls("NSWorkspace"), "sharedWorkspace")
        screens = send(cls("NSScreen"), "screens")
        count = send(screens, "count", result=ctypes.c_ulong) if screens else 0
        done = 0
        for index in range(count):
            screen = send(screens, "objectAtIndex:", index, kinds=[ctypes.c_ulong])
            options = send(workspace, "desktopImageOptionsForScreen:", screen, kinds=[pointer])
            done += bool(send(workspace, "setDesktopImageURL:forScreen:options:error:",
                              url, screen, options, None, result=ctypes.c_bool,
                              kinds=[pointer] * 4))
        return count > 0 and done == count
    finally:
        send(pool, "drain")


def _mac_wallpaper_script(path):
    """Ask through AppleScript. macOS asks once for permission to control System Events."""
    quoted = str(path).replace("\\", "\\\\").replace('"', '\\"')
    done = subprocess.run(
        ["osascript", "-e",
         f'tell application "System Events" to tell every desktop to set picture to "{quoted}"'],
        capture_output=True, text=True, timeout=30)
    if done.returncode != 0:
        raise OSError(done.stderr.strip() or "osascript failed")
    return True


def set_wallpaper(path):
    """Show the picture as the desktop wallpaper. Returns how it was done, or ""."""
    if IS_WINDOWS:
        # SPI_SETDESKWALLPAPER = 20; 3 = save the setting and notify Windows
        return "windows" if ctypes.windll.user32.SystemParametersInfoW(20, 0, str(path), 3) else ""
    if IS_MAC:
        ways = [("macos", _mac_wallpaper_native), ("macos-applescript", _mac_wallpaper_script)]
        ways.sort(key=lambda way: way[0] != _mac_way[0])  # the one that worked goes first
        for name, way in ways:
            try:
                if way(path):
                    if _mac_way[0] != name:
                        _mac_way[0] = name
                        log(f"wallpaper set the '{name}' way")
                    return name
            except Exception as error:
                log(f"setting the wallpaper the '{name}' way failed: {error!r}")
    return ""


# macOS (Sonoma and later) keeps its own full-size copy of every picture that has
# ever been the wallpaper, and does not clear them out: with the picture changing
# every few seconds that grows by tens of gigabytes a day until the disk is full.
# Apple's wallpaper service keeps them in one of these places, depending on the
# macOS version; only its folder of copies of still pictures is touched.
MAC_WALLPAPER_COPIES = "extension-com.apple.wallpaper.extension.image"
MAC_TIDY_EVERY = 60        # seconds between clean-ups
MAC_KEEP_SECONDS = 300     # copies newer than this are left alone ...
MAC_KEEP_NEWEST = 4        # ... and so are the newest few, whatever their age
_mac_tidy = {"next": 0.0, "folders": None, "refused": set(), "freed": 0, "told": 0.0}


def mac_wallpaper_copy_folders():
    """The folders where macOS keeps its copies of wallpaper pictures."""
    places = [Path.home() / "Library" / "Containers" / "com.apple.wallpaper.agent" / "Data"
              / "Library" / "Caches" / "com.apple.wallpaper.caches"]
    try:
        own = subprocess.run(["getconf", "DARWIN_USER_CACHE_DIR"], capture_output=True,
                             text=True, timeout=10).stdout.strip()
        if own:
            places.append(Path(own) / "com.apple.wallpaper.caches")
    except Exception:
        pass
    return [place / MAC_WALLPAPER_COPIES for place in places]


def tidy_mac_wallpaper_copies(force=False):
    """Delete macOS's old copies of earlier wallpapers. Returns the bytes freed.

    Only files are removed, only in the wallpaper service's folder of copies of
    still pictures, and never the newest few or any from the last five minutes,
    so the picture on screen keeps its copy. macOS makes a new copy whenever it
    needs one. Runs at most once a minute unless forced."""
    if not (IS_MAC and CFG["tidy_mac_wallpaper_cache"]):
        return 0
    now = time.time()
    if not force and now < _mac_tidy["next"]:
        return 0
    _mac_tidy["next"] = now + MAC_TIDY_EVERY
    if _mac_tidy["folders"] is None:
        _mac_tidy["folders"] = mac_wallpaper_copy_folders()
    freed = 0
    for folder in _mac_tidy["folders"]:
        if folder in _mac_tidy["refused"]:
            continue
        try:
            if not folder.is_dir():
                continue
            copies = []
            for path in folder.rglob("*"):
                try:
                    if path.is_file() and not path.is_symlink():
                        info = path.stat()
                        copies.append((info.st_mtime, info.st_size, path))
                except OSError:
                    continue
        except PermissionError as error:
            _mac_tidy["refused"].add(folder)  # macOS said no: do not keep asking
            log(f"not allowed to tidy macOS's wallpaper copies in {folder}: {error!r}")
            continue
        except OSError:
            continue
        copies.sort(reverse=True)  # newest first
        for when, size, path in copies[MAC_KEEP_NEWEST:]:
            if now - when < MAC_KEEP_SECONDS:
                continue
            try:
                path.unlink()
                freed += size
            except OSError:
                pass
    if freed:
        _mac_tidy["freed"] += freed
        if now - _mac_tidy["told"] > 3600:  # a line in the log at most once an hour
            _mac_tidy["told"] = now
            log(f"removed macOS's old wallpaper copies: {_mac_tidy['freed'] / 1e9:.1f} GB "
                "freed so far")
    return freed


MAP_FILES_KEPT = 8  # saved maps (and charts) of places shown before, newest kept


def tidy_saved_maps(keep=MAP_FILES_KEPT):
    """Keep the saved maps of the last few places and map styles, delete older ones.
    Each is several megabytes; a map used again is simply downloaded again."""
    for old in DATA_DIR.glob("chart_*.png"):  # the name an earlier version used
        try:
            old.unlink()
        except OSError:
            pass
    for pattern in ("basemap_*.png", "chart2_*.png"):
        saved = []
        for path in DATA_DIR.glob(pattern):
            try:
                saved.append((path.stat().st_mtime, path))
            except OSError:
                continue
        saved.sort(reverse=True)
        for _, path in saved[keep:]:
            for item in (path, path.with_suffix(".json")):
                try:
                    item.unlink()
                except OSError:
                    pass


def mark_used(path):
    """Note that a saved map was used just now, so it is among the last to go."""
    try:
        os.utime(path)
    except OSError:
        pass


_power = [0.0, False]  # when last checked, and the answer


def on_battery():
    """True when running on battery. Checked at most every 20 seconds."""
    if time.time() - _power[0] > 20:
        _power[0] = time.time()
        try:
            _power[1] = _on_battery_now()
        except Exception:
            _power[1] = False
    return _power[1]


def _on_battery_now():
    if IS_MAC:
        report = subprocess.run(["pmset", "-g", "batt"], capture_output=True, text=True,
                                timeout=10).stdout
        return "Battery Power" in report
    if not IS_WINDOWS:
        return False

    class PowerStatus(ctypes.Structure):
        _fields_ = [("ACLineStatus", ctypes.c_byte),
                    ("BatteryFlag", ctypes.c_byte),
                    ("BatteryLifePercent", ctypes.c_byte),
                    ("SystemStatusFlag", ctypes.c_byte),
                    ("BatteryLifeTime", ctypes.c_ulong),
                    ("BatteryFullLifeTime", ctypes.c_ulong)]

    status = PowerStatus()
    if not ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(status)):
        return False
    return status.ACLineStatus == 0


# ------------------------------------------- starting, stopping, autostart

def take_lock():
    """Claim the 'wallpaper is running' lock. None if another copy holds it.
    The lock lets go by itself when the process ends, however it ends."""
    handle = open(LOCK_FILE, "a+")
    try:
        if IS_WINDOWS:
            import msvcrt
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        handle.close()
        return None
    return handle


def is_running():
    handle = take_lock()
    if handle is None:
        return True
    handle.close()
    return False


def background_command():
    """The command that runs the wallpaper with no window."""
    python = Path(sys.executable)
    if IS_WINDOWS and python.with_name("pythonw.exe").exists():
        python = python.with_name("pythonw.exe")
    return [str(python), str(Path(__file__).resolve()), "--run"]


def start_background():
    """Start the wallpaper as its own background process. False if it already runs."""
    if is_running():
        return False
    options = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL,
               "stderr": subprocess.DEVNULL, "cwd": str(DATA_DIR)}
    if IS_WINDOWS:
        options["creationflags"] = 0x00000008 | 0x00000200  # detached, own process group
    else:
        options["start_new_session"] = True
    subprocess.Popen(background_command(), **options)
    return True


def stop_background():
    """Stop the running wallpaper. True if it stopped, False if none was running,
    None if it is still running and could not be stopped."""
    if not is_running():
        return False
    try:
        pid = int(PID_FILE.read_text().strip())
        if IS_WINDOWS:
            subprocess.run(["taskkill", "/PID", str(pid), "/F"], capture_output=True)
        else:
            os.kill(pid, signal.SIGTERM)
    except (OSError, ValueError):
        pass
    for _ in range(50):
        if not is_running():
            return True
        time.sleep(0.1)
    return None


AUTOSTART_NAME = "TransportFanatic"
MAC_AGENT = Path.home() / "Library" / "LaunchAgents" / "io.github.transportfanatic.plist"


def autostart_enabled():
    if IS_WINDOWS:
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                                r"Software\Microsoft\Windows\CurrentVersion\Run") as key:
                winreg.QueryValueEx(key, AUTOSTART_NAME)
            return True
        except OSError:
            return False
    return IS_MAC and MAC_AGENT.exists()


def set_autostart(on):
    """Start the wallpaper at login (or stop doing so)."""
    if IS_WINDOWS:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Run", 0,
                            winreg.KEY_SET_VALUE) as key:
            if on:
                winreg.SetValueEx(key, AUTOSTART_NAME, 0, winreg.REG_SZ,
                                  subprocess.list2cmdline(background_command()))
            else:
                try:
                    winreg.DeleteValue(key, AUTOSTART_NAME)
                except OSError:
                    pass
    elif IS_MAC:
        import plistlib
        if on:
            MAC_AGENT.parent.mkdir(parents=True, exist_ok=True)
            with open(MAC_AGENT, "wb") as f:
                plistlib.dump({"Label": MAC_AGENT.stem, "RunAtLoad": True,
                               "ProgramArguments": background_command()}, f)
        elif MAC_AGENT.exists():
            MAC_AGENT.unlink()
    else:
        raise OSError("starting at login is only set up for Windows and macOS")


# ----------------------------------------------------------------- the map

def merc_x(lon):
    """Longitude -> 0..1 across the Web Mercator world."""
    return (lon + 180.0) / 360.0


def merc_y(lat):
    """Latitude -> 0..1 down the Web Mercator world."""
    s = math.sin(math.radians(lat))
    return 0.5 - math.log((1 + s) / (1 - s)) / (4 * math.pi)


def merc_lat(y):
    return math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * y))))


class View:
    """The chosen area, widened or heightened to fill the screen exactly."""

    def __init__(self, area, width, height):
        south, west, north, east = area
        x0, x1 = merc_x(west), merc_x(east)
        y0, y1 = merc_y(north), merc_y(south)
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        w, h = x1 - x0, y1 - y0
        if w / h < width / height:
            w = h * width / height
        else:
            h = w * height / width
        self.x0, self.y0 = cx - w / 2, cy - h / 2
        self.w, self.h = w, h
        self.width, self.height = width, height

    def to_pixel(self, lat, lon):
        px = (merc_x(lon) - self.x0) / self.w * self.width
        py = (merc_y(lat) - self.y0) / self.h * self.height
        return px, py

    def bounds(self):
        """(south, west, north, east) of everything on screen."""
        west = self.x0 * 360 - 180
        east = (self.x0 + self.w) * 360 - 180
        return merc_lat(self.y0 + self.h), west, merc_lat(self.y0), east


def view_tag(view):
    tag = "_".join(f"{v:.4f}" for v in (view.x0 * 1000, view.y0 * 1000, view.w * 1000))
    return f"{tag}_{view.width}x{view.height}"


def tile_mosaic(view, url, overlay=False):
    """Download the map tiles covering the view and trim them to the screen.

    overlay=True is for see-through layers: tiles that do not exist are skipped.
    """
    # Pick the zoom whose tiles are about as sharp as the screen, as far as this
    # map goes.
    finest = min([style.get("zoom", 15) for style in MAPS.values() if style["url"] == url] or [15])
    zoom = max(1, min(finest, math.ceil(math.log2(view.width / (view.w * 256)))))
    while True:
        n = 2 ** zoom
        tx0, tx1 = int(view.x0 * n), int((view.x0 + view.w) * n)
        ty0, ty1 = int(view.y0 * n), int((view.y0 + view.h) * n)
        if (tx1 - tx0 + 1) * (ty1 - ty0 + 1) <= 150 or zoom == 1:  # stay polite
            break
        zoom -= 1

    mode = "RGBA" if overlay else "RGB"
    canvas = Image.new(mode, ((tx1 - tx0 + 1) * 256, (ty1 - ty0 + 1) * 256))
    missing = 0
    for tx in range(tx0, tx1 + 1):
        for ty in range(ty0, ty1 + 1):
            if not 0 <= ty < n:  # above or below the top of the map: nothing there
                continue
            address = url.format(z=zoom, x=tx % n, y=ty)
            try:
                try:
                    data = download(address)
                except Exception:
                    time.sleep(2)
                    data = download(address)  # one retry, then give up for now
                tile = Image.open(io.BytesIO(data)).convert(mode)
                canvas.paste(tile, ((tx - tx0) * 256, (ty - ty0) * 256))
            except Exception:
                if not overlay:
                    raise
                missing += 1
            time.sleep(0.1)
    if overlay and missing:  # empty sea still answers with a blank tile, so this is a fault
        raise OSError(f"{missing} tiles could not be fetched")

    left = (view.x0 * n - tx0) * 256
    top = (view.y0 * n - ty0) * 256
    box = (left, top, left + view.w * n * 256, top + view.h * n * 256)
    crop = canvas.crop(tuple(round(v) for v in box))
    return crop.resize((view.width, view.height), Image.LANCZOS)


def wms_picture(template, view, layers, size=None):
    """One see-through chart picture for exactly the area on screen."""
    half = 20037508.342789244  # half the width of the Web Mercator world, in metres
    bbox = ((view.x0 * 2 - 1) * half, (1 - 2 * (view.y0 + view.h)) * half,
            ((view.x0 + view.w) * 2 - 1) * half, (1 - 2 * view.y0) * half)
    if size is None:  # the services refuse very large pictures
        shrink = min(1.0, 2560 / max(view.width, view.height))
        size = max(1, round(view.width * shrink)), max(1, round(view.height * shrink))
    address = template.format(layers=layers, bbox=",".join(f"{v:.2f}" for v in bbox),
                              width=size[0], height=size[1])
    return Image.open(io.BytesIO(download(address, timeout=90))).convert("RGBA")


def to_screen(view, picture, how=Image.LANCZOS):
    if picture.size == (view.width, view.height):
        return picture
    return picture.resize((view.width, view.height), how)


def covered(view, template, layer):
    """Does this chart service have anything to show for the area on screen?"""
    probe = wms_picture(template, view, layer,
                        size=(256, max(16, round(256 * view.height / view.width))))
    solid = sum(probe.getchannel("A").histogram()[128:])
    return solid >= probe.width * probe.height * 0.01


def blue_tables(depth_at):
    """Lookup tables turning a hue (0-255) into calm blues that darken with depth.
    depth_at(hue) says how deep that hue is, from 0 (shallow) to 1 (deep)."""
    shallow, middle, deep = (206, 232, 242), (128, 182, 216), (52, 96, 150)
    tables = [[], [], []]
    for h in range(256):
        t = depth_at(h)
        lo, hi, part = (shallow, middle, t * 2) if t < 0.5 else (middle, deep, t * 2 - 1)
        for channel in range(3):
            tables[channel].append(round(lo[channel] + (hi[channel] - lo[channel]) * part))
    return tables


def calm_depths(picture):
    """Recolour EMODnet's rainbow depth picture as blues that darken with depth."""
    red, green, blue, alpha = picture.split()
    hue, _, value = Image.merge("RGB", (red, green, blue)).convert("HSV").split()
    # hue runs from red (shallow) round to blue (deep)
    tables = blue_tables(lambda h: min(1.0, h / 170) if h <= 212 else 0.0)
    shade = value.point([210 + v * 45 // 255 for v in range(256)])  # keep a hint of seabed relief
    bands = [ImageChops.multiply(hue.point(table), shade) for table in tables]
    return Image.merge("RGBA", bands + [alpha])


def emodnet_depths(view):
    picture = wms_picture(EMODNET_WMS, view, "emodnet:mean_multicolour")
    if CFG["chart_depth_style"] != "rainbow":
        picture = calm_depths(picture)
    return to_screen(view, picture)


def gebco_depths(view):
    """Sea depths anywhere in the world, from the GEBCO grid.

    GEBCO's picture covers the land as well, in greens and browns, so the sea
    is picked out by its colour (mint through to deep blue). The grid is coarse,
    about 450 m a square, so it is fetched small and smoothed up to the screen."""
    squares = view.w * 360 * 240  # grid squares across the screen
    width = int(min(view.width, 2048, max(256, squares * 2)))
    height = max(16, round(width * view.height / view.width))
    picture = wms_picture(GEBCO_WMS, view, "GEBCO_LATEST_2", size=(width, height)).convert("RGB")
    hue = picture.convert("HSV").split()[0]
    sea = hue.point([255 if 103 <= h <= 185 else 0 for h in range(256)])
    sea = sea.filter(ImageFilter.MinFilter(3))  # stay a square clear of the coast
    if CFG["chart_depth_style"] == "rainbow":
        bands = list(picture.split())
    else:
        bands = [hue.point(table) for table in
                 blue_tables(lambda h: min(1.0, max(0.0, (h - 106) / 40)))]
    bands = [to_screen(view, band, Image.BICUBIC) for band in bands + [sea]]
    grown = view.width / width
    if grown > 1.5:  # hide the squares
        bands = [band.filter(ImageFilter.GaussianBlur(grown)) for band in bands]
    return Image.merge("RGBA", bands)


def chart_overlays(view):
    """The nautical chart layers for the area on screen.

    Returns (see-through pictures to lay over the land map, credits, complete).
    complete is False when something could not be fetched and is worth another try."""
    colours, contours = CFG["chart_depth_colours"], CFG["chart_depth_contours"]
    seamarks = CFG["chart_seamarks"]
    overlays, credits, problems = [], [], []

    def add(name, make, credit):
        try:
            overlays.append(to_screen(view, make()))
        except Exception as error:
            log(f"chart layer '{name}' not added this time: {error!r}")
            problems.append(name)
            return
        if credit not in credits:
            credits.append(credit)

    source = CFG["charts"]
    if source == "auto":  # the most detailed chart that covers this place
        source = "gebco"
        for name, template, layer in (("noaa", NOAA_WMS, "2"),
                                      ("emodnet", EMODNET_WMS, "emodnet:mean_multicolour")):
            try:
                if covered(view, template, layer):
                    source = name
                    break
            except Exception as error:
                log(f"could not ask {name} whether it covers this area: {error!r}")
                problems.append(name)

    if source == "noaa":
        # NOAA's chart groups: 2 depths, 3 seabed and obstructions, 4 traffic routes,
        # 6 buoys, beacons and lights, 7 services. (1 is the land; 5, special areas,
        # is left out because its hatching buries everything else.)
        layers = (["2", "3"] if colours or contours else []) + (["4", "6", "7"] if seamarks else [])
        add("NOAA chart", lambda: wms_picture(NOAA_WMS, view, ",".join(layers)),
            "charts: NOAA ENC")
        seamarks = False  # already on NOAA's chart
    elif source == "emodnet":
        if colours:
            add("depth colours", lambda: emodnet_depths(view), "depths © EMODnet Bathymetry")
        if contours:
            add("depth contours", lambda: wms_picture(EMODNET_WMS, view, "emodnet:contours"),
                "depths © EMODnet Bathymetry")
    elif colours:
        add("depth colours", lambda: gebco_depths(view), "depths: GEBCO Grid")
    if seamarks:
        add("seamarks", lambda: tile_mosaic(view, SEAMARK_URL, overlay=True),
            "seamarks © OpenSeaMap")
    return overlays, credits, not problems


def build_land_map(view):
    """The land map. Downloaded once and kept on disk for every later start."""
    style = CFG["map_style"]
    cache = DATA_DIR / f"basemap_{style}_{view_tag(view)}.png"
    if cache.exists():
        try:
            land = Image.open(cache).convert("RGB")
            mark_used(cache)
            return land
        except Exception:
            pass  # cut short while being written: download it again
    crop = tile_mosaic(view, MAPS[style]["url"])
    if style == "dark":  # invert the greyscale map, then tint it navy
        grey = ImageOps.autocontrast(ImageOps.invert(crop.convert("L")), cutoff=1)
        crop = ImageOps.colorize(grey, NAVY, (150, 175, 200)).convert("RGB")
    elif style == "light":  # the greyscale map, lifted into pale greys
        grey = ImageOps.autocontrast(crop.convert("L"), cutoff=1)
        crop = ImageOps.colorize(grey, (118, 128, 140), (250, 251, 252)).convert("RGB")
    spare = cache.with_suffix(f".{threading.get_ident()}.tmp")
    crop.save(spare, "PNG")
    os.replace(spare, cache)  # never leaves a half-written map behind
    return crop


def names_over_water(land, layer):
    """The lettering the land map put over the sea and the chart then covered:
    the ends of town and island names that run out past the coast. Returned as a
    see-through picture to lay back on top of the chart.

    It is found by colour. On a drawn map the sea is one flat colour, and a map
    gives its lettering a rim on the other side of that colour (pale round dark
    letters) so it can be read over anything. A ferry line or a border has no
    rim and stays hidden. Photographs and maps with seabed relief have no flat
    sea, and nothing written on it either: None."""
    under = layer.getchannel("A").point(lambda a: 255 if a > 200 else 0)
    hidden = under.histogram()[255]
    if not hidden:
        return None
    sea = tuple(max(range(256), key=band.histogram(mask=under).__getitem__)
                for band in land.split())
    flat = Image.new("RGB", land.size, sea)
    red, green, blue = ImageChops.difference(land, flat).split()
    apart = ImageChops.lighter(ImageChops.lighter(red, green), blue)  # how unlike the sea
    if sum(apart.histogram(mask=under)[:10]) < hidden * 0.6:
        return None
    # Everything standing in the water: not sea-coloured, and not part of the land,
    # which is whatever is too big to be a line of lettering.
    drawn = apart.point(lambda d: 255 if d >= 10 else 0)
    shore = drawn
    for _ in range(6):
        shore = shore.filter(ImageFilter.MinFilter(5))
    for _ in range(7):
        shore = shore.filter(ImageFilter.MaxFilter(5))
    afloat = ImageChops.subtract(drawn, shore)

    def most(picture):  # the largest value that more than a few stray pixels reach
        counts, few, top = picture.histogram(), land.width * land.height // 5000, 255
        while top > 0 and sum(counts[top:]) < few:
            top -= 1
        return top
    grey, grey_sea = land.convert("L"), flat.convert("L")
    darker, paler = ImageChops.subtract(grey_sea, grey), ImageChops.subtract(grey, grey_sea)
    ink, rim = (darker, paler) if most(darker) >= most(paler) else (paler, darker)
    ink_top, rim_top = most(ink), most(rim)
    if ink_top < 60 or rim_top < 12:
        return None
    strokes = ImageChops.multiply(ink.point(lambda d: 255 if d >= ink_top * 0.25 else 0), afloat)
    rims = rim.point(lambda d: 255 if d >= max(12, rim_top * 0.5) else 0)
    strokes = ImageChops.multiply(strokes, rims.filter(ImageFilter.MaxFilter(5)))
    # Place names only, not the names of ferry routes and borders, which would be
    # left floating without their lines. On a map in colour those are written in
    # colour and places in black or grey. A grey map cannot tell them apart that
    # way, so there only names within reach of the land (where the chart is not)
    # come back.
    if CFG["map_style"] in ("dark", "light"):
        small = ImageChops.invert(under).resize((max(1, land.width // 8),
                                                 max(1, land.height // 8)))
        places = small.filter(ImageFilter.MaxFilter(21)).resize(land.size)
        places = places.point(lambda v: 255 if v > 127 else 0)
    else:
        places = land.convert("HSV").getchannel("S").point(lambda s: 255 if s < 60 else 0)
    strokes = ImageChops.multiply(strokes, places)
    # Each letter comes back with its rim. So does the land right beside it, where
    # a chart that spills over the coast has taken the next letter of the name.
    letters = strokes.filter(ImageFilter.MaxFilter(5))
    beside = letters.filter(ImageFilter.MaxFilter(9)).filter(ImageFilter.MaxFilter(9))
    letters = ImageChops.lighter(letters, ImageChops.multiply(beside, shore))
    # Faint pixels, the soft edges of the letters, come back faintly.
    letters = ImageChops.multiply(letters, apart.point(lambda d: max(0, min(255, (d - 14) * 6))))
    names = land.convert("RGBA")
    names.putalpha(ImageChops.multiply(letters, under))
    return names


def build_basemap(view):
    """Land map with the nautical chart laid over the sea.

    Returns (picture, credits, complete). The finished picture is kept on disk, so
    the chart services are asked once per place, not at every start."""
    settings = CFG  # to notice if the settings change while the charts download
    land = build_land_map(view)
    credits = [MAPS[CFG["map_style"]]["credit"]]
    wanted = "".join(letter for letter, key in (("d", "chart_depth_colours"),
                                                ("c", "chart_depth_contours"),
                                                ("s", "chart_seamarks")) if CFG[key])
    if CFG["charts"] == "off" or not wanted:
        return land, credits, True
    name = (f"chart2_{CFG['map_style']}_{CFG['charts']}_{wanted}_{CFG['chart_depth_style']}"
            f"_{view_tag(view)}")
    cache, note = DATA_DIR / f"{name}.png", DATA_DIR / f"{name}.json"
    if cache.exists() and note.exists():
        try:
            found = (Image.open(cache).convert("RGB"),
                     credits + json.loads(note.read_text("utf-8")), True)
            mark_used(cache)
            return found
        except Exception:
            pass  # damaged files: build it again

    overlays, chart_credits, complete = chart_overlays(view)
    layer = Image.new("RGBA", land.size, (0, 0, 0, 0))
    for overlay in overlays:
        layer = Image.alpha_composite(layer, overlay)
    chart = Image.alpha_composite(land.convert("RGBA"), layer)
    names = names_over_water(land, layer)
    if names:
        chart = Image.alpha_composite(chart, names)
    chart = chart.convert("RGB")
    if complete and CFG is settings:  # otherwise the missing layers are tried again later
        chart.save(cache)
        note.write_text(json.dumps(chart_credits), "utf-8")
    return chart, credits + chart_credits, complete


def dimmed(image):
    if CFG["map_brightness"] == 1.0:
        return image
    return ImageEnhance.Brightness(image).enhance(CFG["map_brightness"])


# ------------------------------------------------------------------- flags

_flags = {}


def flag_for(mmsi, height):
    """Small flag image for the ship's country of registration, or None."""
    return flag_image(MID_TO_COUNTRY.get(str(mmsi).zfill(9)[:3]), height)


def flag_image(country, height):
    """Small flag image for a two-letter country code, or None."""
    if not country:
        return None
    key = (country, height)
    if key in _flags:
        return _flags[key]
    flag = None
    path = FLAG_DIR / f"{country}.png"
    try:
        if not path.exists():
            for url in FLAG_URLS:
                try:
                    data = download(url.format(cc=country, CC=country.upper()), timeout=8)
                    Image.open(io.BytesIO(data)).verify()
                    path.write_bytes(data)
                    break
                except Exception:
                    continue
        if path.exists():
            flag = Image.open(path).convert("RGBA")
            flag = flag.resize((max(1, round(flag.width * height / flag.height)), height),
                               Image.LANCZOS)
    except Exception as error:
        log(f"flag {country} failed: {error!r}")
    _flags[key] = flag  # a miss is remembered until the next start
    return flag


# ------------------------------------------------------------------ planes

# flight number -> {"from": origin country code or "", "to": destination country code
# or "", "from_city", "from_code", "to_city", "to_code", "airline", "at": when looked up}
ROUTES = {}
PLANE_COLOUR = (255, 205, 60)  # the one colour, when planes are not coloured by anything
NO_READING = (200, 206, 214)   # a plane that does not say its height or speed


def _mirrored(half):
    """A whole outline from its right half (nose first, tail last, on the centre line)."""
    return tuple(half) + tuple((-x, y) for x, y in reversed(half) if x != 0)


# Each kind of aircraft: its outline (nose up, about -1 to 1 across) as parts,
# its size compared with an airliner, its colour when coloured by type, and its
# name in the colour key. Parts are ("poly", points), ("line", points, width)
# or ("ring", radius).
PLANE_KINDS = {
    "airliner": {"size": 1.0, "colour": (255, 205, 60), "label": "Airliner", "parts": (
        ("poly", _mirrored(((0, -1.0), (0.17, -0.4), (1.0, 0.25), (1.0, 0.45), (0.17, 0.2),
                            (0.13, 0.7), (0.45, 0.95), (0.45, 1.08), (0, 0.92)))),)},
    "bizjet": {"size": 0.8, "colour": (255, 140, 200), "label": "Business jet", "parts": (
        ("poly", _mirrored(((0, -1.0), (0.1, -0.6), (0.12, -0.05), (0.75, 0.3), (0.75, 0.42),
                            (0.12, 0.28), (0.18, 0.55), (0.18, 0.72), (0.1, 0.72),
                            (0.1, 0.82), (0.42, 0.95), (0.42, 1.05), (0, 0.98)))),)},
    "turboprop": {"size": 0.9, "colour": (90, 220, 170), "label": "Turboprop", "parts": (
        ("poly", _mirrored(((0, -1.0), (0.1, -0.88), (0.1, -0.22), (1.0, -0.15), (1.0, 0.04),
                            (0.1, 0.08), (0.07, 0.72), (0.38, 0.8), (0.38, 0.93), (0, 0.9)))),
        ("poly", ((0.3, -0.55), (0.43, -0.55), (0.43, 0.15), (0.3, 0.15))),
        ("poly", ((-0.3, -0.55), (-0.43, -0.55), (-0.43, 0.15), (-0.3, 0.15))),
        ("line", ((0.2, -0.6), (0.53, -0.6)), 0.09),
        ("line", ((-0.2, -0.6), (-0.53, -0.6)), 0.09))},
    "prop": {"size": 0.85, "colour": (120, 200, 255), "label": "Light plane", "parts": (
        ("poly", _mirrored(((0, -0.85), (0.11, -0.8), (0.11, -0.4), (0.95, -0.35), (0.95, -0.12),
                            (0.11, -0.1), (0.06, 0.68), (0.36, 0.74), (0.36, 0.88), (0, 0.86)))),
        ("line", ((-0.32, -0.95), (0.32, -0.95)), 0.1))},
    "helicopter": {"size": 0.85, "colour": (190, 150, 255), "label": "Helicopter", "parts": (
        ("poly", _mirrored(((0, -0.55), (0.24, -0.42), (0.28, 0.02), (0.1, 0.3), (0.05, 0.95),
                            (0.22, 0.98), (0.22, 1.1), (0, 1.1)))),
        ("line", ((-0.72, -0.72), (0.72, 0.72)), 0.09),
        ("line", ((-0.72, 0.72), (0.72, -0.72)), 0.09),
        ("ring", 1.0))},
    "fighter": {"size": 0.85, "colour": (255, 110, 90), "label": "Military jet", "parts": (
        ("poly", _mirrored(((0, -1.1), (0.09, -0.6), (0.13, 0.05), (0.78, 0.55), (0.78, 0.7),
                            (0.13, 0.62), (0.34, 0.95), (0.34, 1.05), (0, 0.92)))),)},
    "glider": {"size": 0.85, "colour": (240, 240, 240), "label": "Glider", "parts": (
        ("poly", _mirrored(((0, -0.7), (0.05, -0.55), (0.05, -0.26), (1.3, -0.2), (1.3, -0.11),
                            (0.05, -0.08), (0.03, 0.72), (0.3, 0.76), (0.3, 0.86), (0, 0.84)))),)},
}

# Aircraft type codes (the ICAO designators the feeds send) that say more than the
# broadcast size class: a twin turboprop and a business jet are both "small" there.
HELICOPTER_TYPES = set(
    "R22 R44 R66 EC20 EC25 EC30 EC35 EC45 EC55 EC75 AS32 AS35 AS50 AS55 AS65 B06 B06T B105 "
    "B212 B222 B230 B407 B412 B427 B429 B430 B505 BK17 H47 H53 H60 H64 H500 MD52 MD60 A109 "
    "A119 A129 A139 A149 A169 A189 AW09 S61 S76 S92 UH1 UH60 CH47 G2CA H269 EXPL NH90".split())
TURBOPROP_TYPES = set(
    "AT43 AT44 AT45 AT46 AT72 AT73 AT75 AT76 DH8A DH8B DH8C DH8D DHC6 DHC7 B190 B350 BE20 "
    "BE30 BE9L BE9T BE10 C208 C212 C295 CN35 C30J C130 C160 E110 E120 F27 F50 JS31 JS32 JS41 "
    "L410 PC12 PC6T PC7 PC9 PC21 P180 SF34 SW4 TBM7 TBM8 TBM9 M600 P46T KODI C425 C441 AN26 "
    "AN24 AN12 SB20 D228 D328 AT8T AT6T AT5T AT3T T6 P3 E2 C27J A400 MU2 DHC2T DHC3T AN32 "
    "Y12 L159 C2 BE99 PAY1 PAY2 PAY3 PAY4 SW3 E121 PA42 C406 C404T".split())
BIZJET_TYPES = set(
    "C25A C25B C25C C25M C500 C501 C510 C525 C526 C550 C551 C55B C560 C56X C650 C680 C68A C700 "
    "C750 CL30 CL35 CL60 GLEX GL5T GL7T GL8T GLF2 GLF3 GLF4 GLF5 GLF6 G150 G200 G280 GALX LJ24 "
    "LJ25 LJ31 LJ35 LJ40 LJ45 LJ55 LJ60 LJ70 LJ75 E50P E55P E545 E550 FA10 FA20 FA50 FA5X FA6X "
    "FA7X FA8X F900 F2TH H25A H25B H25C PC24 HDJT SF50 BE40 PRM1 EA50 ASTR WW24 E35L".split())
FIGHTER_TYPES = set(
    "F5 F14 F15 F16 F18 F22 F35 FA18 F4 A10 T38 T45 HAWK EUFI TOR RFAL M2000 MG29 SU27 SU30 "
    "L39 ALPJ HUNT F117 B1 B2 B52 AV8B JAGR GRIF".split())
GLIDER_TYPES = set("GLID ASK21 ASW27 DG80 DUO LS4 LS8 ARCP".split())

# Colours along a scale, low to high: (value, colour) stops.
ALTITUDE_SCALE = ((0, (255, 120, 50)), (4000, (255, 190, 60)), (10000, (190, 225, 70)),
                  (20000, (70, 210, 150)), (30000, (60, 170, 255)), (40000, (175, 120, 255)))
SPEED_SCALE = ((0, (255, 120, 50)), (100, (255, 190, 60)), (200, (190, 225, 70)),
               (300, (70, 210, 150)), (420, (60, 170, 255)), (520, (175, 120, 255)))


def plane_kind(category, type_code, speed=0, altitude=None):
    """What sort of aircraft it is, from the size class it broadcasts ("A1" light,
    "A3" large, "A7" helicopter...) and its type code ("C172", "B738")."""
    category, code = (category or "").upper(), (type_code or "").upper()
    if category == "A7" or code in HELICOPTER_TYPES:
        return "helicopter"
    if category == "B1" or code in GLIDER_TYPES:
        return "glider"
    if category == "A6" or code in FIGHTER_TYPES:
        return "fighter"
    if code in BIZJET_TYPES:
        return "bizjet"
    if code in TURBOPROP_TYPES:
        return "turboprop"
    if category in ("A3", "A4", "A5"):
        return "airliner"
    if category in ("A1", "B2", "B4", "B6"):  # light plane, balloon, ultralight, drone
        return "prop"
    if category == "A2":  # small: a twin turboprop or a business jet
        return "bizjet" if (speed or 0) > 300 else "turboprop"
    # No size class at all: a slow plane low down is a light one.
    if speed and speed < 180 and (altitude is None or altitude < 15000):
        return "prop"
    return "airliner"


def along(scale, value):
    """The colour at this value on a colour scale, blended between its stops."""
    if value <= scale[0][0]:
        return scale[0][1]
    for (low, one), (high, two) in zip(scale, scale[1:]):
        if value <= high:
            share = (value - low) / (high - low)
            return tuple(round(a + (b - a) * share) for a, b in zip(one, two))
    return scale[-1][1]


def plane_colour(plane):
    by = CFG["plane_colour_by"]
    if by == "altitude":
        altitude = plane.get("alt")
        return NO_READING if altitude is None else along(ALTITUDE_SCALE, altitude)
    if by == "speed":
        return along(SPEED_SCALE, plane["speed"]) if plane.get("speed") else NO_READING
    if by == "type":
        return PLANE_KINDS[plane_shape(plane)]["colour"]
    return PLANE_COLOUR


def plane_shape(plane):
    """The kind whose outline is drawn: the plane's own, or the airliner for all."""
    if not CFG["plane_icons_by_type"]:
        return "airliner"
    return plane.get("kind") if plane.get("kind") in PLANE_KINDS else "airliner"


def draw_plane_icon(draw, kind, x, y, size, heading, fill, outline, line):
    """One aircraft outline, centred on (x, y), nose along the heading."""
    a = math.radians(heading or 0)
    cos, sin = math.cos(a), math.sin(a)

    def point(px, py):
        return x + size * (px * cos - py * sin), y + size * (px * sin + py * cos)
    for part in PLANE_KINDS[kind]["parts"]:
        if part[0] == "poly":
            draw.polygon([point(px, py) for px, py in part[1]], fill=fill, outline=outline)
        elif part[0] == "line":
            width = max(1, round(size * part[2]))
            ends = [point(px, py) for px, py in part[1]]
            draw.line(ends, fill=outline, width=width + 2 * line)
            draw.line(ends, fill=fill, width=width)
        else:  # the rotor disc of a helicopter, a faint ring
            r = size * part[1]
            draw.ellipse([x - r, y - r, x + r, y + r], outline=fill[:3] + (fill[3] // 2,),
                         width=max(1, line))


def ask_plane_sources(lat, lon, nm):
    """The reply of the first plane source that answers, starting with the one
    that answered last time. If none does, the first one's error is raised."""
    first_error = None
    for step in range(len(PLANE_SOURCES)):
        which = (PLANE_SOURCE[0] + step) % len(PLANE_SOURCES)
        name, url = PLANE_SOURCES[which]
        try:
            reply = json.loads(download(url.format(lat=lat, lon=lon, nm=nm), timeout=12))
        except Exception as error:
            first_error = first_error or error
            continue
        if which != PLANE_SOURCE[0]:
            log(f"{PLANE_SOURCES[PLANE_SOURCE[0]][0]} is not answering: planes now from {name}")
            PLANE_SOURCE[0] = which
        return reply
    raise first_error


def fetch_planes(view):
    """Aircraft currently in the air over the area on screen."""
    south, west, north, east = view.bounds()
    lat, lon = (south + north) / 2, (west + east) / 2
    # distance from the centre to a corner, in nautical miles
    reach = 60 * math.hypot(north - lat, (east - lon) * math.cos(math.radians(lat)))
    reply = ask_plane_sources(lat, lon, min(250, math.ceil(reach * 1.05)))
    planes = []
    for craft in reply.get("ac") or []:
        if craft.get("lat") is None or craft.get("lon") is None:
            continue
        if craft.get("alt_baro") == "ground" or (craft.get("seen_pos") or 0) > 30:
            continue
        if not (south <= craft["lat"] <= north and west <= craft["lon"] <= east):
            continue
        track = craft.get("track")
        altitude = craft.get("alt_baro")
        if not isinstance(altitude, (int, float)):
            altitude = craft.get("alt_geom")
        altitude = round(altitude) if isinstance(altitude, (int, float)) else None
        code = (craft.get("t") or "").strip().upper()
        speed = craft.get("gs") or 0
        planes.append({"call": (craft.get("flight") or "").strip().upper(),
                       "type": code,
                       "reg": (craft.get("r") or "").strip().upper(),
                       "desc": (craft.get("desc") or "").strip(),
                       "hex": (craft.get("hex") or "").strip().lstrip("~").upper(),
                       "kind": plane_kind(craft.get("category"), code, speed, altitude),
                       "alt": altitude,
                       "lat": craft["lat"], "lon": craft["lon"],
                       "track": track if track is not None else craft.get("true_heading"),
                       "speed": speed})
    return planes


def moved(plane, seconds):
    """Where the plane should be now, carried along its course at its own speed."""
    if not plane["speed"] or plane["track"] is None or seconds <= 0:
        return plane
    miles = plane["speed"] * min(seconds, 90) / 3600  # nautical miles flown since the fix
    a = math.radians(plane["track"])
    return dict(plane, lat=plane["lat"] + miles * math.cos(a) / 60,
                lon=plane["lon"] + miles * math.sin(a) / (60 * math.cos(math.radians(plane["lat"]))))


def route_details(call):
    """Where a flight number usually flies from and to: {"from", "to"} (country
    codes, "" if not known), the airports' towns and codes, and the airline."""
    try:
        reply = json.loads(download(ROUTE_URL.format(call=urllib.parse.quote(call)), timeout=10))
    except urllib.error.HTTPError as error:
        if error.code in (400, 404):  # unknown flight number
            reply = {}
        else:
            raise
    route = reply.get("response")
    route = (route.get("flightroute") if isinstance(route, dict) else None) or {}
    found = {}
    for end, key in (("origin", "from"), ("destination", "to")):
        airport = route.get(end) or {}
        found[key] = (airport.get("country_iso_name") or "").lower()
        found[key + "_city"] = airport.get("municipality") or airport.get("name") or ""
        found[key + "_code"] = airport.get("iata_code") or airport.get("icao_code") or ""
    found["airline"] = (route.get("airline") or {}).get("name") or ""
    return found


def lookup_route(call):
    """(origin country code, destination country code) for a flight number; each is
    "" if it is not known."""
    found = route_details(call)
    return found["from"], found["to"]


def thousands(number):
    return f"{round(number):,}"


def plane_name(plane):
    """What a plane is called: its call sign, else its registration, else its address."""
    return plane.get("call") or plane.get("reg") or (f"ICAO {plane['hex']}" if plane.get("hex") else "")


def route_flags_wanted(route):
    """Whether this flight's from and to flags go on its label, as the settings say."""
    wanted = CFG["plane_route_flags"]
    if wanted == "off":
        return False
    if wanted == "international":
        return bool(route.get("from") and route.get("to") and route["from"] != route["to"])
    return True


def plane_label(plane):
    """The words on a plane's label on the map, as chosen in the settings."""
    words = []
    if CFG["plane_label_callsign"] and plane.get("call"):
        words.append(plane["call"])
    if CFG["plane_label_type"] and plane.get("type"):
        words.append(plane["type"])
    if (CFG["plane_label_registration"] and plane.get("reg")
            and not (CFG["plane_label_callsign"] and plane["reg"] == plane.get("call"))):
        words.append(plane["reg"])  # a private plane's call sign is often its registration
    if CFG["plane_label_altitude"] and plane.get("alt") is not None:
        words.append(f"{thousands(plane['alt'])} ft")
    if CFG["plane_label_speed"] and plane.get("speed"):
        words.append(f"{round(plane['speed'])} kt")
    return "  ".join(words)


def draw_planes(layer, view, planes, scale, avoid=()):
    """Draw see-through aircraft, each in the shape of its kind and the colour of
    its height (or speed), with a label: whatever the settings ask for, and where
    it is flying from and to: the flag of the country it left, an arrow, the flag
    of the country it is bound for. Labels keep off the boxes in `avoid` (the
    footer and the list) and off each other. Returns where the labels went."""
    draw = ImageDraw.Draw(layer)
    alpha = max(30, min(255, round(255 * CFG["plane_opacity"])))
    font = load_font(round(12 * scale), bold=True)
    pad = round(4 * scale)
    flag_h = round(10 * scale)
    line = max(1, round(scale))
    labelled = []  # where labels have gone, so no two are laid over each other
    blocked = list(avoid)
    # The planes in the list, then the lowest, choose their label spots first.
    listed = {id(plane) for plane in planes_to_list(view, planes)}
    planes = sorted(planes, key=lambda p: (id(p) not in listed, p.get("alt") or 0))
    for plane in planes:
        x, y = view.to_pixel(plane["lat"], plane["lon"])
        if not (0 <= x <= view.width and 0 <= y <= view.height):
            continue
        kind = plane_shape(plane)
        size = 11 * scale * CFG["plane_size"] / 100 * PLANE_KINDS[kind]["size"]
        draw_plane_icon(draw, kind, x, y, size, plane.get("track"), plane_colour(plane) + (alpha,),
                        OUTLINE + (alpha,), line)

        route = ROUTES.get(plane.get("call"), {})
        origin = flag = None
        if route_flags_wanted(route):
            origin = flag_image(route.get("from"), flag_h)
            flag = flag_image(route.get("to"), flag_h)
        text = plane_label(plane)
        if not text and not flag and not origin:
            continue
        text_w = round(draw.textlength(text, font=font)) if text else 0
        arrow_w = round(9 * scale) if origin or flag else 0  # the arrow between the flags
        flags_w = ((origin.width + pad if origin else 0) + arrow_w
                   + (pad + flag.width if flag else 0))
        w = pad + text_w + (pad if text and flags_w else 0) + flags_w + pad
        h = round(12 * scale) + pad * 2
        reach = max(size, 6 * scale)
        # Right of the plane, else left of it; where both would cover another
        # plane's label (a busy airfield), this plane goes without one.
        top = round(y - h / 2)
        for left in (round(x + reach + pad), round(x - reach - pad - w)):
            box = (left, top, left + w, top + h)
            if (box[2] <= view.width and box[0] >= 0 and not overlaps(box, labelled)
                    and not overlaps(box, blocked)):
                break
        else:
            continue
        labelled.append(box)
        draw.rounded_rectangle((left, top, left + w, top + h), radius=pad,
                               fill=PLATE_FILL[:3] + (round(alpha * 0.8),))
        if text:
            draw.text((left + pad, top + h / 2), text, font=font,
                      fill=PLATE_TEXT + (min(255, alpha + 60),), anchor="lm")
        strength = min(255, alpha + 60)
        at = left + w - pad - flags_w
        for picture in (origin, "arrow", flag):
            if picture == "arrow":
                if arrow_w:  # drawn, not typed, so it looks the same with any font
                    mid, tip = top + h / 2, at + arrow_w
                    head = round(3 * scale)
                    stroke = max(1, round(1.4 * scale))
                    colour = PLATE_TEXT + (strength,)
                    draw.line([(at, mid), (tip, mid)], fill=colour, width=stroke)
                    draw.line([(tip - head, mid - head), (tip, mid), (tip - head, mid + head)],
                              fill=colour, width=stroke)
                    at += arrow_w + pad
            elif picture:
                faded = picture.copy()
                faded.putalpha(faded.getchannel("A").point(lambda v: v * strength // 255))
                layer.paste(faded, (at, top + (h - picture.height) // 2))
                at += picture.width + pad
    return labelled


def planes_to_list(view, planes):
    """The planes for the list bottom right, picked as the settings say."""
    count = CFG["plane_list"]
    if not count or not CFG["planes"]:
        return []
    middle = (view.width / 2, view.height / 2)
    inside = []
    for plane in planes:
        x, y = view.to_pixel(plane["lat"], plane["lon"])
        if 0 <= x <= view.width and 0 <= y <= view.height:
            inside.append((math.hypot(x - middle[0], y - middle[1]), plane))
    order = CFG["plane_list_order"]
    if order == "lowest":
        key = lambda item: (item[1].get("alt") is None, item[1].get("alt") or 0)
    elif order == "highest":
        key = lambda item: -(item[1].get("alt") or 0)
    elif order == "fastest":
        key = lambda item: -(item[1].get("speed") or 0)
    else:
        key = lambda item: item[0]
    return [plane for _, plane in sorted(inside, key=key)[:count]]


def describe_plane(plane):
    """The detail lines under a plane's name in the list, as chosen in the settings."""
    lines = []
    if CFG["plane_list_aircraft"]:
        what = plane.get("desc") or plane.get("type") or PLANE_KINDS[plane.get("kind") or "airliner"]["label"]
        # "BOEING 757-200" reads better as "Boeing 757-200"; "ERJ" and "PA-28" stay
        what = " ".join(word.capitalize() if word.isalpha() and word.isupper() and len(word) > 3
                        else word for word in what.split())
        if plane.get("reg") and plane["reg"] != plane_name(plane):
            what += f" · {plane['reg']}"
        lines.append(what)
    if CFG["plane_list_flight"]:
        bits = []
        if plane.get("alt") is not None:
            bits.append(f"{thousands(plane['alt'])} ft")
        if plane.get("speed"):
            bits.append(f"{round(plane['speed'])} knots")
        if plane.get("track") is not None:
            bits.append("heading " + COMPASS[round(plane["track"] / 45) % 8])
        if bits:
            lines.append(" · ".join(bits))
    if CFG["plane_list_route"]:
        route = ROUTES.get(plane.get("call")) or {}

        def end(key):
            city, code = route.get(key + "_city"), route.get(key + "_code")
            if city:
                return f"{city} ({code})" if code else city
            return COUNTRY_NAMES.get(route.get(key) or "", "")
        start, finish = end("from"), end("to")
        if start or finish:
            lines.append(f"From {start or '?'} to {finish or '?'}")
    return lines


# ------------------------------------------------------------------ photos
#
# Where a ship's photo is looked for, in this order, stopping at the first hit:
#   1. Wikimedia Commons, filed under the ship's IMO number
#   2. Wikimedia Commons, any photo whose text mentions the IMO number
#   3. Wikidata, the ship's entry found by IMO or MMSI number
#   4. Wikimedia Commons, any boat photo whose text mentions the MMSI number
#   5. Wikimedia Commons, a boat photo naming the ship that was taken near where
#      the ship is now (so a namesake on another continent is not shown)
#   6. Wikimedia Commons, the one category named after the ship, "Name (ship, 1974)"
#   7. vesselfinder.com, only if switched on in the settings
# Small boats without an IMO number are found by 3 to 7.

_photos = {}                    # (key, width, height) -> picture or None, for this run
_photo_queue = []               # ships waiting for a background search
_photo_busy = set()             # keys waiting or being searched
_photo_retry = {}               # key -> when a failed search may be tried again
_photo_lock = threading.Lock()
_photo_worker = [None]
PHOTO_NEWS = threading.Event()  # set when a background search has found a photo
WIKIDATA_URL = "https://query.wikidata.org/sparql?format=json&query="
PHOTO_NEAR_KM = 300             # how near a photo must have been taken to count as "here"
BOAT_WORDS = re.compile(
    r"ship|boat|vessel|ferr(?:y|ies)|yacht|\btugs?\b|barge|freighter|tanker|cruise|schooner"
    r"|steamer|trawler|watercraft|water transport|maritime|\bIMO\b|harbou?r|\bport of\b"
    r"|\bmarina\b|\bdock", re.I)
SHIP_CATEGORY = re.compile(
    r"^Category:(.+?) \((?:ship|boat|ferry|tugboat|tug|yacht|schooner|barge|tanker|icebreaker"
    r"|cruise ship|paddle steamer)[^)]*\)$", re.I)


PLACE_FILLERS = {"port", "harbor", "harbour", "coast", "north", "south", "east", "west",
                 "strait", "straits", "channel", "island", "islands", "lake", "city", "river",
                 "saint", "cape", "gulf", "great", "upon", "county"}


# Words that file a photo as a vessel when they appear in its categories.
VESSEL_WORDS = re.compile(
    r"\b(?:\w*ships?|\w*boats?|vessels?|ferry|ferries|yachts?|tugs?|barges?|freighters?"
    r"|tankers?|schooners?|steamers?|trawlers?|watercraft|IMO)\b", re.I)
# A category that names one vessel: "Blue Star 2 (ship, 2000)", also with more after it.
VESSEL_CATEGORY = re.compile(
    r"^(.+?) \((?:ship|boat|ferry|tugboat|tug|yacht|schooner|barge|tanker|icebreaker"
    r"|cruise ship|paddle steamer)[^)]*\)", re.I)


def vessels_of(page):
    """The vessels a photo is filed under, by name: ["blue star 2"]."""
    found = (VESSEL_CATEGORY.match(category) for category in page["categories"])
    return [squash(match.group(1)) for match in found if match]


def squash(text):
    """Lower case, letters and digits only: "H. Lee White" and "H LEE WHITE" both
    become "h lee white"."""
    return re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).strip()


def says(text, name):
    """Does the text contain the name as whole words?"""
    return bool(name) and f" {name} " in f" {squash(text)} "


def km_between(a, b):
    """Distance between two (latitude, longitude) points."""
    lat1, lon1, lat2, lon2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = (math.sin((lat2 - lat1) / 2) ** 2
         + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2)
    return 12742 * math.asin(math.sqrt(h))


def photo_key(ship, mmsi):
    """What a ship's photo is filed under: its IMO number, or "m" + MMSI without one."""
    imo = ship.get("imo") or 0
    return str(imo) if 1000000 <= imo <= 9999999 else f"m{mmsi}"


def commons_pages(how, text, limit=10):
    """Photos on Wikimedia Commons, best match first, each with what is needed to
    judge it: {"title", "thumb", "text", "categories", "where"}.

    how is "category" (files filed directly in that category), "search" (files
    whose title or description match) or "categories" (categories whose name matches)."""
    asking = {"category": f"&generator=categorymembers&gcmtype=file&gcmlimit={limit}&gcmtitle=",
              "search": f"&generator=search&gsrnamespace=6&gsrlimit={limit}&gsrsearch=",
              "categories": f"&generator=search&gsrnamespace=14&gsrlimit={limit}&gsrsearch="}[how]
    reply = json.loads(download(
        COMMONS_API + "&prop=imageinfo%7Ccoordinates%7Ccategories&iiprop=url%7Cmime%7Cextmetadata"
        "&iiextmetadatafilter=ImageDescription%7CObjectName&iiurlwidth=330&cllimit=max"
        "&colimit=max&coprimary=primary" + asking + urllib.parse.quote(text), timeout=15))
    pages = []
    listed = reply.get("query", {}).get("pages", {}).values()
    for page in sorted(listed, key=lambda page: page.get("index", 0)):
        info = (page.get("imageinfo") or [{}])[0]
        about = info.get("extmetadata") or {}
        words = " ".join(re.sub(r"<[^>]+>", " ", str((about.get(part) or {}).get("value", "")))
                         for part in ("ObjectName", "ImageDescription"))
        spot = (page.get("coordinates") or [{}])[0]
        pages.append({
            "title": page.get("title", ""),
            "thumb": info.get("thumburl") if info.get("mime") in ("image/jpeg", "image/png") else None,
            "text": page.get("title", "") + " " + words,
            "categories": [entry.get("title", "")[9:] for entry in page.get("categories", [])],
            "where": (spot["lat"], spot["lon"]) if "lat" in spot and "lon" in spot else None})
    return pages


def commons_photos(title, search=False):
    """Thumbnail addresses of photos on Wikimedia Commons: those filed directly in
    one category, or (search=True) those whose description contains the text."""
    return [page["thumb"] for page in commons_pages("search" if search else "category", title)
            if page["thumb"]]


def boaty(page):
    """Is this photo about a boat, going by its title, description and categories?"""
    return bool(BOAT_WORDS.search(page["text"] + " " + " ".join(page["categories"])))


def wikidata_photo(imo, mmsi):
    """The picture on the ship's Wikidata entry, found by IMO or MMSI number."""
    # The IMO number stays with a hull for life. An MMSI number is handed on when a
    # ship changes flag, so it is only trusted for a boat that has no IMO number.
    by = f'wdt:P458 "{int(imo)}"' if imo else f'wdt:P587 "{int(mmsi)}"'
    query = "SELECT ?image WHERE { ?ship " + by + " . ?ship wdt:P18 ?image } LIMIT 1"
    reply = json.loads(download(WIKIDATA_URL + urllib.parse.quote(query), timeout=20))
    for row in reply.get("results", {}).get("bindings", []):
        address = row.get("image", {}).get("value", "")
        if "Special:FilePath/" in address:
            return address.replace("http://", "https://", 1) + "?width=330"
    return None


def vesselfinder_photos(number):
    """Photo address from the ship's public page on vesselfinder.com, if it has one.
    number is the ship's IMO number, or its MMSI number for a boat without one.

    These photos belong to their photographers; this is for a private desktop only.
    One page is requested per ship, and the result is kept, so it is asked once.
    """
    try:
        page = download(f"https://www.vesselfinder.com/vessels/details/{number}", timeout=15)
    except urllib.error.HTTPError as error:
        if error.code == 404:  # a ship they do not list: no photo, not a fault
            return []
        raise
    found = re.search(r"https://static\.vesselfinder\.net/ship-photo/(?:\d+-)?%d(?:-\d+)?-\w+/\d"
                      % number, page.decode("utf-8", "replace"))
    return [found.group(0)] if found else []


def find_photo(ship, mmsi):
    """(address of a photo of this ship, which source had it), or None if none has one.
    Raises if a source could not be reached, so the search is tried again later."""
    imo = ship.get("imo") or 0
    imo = imo if 1000000 <= imo <= 9999999 else 0
    name = squash(ship.get("name"))

    if imo:  # 1 and 2
        top = f"Category:IMO {imo}"
        thumbs = commons_photos(top)
        if not thumbs:
            listing = json.loads(download(
                COMMONS_API + "&list=categorymembers&cmtype=subcat&cmlimit=5&cmtitle="
                + urllib.parse.quote(top), timeout=10))
            for sub in listing.get("query", {}).get("categorymembers", []):
                thumbs = commons_photos(sub["title"])
                if thumbs:
                    break
        if not thumbs:  # photos that mention the number but are not filed under it
            thumbs = commons_photos(f'"IMO {imo}"', search=True)
        if thumbs:
            return thumbs[0], "Commons, by IMO number"

    unasked = False
    try:  # 3
        found = wikidata_photo(imo, mmsi)
        if found:
            return found, "Wikidata"
    except Exception as error:  # Wikidata being busy must not stop the other sources
        log(f"wikidata lookup for {ship.get('name') or mmsi} failed: {error!r}")
        unasked = True

    for page in commons_pages("search", f'"{int(mmsi)}"'):  # 4
        # the number must be given as an MMSI in the description; in a title it is
        # as likely to be a photo-sharing site's own picture number
        about = page["text"][len(page["title"]):]
        if (page["thumb"] and boaty(page) and says(about, str(int(mmsi)))
                and says(about, "mmsi")):
            return page["thumb"], "Commons, by MMSI number"

    if len(name) >= 4 and not name.isdigit():
        here = (ship["lat"], ship["lon"]) if "lat" in ship and "lon" in ship else None
        several = " " in name
        # A photo filed under another vessel's name ("Blue Star 2 (ship, 2000)" when
        # looking for "Blue Star") is that other vessel, whatever its text says.
        pages = [page for page in commons_pages("search", f'"{name}"', limit=20)
                 if page["thumb"] and boaty(page) and says(page["text"], name)
                 and (not vessels_of(page) or name in vessels_of(page))]
        # 5: the name alone is not enough, because boats share names ("Emerald Lady"
        # sails in Chicago and in San Francisco). The photo must also belong here:
        # taken nearby, or naming the place being watched. And it must be OF the
        # boat, not merely mention the word: a boat called Manhattan must not get
        # any harbour view of Manhattan. So the photo is filed under the boat's
        # name, or (for a name of several words) carries it in its own title.
        places = [word for word in squash(CFG["place"]).split()
                  if len(word) >= 4 and word not in PLACE_FILLERS]
        if not says(CFG["place"], name):  # a boat named after the place itself: no telling
            for page in pages:
                title = page["title"].rsplit(".", 1)[0]
                if not (name in vessels_of(page) or (several and says(title, name))):
                    continue
                near = here and page["where"] and km_between(here, page["where"]) <= PHOTO_NEAR_KM
                far = here and page["where"] and not near
                local = any(says(page["text"] + " " + " ".join(page["categories"]), word)
                            for word in places)
                if near or (local and not far):
                    return page["thumb"], "Commons, by name and place"
        # A sea-going ship (one with an IMO number) with a name of several words in
        # the photo's own title is telling enough without a place: "MSC Giselle".
        # One word ("Sun", "Love") never is, nor is a local boat's name. The photo
        # must be filed as a vessel, or "Sea Star" gets a starfish.
        if imo and len(name) >= 8 and several:
            for page in pages:
                if (says(page["title"].rsplit(".", 1)[0], name)
                        and VESSEL_WORDS.search(" ".join(page["categories"]))):
                    return page["thumb"], "Commons, by name in the title"
        # 6: exactly one "Name (ship, year)" category, or it is a guess between namesakes
        named = [page["title"] for page in commons_pages("categories", f'intitle:"{name}"', limit=50)
                 if SHIP_CATEGORY.match(page["title"])
                 and squash(SHIP_CATEGORY.match(page["title"]).group(1)) == name]
        if len(named) == 1:
            filed = [page for page in commons_pages("category", named[0]) if page["thumb"]]
            spots = [page["where"] for page in filed if page["where"]]
            # a local boat whose namesake's photos were all taken far away is not it
            elsewhere = (not imo and here and spots and
                         all(km_between(here, spot) > PHOTO_NEAR_KM for spot in spots))
            if filed and not elsewhere:
                return filed[0]["thumb"], "Commons, by name"

    if vesselfinder_wanted():  # 7
        try:
            thumbs = vesselfinder_photos(imo or int(mmsi))
        except Exception as error:  # refused or busy: leave them alone for a good while
            log(f"vesselfinder lookup for {ship.get('name') or mmsi} failed, "
                f"not asking them again for six hours: {error!r}")
            VESSELFINDER_PAUSED[0] = time.time() + 6 * 3600
            thumbs = []
        if thumbs:
            return thumbs[0], "VesselFinder"
    if unasked:  # not a real "no": ask again when Wikidata is back
        raise OSError("Wikidata could not be asked")
    return None


VESSELFINDER_PAUSED = [0.0]  # until when vesselfinder.com is left alone after refusing


def vesselfinder_wanted():
    return CFG["use_vesselfinder"] and time.time() >= VESSELFINDER_PAUSED[0]


def miss_stands(miss):
    """Is this "no photo anywhere" note still good? For two weeks, unless it was
    written without asking VesselFinder and VesselFinder may be asked now."""
    try:
        if time.time() - miss.stat().st_mtime >= 14 * 86400:
            return False
        return not (vesselfinder_wanted() and miss.read_text("utf-8").strip() != "all")
    except OSError:
        return False


def fetch_photo(key, ship, mmsi):
    """Search every source and keep what is found. True = found, False = no source
    has one (not asked again for two weeks), None = could not ask, try later."""
    path, miss = PHOTO_DIR / f"{key}.jpg", PHOTO_DIR / f"{key}.miss2"
    try:
        with_vesselfinder = vesselfinder_wanted()
        found = find_photo(ship, mmsi)
        if not found:
            log(f"no photo found for {ship.get('name') or 'MMSI ' + str(mmsi)} ({key})")
            # the note says which sources were asked, so that switching VesselFinder
            # on later gives these ships another chance at once
            miss.write_text("all" if with_vesselfinder and vesselfinder_wanted() else "free",
                            "utf-8")
            return False
        address, source = found
        log(f"photo for {ship.get('name') or key} found: {source}")
        data = download(address, timeout=15)
        Image.open(io.BytesIO(data)).verify()
        spare = path.with_suffix(f".{threading.get_ident()}.tmp")
        spare.write_bytes(data)
        os.replace(spare, path)
        return True
    except Exception as error:  # offline or a site is busy
        log(f"photo search for {ship.get('name') or key} failed, will try later: {error!r}")
        return None


def _photo_work():
    """Background searcher: one ship at a time, with a pause between, so the
    photo sites are asked gently and the drawing never waits for them."""
    while True:
        with _photo_lock:
            if not _photo_queue:
                _photo_worker[0] = None
                return
            key, ship, mmsi = _photo_queue.pop(0)
        found = fetch_photo(key, ship, mmsi)
        with _photo_lock:
            _photo_busy.discard(key)
            if found is None:
                _photo_retry[key] = time.time() + 1800
        if found:
            PHOTO_NEWS.set()
        time.sleep(3)


def queue_photo_search(key, ship, mmsi):
    with _photo_lock:
        if key in _photo_busy or _photo_retry.get(key, 0) > time.time():
            return
        _photo_busy.add(key)
        _photo_queue.append((key, dict(ship), mmsi))
        if _photo_worker[0] is None:
            _photo_worker[0] = threading.Thread(target=_photo_work, name="photos", daemon=True)
            _photo_worker[0].start()


def photo_for(ship, mmsi, width, height, budget=None):
    """Thumbnail of the ship, or None if there is none (yet).

    Found photos are kept on disk for good. A ship with no photo anywhere is not
    asked about again for two weeks. On the live wallpaper (budget=None) a missing
    photo is searched for in the background and shows up on a later redraw; for a
    one-off picture `budget` is how many may be searched for now, on the spot."""
    if not CFG["ship_photos"]:
        return None
    key = photo_key(ship, mmsi)
    cached = (key, width, height)
    if cached in _photos:
        return _photos[cached]
    path, miss = PHOTO_DIR / f"{key}.jpg", PHOTO_DIR / f"{key}.miss2"
    if not path.exists():
        if miss_stands(miss):
            return None
        if budget is None:
            queue_photo_search(key, ship, mmsi)
            return None
        if budget[0] <= 0:
            return None
        budget[0] -= 1
        if not fetch_photo(key, ship, mmsi):
            return None
    try:
        photo = ImageOps.fit(Image.open(path).convert("RGB"), (width, height), Image.LANCZOS)
    except Exception as error:  # a damaged file: forget it and search again another time
        log(f"photo {path.name} could not be opened: {error!r}")
        try:
            path.unlink()
        except OSError:
            pass
        return None
    _photos[cached] = photo
    return photo


# ----------------------------------------------------------------- drawing

def load_font(size, bold=False):
    # Windows names first, then macOS, then Linux.
    names = ("segoeuib.ttf", "arialbd.ttf", "Arial Bold.ttf", "DejaVuSans-Bold.ttf") if bold else \
            ("segoeui.ttf", "arial.ttf", "Arial.ttf", "Helvetica.ttc", "DejaVuSans.ttf")
    for name in names:
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def overlaps(box, others):
    return any(box[0] < o[2] and o[0] < box[2] and box[1] < o[3] and o[1] < box[3]
               for o in others)


BUSY = 40  # more tankers, cargo and passenger ships than this in view is "busy"


def ui_scale(view):
    """How large to draw text and markers: 1.0 is right for a 24-inch full-HD screen.

    When the screen's diagonal is given, things come out the same real size on any
    screen. Otherwise the picture's height is all there is to go by."""
    if CFG["screen_inches"]:
        dots_per_inch = math.hypot(view.width, view.height) / CFG["screen_inches"]
        return min(4.0, max(0.6, dots_per_inch / 92))
    return view.height / 1080


def ships_to_show(visible):
    """Which of the ships in view are drawn. Normally all of them. In a busy place
    only the largest few (never fewer than the list of largest ships holds), so
    that they can be picked out at all; the rest are left off the map."""
    limit = CFG["ships_when_busy"]
    coloured = [v for v in visible if v[4]]
    if not limit or len(coloured) <= BUSY:
        return list(visible)
    limit = max(limit, CFG["biggest_list"])
    return sorted(coloured, key=lambda v: -true_length(v[1]))[:limit]


PLANE_LIST_TITLES = {"nearest": "Planes nearest the middle", "lowest": "Lowest planes in view",
                     "highest": "Highest planes in view", "fastest": "Fastest planes in view"}


def plane_key(planes):
    """The plane part of the colour key at the bottom: (colour or scale, words)."""
    if not CFG["planes"]:
        return []
    by = CFG["plane_colour_by"]
    if by == "altitude":
        return [(ALTITUDE_SCALE, f"planes by height, 0 to {thousands(ALTITUDE_SCALE[-1][0])} ft")]
    if by == "speed":
        return [(SPEED_SCALE, f"planes by speed, 0 to {SPEED_SCALE[-1][0]} knots")]
    if by == "type":
        seen = {plane_shape(plane) for plane in planes}
        return [(kind["colour"], kind["label"]) for name, kind in PLANE_KINDS.items()
                if name in seen]
    return []


def ship_label(ship):
    """The words on a ship's nameplate on the map, as chosen in the settings."""
    words = []
    if CFG["ship_label_name"] and ship.get("name"):
        words.append(ship["name"])
    if CFG["ship_label_speed"] and ship.get("sog", 0) >= 0.5:
        words.append(f"{ship['sog']:.1f} kn")
    if CFG["ship_label_destination"]:
        going = destination_name(ship.get("destination"))
        if going:
            words.append(f"to {going.split(',')[0]}")
    return "  ".join(words)


def draw_wallpaper(basemap, view, ships, status="", planes=(), map_credits=(),
                   photo_budget=None):
    image = basemap.convert("RGBA")
    overlay = Image.new("RGBA", image.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    scale = ui_scale(view)
    if not CFG["ships"]:
        ships = {}
    if not CFG["planes"]:
        planes = ()
    plane_layer = None  # drawn once the footer and the list are placed
    line = max(1, round(scale))
    font = load_font(round(14 * scale), bold=True)
    small = load_font(round(12 * scale))

    visible = []
    for mmsi, ship in ships.items():
        x, y = view.to_pixel(ship["lat"], ship["lon"])
        if 0 <= x <= view.width and 0 <= y <= view.height:
            visible.append((mmsi, ship, x, y, category_of(ship.get("type"))))
    in_view = len(visible)
    visible = ships_to_show(visible)

    # Trails, only for the three named kinds of ship.
    for mmsi, ship, x, y, category in visible:
        if category and len(ship["trail"]) > 1:
            points = [view.to_pixel(lat, lon) for lat, lon in ship["trail"]]
            draw.line(points, fill=CATEGORIES[category]["colour"] + (150,),
                      width=max(1, round(2 * scale)))

    # Bottom right, a list: the largest tankers, cargo and passenger ships in view
    # (picked out on the map with a thin gold outline, if wanted), and planes.
    pad = round(6 * scale)
    fx, fy = round(12 * scale), view.height - round(78 * scale)
    fh = round(12 * scale) + 2 * pad
    ps = scale * CFG["biggest_list_size"] / 100  # the list has a size of its own
    ppad = round(6 * ps)
    step = round(20 * ps)
    photos = CFG["ship_photos"]
    ship_lines = 1 + sum(CFG[key] for key in ("ship_list_details", "ship_list_status",
                                              "ship_list_destination", "ship_list_ids"))
    plane_lines = 1 + sum(CFG[key] for key in ("plane_list_aircraft", "plane_list_flight",
                                               "plane_list_route"))
    ship_row_h = round(max(114 if photos else 0, 26 + 20 * (ship_lines - 1)) * ps)
    plane_row_h = round(max(64, 26 + 20 * (plane_lines - 1)) * ps)
    thumb_w = round(150 * ps)
    panel_w = round(560 * ps)
    title_h = round(28 * ps)
    room_left = fy + fh - ppad - round(8 * scale)  # height the list may grow to
    sections = []  # ("ships" or "planes", title, rows, row height)
    wanted = [("ships", "Largest ships in view", ship_row_h,
               sorted((v for v in visible if v[4] and true_length(v[1])),
                      key=lambda v: -true_length(v[1]))[:CFG["biggest_list"]]),
              ("planes", PLANE_LIST_TITLES[CFG["plane_list_order"]], plane_row_h,
               planes_to_list(view, planes))]
    if CFG["planes_first"]:
        wanted.reverse()
    for what, title, row_h, rows in wanted:
        fits = max(0, (room_left - title_h) // row_h)
        rows = rows[:fits]
        if rows:
            sections.append((what, title, rows, row_h))
            room_left -= title_h + row_h * len(rows)
    biggest = next((rows for what, _, rows, _ in sections if what == "ships"), [])
    listed = sum(title_h + row_h * len(rows) for _, _, rows, row_h in sections)
    panel = (view.width - panel_w - fx, fy + fh - listed - ppad, view.width - fx, fy + fh)
    golden = {v[0] for v in biggest} if CFG["highlight_biggest"] else set()
    rim = max(4, round(5 * scale))  # half of it shows outside the marker's own edge

    # Markers: plain dots first so the named ships sit on top, the golden ones last.
    taken = []
    for mmsi, ship, x, y, category in sorted(
            visible, key=lambda v: (v[4] is not None, v[0] in golden)):
        if not category:
            r = 3 * scale
            draw.ellipse([x - r, y - r, x + r, y + r], fill=OTHER_DOT + (255,),
                         outline=OUTLINE + (255,), width=line)
            continue
        colour = CATEGORIES[category]["colour"] + (255,)
        r = 12 * scale
        if ship["sog"] >= 0.5 and ship["course"] is not None:
            a = math.radians(ship["course"])
            # arrowhead pointing along the ship's course (0 = north, clockwise)
            shape = [(x + r * math.sin(a), y - r * math.cos(a)),
                     (x + 0.75 * r * math.sin(a + 2.5), y - 0.75 * r * math.cos(a + 2.5)),
                     (x - 0.2 * r * math.sin(a), y + 0.2 * r * math.cos(a)),
                     (x + 0.75 * r * math.sin(a - 2.5), y - 0.75 * r * math.cos(a - 2.5))]
            if mmsi in golden:
                draw.line(shape + shape[:2], fill=GOLD + (255,), width=rim, joint="curve")
            draw.polygon(shape, fill=colour, outline=OUTLINE + (255,), width=line)
        else:
            r = 6 * scale
            if mmsi in golden:
                g = r + rim / 2
                draw.ellipse([x - g, y - g, x + g, y + g], fill=GOLD + (255,))
            draw.ellipse([x - r, y - r, x + r, y + r], fill=colour,
                         outline=OUTLINE + (255,), width=line)
        taken.append((x - r, y - r, x + r, y + r))

    # The footer and the list are drawn on a layer of their own, which goes on
    # top at the end; whatever the map layer has underneath them (trails,
    # markers, the lines joining names to ships) is wiped, so nothing runs
    # across them.
    map_layer, map_draw, covers = overlay, draw, []
    overlay = Image.new("RGBA", image.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)

    # Footer with the colour key, in its own dark strip.
    key_size = round(10 * scale)
    counts = []
    if CFG["ships"]:
        counts.append(f"{in_view} ships" if len(visible) == in_view else
                      f"the {len(visible)} largest of {in_view} ships")
    if CFG["planes"]:
        counts.append(f"{len(planes)} planes")
    parts = [(None, "  ·  ".join(counts + [time.strftime("%H:%M")] + ([status] if status else [])))]
    plane_parts = plane_key(planes)
    ship_parts = [(c["colour"], c["label"]) for c in CATEGORIES.values()] if CFG["ships"] else []
    parts += plane_parts + ship_parts if CFG["planes_first"] else ship_parts + plane_parts
    credits = list(map_credits)  # the map and whichever chart sources were used
    if CFG["api_key"] and CFG["ships"]:
        credits.append("ships: aisstream.io")
    if CFG["planes"]:
        credits.append(f"planes: {PLANE_SOURCES[PLANE_SOURCE[0]][0]}, adsbdb.com")
    if CFG["ship_photos"] and biggest:
        credits.append("photos: Wikimedia Commons"
                       + (", VesselFinder" if CFG["use_vesselfinder"] else ""))
    room = view.width - fx * 3 - (panel_w if sections else 0)

    def key_width(colour):
        if colour is None:
            return 0
        return (key_size * 5 if isinstance(colour[0], tuple) else key_size) + pad

    widths = [draw.textlength(text, font=small) + key_width(colour) for colour, text in parts]
    used = sum(widths) + pad * 3 * (len(parts) + 1)
    rows = [[]]  # credits that do not fit beside the key wrap onto lines above it
    for credit in credits:
        limit = room - (used if len(rows) == 1 else pad * 4)
        if rows[-1] and draw.textlength(" · ".join(rows[-1] + [credit]), font=small) > limit:
            rows.append([])
        rows[-1].append(credit)
    for extra, row in enumerate(rows[1:], start=1):
        text = " · ".join(row)
        top = fy - (len(rows) - extra) * (fh + round(3 * scale))
        box = (fx, top, fx + draw.textlength(text, font=small) + pad * 4, top + fh)
        draw.rounded_rectangle(box, radius=pad, fill=PLATE_FILL)
        draw.text((fx + pad * 2, top + fh / 2), text, font=small, fill=PLATE_TEXT + (210,),
                  anchor="lm")
        covers.append(box)
    parts.append((None, " · ".join(rows[0])))
    widths.append(draw.textlength(parts[-1][1], font=small))
    footer = (fx, fy, fx + sum(widths) + pad * 3 * len(parts), fy + fh)
    draw.rounded_rectangle(footer, radius=pad, fill=PLATE_FILL)
    covers.append(footer)
    cx = fx + pad * 2
    for (colour, text), width in zip(parts, widths):
        if colour is None:
            draw.text((cx, fy + fh / 2), text, font=small, fill=PLATE_TEXT + (210,), anchor="lm")
        else:
            top = fy + (fh - key_size) // 2
            if isinstance(colour[0], tuple):  # a colour scale: a little strip, low to high
                strip = key_size * 5
                low, high = colour[0][0], colour[-1][0]
                for dx in range(strip):
                    shade = along(colour, low + (high - low) * dx / max(1, strip - 1))
                    draw.line([(cx + dx, top), (cx + dx, top + key_size)], fill=shade + (255,))
            else:
                draw.rectangle([cx, top, cx + key_size, top + key_size], fill=colour + (255,))
            draw.text((cx + key_width(colour), fy + fh / 2), text, font=small,
                      fill=PLATE_TEXT + (255,), anchor="lm")
        cx += width + pad * 3

    # Bottom right: the list of ships and planes, at its own size.
    if sections:
        draw.rounded_rectangle(panel, radius=ppad, fill=PLATE_FILL)
        covers.append(panel)
        psmall = load_font(round(12 * ps))
        big_font = load_font(round(16 * ps), bold=True)
        flag_big = round(13 * ps)

        def fitted(text, use_font, room):
            while len(text) > 3 and draw.textlength(text, font=use_font) > room:
                text = text[:-2].rstrip() + "…"
            return text

        def write_lines(tx, top, name, lines, flag=None):
            """The name in bold, then the detail lines; the flag beside the first."""
            room = panel[2] - ppad * 2 - tx
            line_y = top + round(11 * ps)
            draw.text((tx, line_y), fitted(name, big_font, room), font=big_font,
                      fill=PLATE_TEXT + (255,), anchor="lm")
            for number, text in enumerate(lines):
                line_y += step
                shift = flag.width + ppad if flag and number == 0 else 0
                if shift:
                    overlay.paste(flag, (tx, line_y + round(2 * ps) - flag.height // 2))
                draw.text((tx + shift, line_y + round(2 * ps)),
                          fitted(text, psmall, room - shift), font=psmall,
                          fill=PLATE_TEXT + (195,), anchor="lm")

        top = panel[1] + ppad
        for what, title, rows, row_h in sections:
            draw.text((panel[0] + ppad * 2, top + title_h / 2 - ppad / 2), title, font=psmall,
                      fill=PLATE_TEXT + (210,), anchor="lm")
            top += title_h
            thumb_h = row_h - ppad * 2
            for item in rows:
                left = panel[0] + ppad * 2
                if what == "ships":
                    mmsi, ship, x, y, category = item
                    colour = CATEGORIES[category]["colour"]
                else:
                    colour = plane_colour(item)
                draw.rectangle([left, top, left + round(4 * ps), top + thumb_h],
                               fill=colour + (255,))
                left += round(4 * ps) + ppad // 2
                if what == "ships":
                    if photos:
                        # On the live wallpaper (no budget) missing photos are searched for
                        # in the background, so the drawing never waits for a photo site.
                        photo = photo_for(ship, mmsi, thumb_w, thumb_h, photo_budget)
                        if photo:
                            overlay.paste(photo, (left, top))
                        else:
                            draw.rectangle([left, top, left + thumb_w, top + thumb_h],
                                           fill=(30, 42, 58, 255))
                            draw.text((left + thumb_w / 2, top + thumb_h / 2), "no photo",
                                      font=psmall, fill=(110, 124, 140, 255), anchor="mm")
                        left += thumb_w + ppad
                    lines = describe(mmsi, ship, category)
                    flag = flag_for(mmsi, flag_big) if CFG["ship_list_details"] else None
                    write_lines(left + ppad, top, ship.get("name") or f"MMSI {mmsi}", lines, flag)
                else:
                    box = thumb_h  # a square with the plane drawn in it, nose along its course
                    draw.rectangle([left, top, left + box, top + box], fill=(30, 42, 58, 255))
                    kind = plane_shape(item)
                    draw_plane_icon(draw, kind, left + box / 2, top + box / 2,
                                    box * 0.36 * max(0.8, PLANE_KINDS[kind]["size"]),
                                    item.get("track"), colour + (255,), OUTLINE + (255,),
                                    max(1, round(ps)))
                    name = plane_name(item) or "Unknown plane"
                    airline = (ROUTES.get(item.get("call")) or {}).get("airline")
                    if airline:
                        name += f" · {airline}"
                    write_lines(left + box + ppad * 2, top, name, describe_plane(item))
                top += row_h

    # Back to the map layer for the nameplates. The footer and the list stay on
    # their own layer, which goes on top of everything at the end.
    front, overlay, draw = overlay, map_layer, map_draw
    taken += covers

    # Planes go underneath the ships and their labels, unless put first; then
    # the ships' nameplates keep clear of the planes' labels.
    if planes:
        plane_layer = Image.new("RGBA", image.size, (0, 0, 0, 0))
        labels = draw_planes(plane_layer, view, planes, scale, avoid=covers)
        if CFG["planes_first"]:
            taken += labels

    # Nameplates: flag + name (and whatever else is chosen), edged in the ship's colour.
    named = []
    for v in visible:
        if v[4]:
            words = ship_label(v[1])
            flag = flag_for(v[0], round(12 * scale)) if CFG["ship_label_flag"] else None
            if words or flag:
                named.append((v, words, flag))
    # The golden ships get the first pick of the free spots, so that in a crowded
    # harbour the ones in the list are the ones that are sure to be named.
    named.sort(key=lambda n: (n[0][0] not in golden, n[0][1]["sog"] < 0.5,
                              n[0][1].get("name") or ""))
    bar = round(4 * scale)
    gap = round(14 * scale)
    placed = []
    for (mmsi, ship, x, y, category), words, flag in named:
        colour = CATEGORIES[category]["colour"] + (255,)
        text_w = round(draw.textlength(words, font=font)) if words else 0
        flag_w = flag.width + (pad if words else 0) if flag else 0
        w = bar + pad + flag_w + text_w + pad
        h = round(14 * scale) + 2 * pad
        spots = [(x + gap, y - h / 2), (x - gap - w, y - h / 2),
                 (x + gap, y - h - gap / 2), (x + gap, y + gap / 2),
                 (x - gap - w, y - h - gap / 2), (x - gap - w, y + gap / 2),
                 (x - w / 2, y - h - gap), (x - w / 2, y + gap),
                 (x + gap * 2, y - 2 * h - gap), (x + gap * 2, y + h + gap)]
        # In a crowded anchorage, look further out and join up with a thin line.
        for ring in (2, 3, 4):
            reach = ring * (h + gap / 2)
            spots += [(x + gap * 2, y - reach - h), (x + gap * 2, y + reach),
                      (x - gap * 2 - w, y - reach - h), (x - gap * 2 - w, y + reach),
                      (x + gap + reach * 2, y - h / 2), (x - gap - reach * 2 - w, y - h / 2)]
        for number, (px, py) in enumerate(spots):
            box = (round(px), round(py), round(px) + w, round(py) + h)
            if box[0] < 0 or box[1] < 0 or box[2] > view.width or box[3] > view.height:
                continue
            if overlaps(box, taken):
                continue
            taken.append(box)
            placed.append((box, x, y, colour, flag, flag_w, words, number >= 6,
                           mmsi in golden))
            break  # no free spot (a very crowded anchorage): marker only

    for box, x, y, colour, flag, flag_w, words, far, gold in placed:  # joining lines first
        if far:
            near = (min(max(x, box[0]), box[2]), min(max(y, box[1]), box[3]))
            draw.line([(x, y), near], fill=OUTLINE + (255,), width=line * 3)
            draw.line([(x, y), near], fill=colour, width=line)
    for box, x, y, colour, flag, flag_w, words, far, gold in placed:
        h = box[3] - box[1]
        draw.rounded_rectangle(box, radius=round(4 * scale), fill=PLATE_FILL,
                               outline=GOLD + (255,) if gold else colour,
                               width=max(2, round(2 * scale)) if gold else line)
        draw.rectangle([box[0], box[1], box[0] + bar, box[3]], fill=colour)
        tx = box[0] + bar + pad
        if flag:
            overlay.paste(flag, (tx, box[1] + (h - flag.height) // 2))
            tx += flag_w
        if words:
            draw.text((tx, box[1] + h / 2), words, font=font,
                      fill=PLATE_TEXT + (255,), anchor="lm")

    for box in covers:  # nothing on the map layer may show through the footer or the list
        overlay.paste((0, 0, 0, 0), tuple(int(round(v)) for v in box))
        if plane_layer is not None:
            plane_layer.paste((0, 0, 0, 0), tuple(int(round(v)) for v in box))
    if plane_layer is not None and not CFG["planes_first"]:
        image = Image.alpha_composite(image, plane_layer)
    image = Image.alpha_composite(image, overlay)
    if plane_layer is not None and CFG["planes_first"]:  # over the ships, under the list
        image = Image.alpha_composite(image, plane_layer)
    return Image.alpha_composite(image, front).convert("RGB")


PORTS = {}


def load_ports():
    """Port code -> port name. Downloaded once (about 7 MB), then kept small on disk."""
    if not PORTS_FILE.exists():
        rows = csv.DictReader(io.StringIO(download(PORTS_URL, timeout=90).decode("utf-8")))
        ports = {row["Country"] + row["Location"]: row["Name"] for row in rows
                 if row["Function"].startswith("1") and row["Name"]}  # 1 = sea or river port
        if len(ports) < 1000:
            raise ValueError("port list looks incomplete")
        PORTS_FILE.write_text(json.dumps(ports), "utf-8")
    PORTS.update(json.loads(PORTS_FILE.read_text("utf-8")))


def destination_name(raw):
    """Turn what the crew typed, e.g. "EGPSD>CY LMS", into "Limassol, Cyprus"."""
    text = (raw or "").upper().strip()
    if not text:
        return ""
    last = re.split(r"\s*(?:=*>+|\bTO\b)\s*", text)[-1].strip() or text  # "from > to"
    for found in re.finditer(r"(?<![A-Z0-9])([A-Z]{2})[ ._-]?([A-Z0-9]{3})(?![A-Z0-9])", last):
        port = PORTS.get(found.group(1) + found.group(2))
        if port:
            country = COUNTRY_NAMES.get(found.group(1).lower())
            return f"{port}, {country}" if country else port
    return last.title()


NAV_STATUS = {0: "Under way", 1: "At anchor", 2: "Not under command",
              3: "Restricted in manoeuvring", 4: "Constrained by draught", 5: "Moored",
              6: "Aground", 7: "Fishing", 8: "Under sail"}
COMPASS = ("north", "north-east", "east", "south-east", "south", "south-west", "west",
           "north-west")
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def describe(mmsi, ship, category):
    """The detail lines under a ship's name in the largest-ships list."""
    country = COUNTRY_NAMES.get(MID_TO_COUNTRY.get(str(mmsi).zfill(9)[:3]))
    size = (f"{country} · " if country else "") + CATEGORIES[category]["label"].rstrip("s")
    size += f" · {ship['length']}" + (f" × {ship['beam']}" if ship.get("beam") else "") + " m"
    if ship.get("draught"):
        size += f" · draught {ship['draught']:.1f} m"

    moving = ship["sog"] >= 0.5
    doing = NAV_STATUS.get(ship.get("status"), "Under way" if moving else "Stopped")
    if moving:
        if doing in ("At anchor", "Moored"):  # status not updated by the crew
            doing = "Under way"
        doing += f" · {ship['sog']:.1f} knots"
        if ship["course"] is not None:
            doing += " heading " + COMPASS[round(ship["course"] / 45) % 8]

    going = "Destination: " + (destination_name(ship.get("destination")) or "not given")
    eta = ship.get("eta") or {}
    if 1 <= (eta.get("Month") or 0) <= 12 and 1 <= (eta.get("Day") or 0) <= 31:
        going += f" · ETA {eta['Day']} {MONTHS[eta['Month'] - 1]}"
        if (eta.get("Hour") or 0) < 24 and (eta.get("Minute") or 0) < 60:
            going += f" {eta.get('Hour') or 0:02d}:{eta.get('Minute') or 0:02d} UTC"

    ident = []
    if ship.get("imo"):
        ident.append(f"IMO {ship['imo']}")
    if ship.get("callsign"):
        ident.append(f"call sign {ship['callsign']}")
    chosen = [(CFG["ship_list_details"], size), (CFG["ship_list_status"], doing),
              (CFG["ship_list_destination"], going), (CFG["ship_list_ids"] and ident,
                                                      " · ".join(ident))]
    return [text for wanted, text in chosen if wanted]


def render_and_set(basemap, view, ships, status, flip, planes=(), credits=()):
    image = draw_wallpaper(basemap, view, ships, status, planes, credits)
    # Alternate two files so Windows always notices the change. JPEG keeps the
    # file small, which matters when it is rewritten every few seconds.
    path = DATA_DIR / f"wallpaper_{flip}.jpg"
    if IS_MAC:  # macOS remembers pictures by name, so every picture gets a new name
        path = DATA_DIR / f"wallpaper_{int(time.time() * 10)}.jpg"
    image.save(path, quality=92, subsampling=0)
    set_wallpaper(path)
    if IS_MAC:
        for old in sorted(DATA_DIR.glob("wallpaper_*.jpg"))[:-2]:
            try:
                old.unlink()
            except OSError:
                pass
        tidy_mac_wallpaper_copies()  # macOS's own copy of each picture


# --------------------------------------------------------------- the ships

POSITION_TYPES = ("PositionReport", "StandardClassBPositionReport",
                  "ExtendedClassBPositionReport")


def load_ships():
    """Ship positions saved by the last run, if they are still recent enough."""
    try:
        cutoff = time.time() - CFG["forget_after_minutes"] * 60
        saved = json.loads(SHIPS_FILE.read_text("utf-8"))
        return {int(mmsi): dict(ship, trail=[tuple(point) for point in ship["trail"]])
                for mmsi, ship in saved.items() if ship["seen"] >= cutoff}
    except Exception:
        return {}


def load_known():
    """Ship types and names remembered from earlier runs."""
    try:
        return {int(k): v for k, v in json.loads(KNOWN_FILE.read_text("utf-8")).items()}
    except Exception:
        return {}


def handle_message(raw, ships, known):
    """Update the tables from one feed message. True if the picture changed."""
    if isinstance(raw, bytes):
        raw = raw.decode("utf-8")
    data = json.loads(raw)
    kind = data.get("MessageType")
    if "error" in data or "Error" in data:
        log(f"feed said: {raw[:300]}")
        return False
    meta = data.get("MetaData", {})
    report = data.get("Message", {}).get(kind, {}) if kind else {}
    mmsi = meta.get("MMSI") or report.get("UserID")
    if mmsi is None:
        return False

    if kind == "ShipStaticData":  # sent by each ship every few minutes
        size = report.get("Dimension") or {}
        length = (size.get("A") or 0) + (size.get("B") or 0)
        beam = (size.get("C") or 0) + (size.get("D") or 0)
        entry = {"type": report.get("Type"),
                 "name": (report.get("Name") or meta.get("ShipName") or "").strip(),
                 "length": length if 0 < length <= 500 else 0,  # ignore nonsense sizes
                 "beam": beam if 0 < beam <= 80 else 0,
                 "imo": report.get("ImoNumber") or 0,
                 "draught": report.get("MaximumStaticDraught") or 0,
                 "destination": (report.get("Destination") or "").strip(" @"),
                 "eta": report.get("Eta") or {},
                 "callsign": (report.get("CallSign") or "").strip(" @")}
        if known.get(mmsi) == entry:
            return False
        known[mmsi] = entry
        known["changed"] = True
        if mmsi in ships:
            ships[mmsi].update({k: v for k, v in entry.items() if k != "name"})
            ships[mmsi]["name"] = entry["name"] or ships[mmsi]["name"]
            return True
        return False

    if kind not in POSITION_TYPES:
        return False
    lat = report.get("Latitude", meta.get("Latitude", meta.get("latitude")))
    lon = report.get("Longitude", meta.get("Longitude", meta.get("longitude")))
    if lat is None or lon is None or abs(lat) > 90 or abs(lon) > 180:
        return False                      # AIS "position not available"

    sog = report.get("Sog", 0) or 0
    if sog >= 102.3:                      # AIS "speed not available"
        sog = 0
    course = report.get("Cog")
    if course is None or course >= 360:   # fall back to compass heading
        heading = report.get("TrueHeading")
        course = heading if heading is not None and heading < 360 else None

    remembered = known.get(mmsi, {})
    ship = ships.setdefault(mmsi, {"trail": [], "name": remembered.get("name", ""),
                                   "type": remembered.get("type"),
                                   "length": remembered.get("length") or 0})
    ship.update({k: v for k, v in remembered.items() if k not in ("name", "type", "length")})
    name = (meta.get("ShipName") or "").strip()
    if name:
        ship["name"] = name
    if not ship["trail"] or ship["trail"][-1] != (lat, lon):
        ship["trail"].append((lat, lon))
        del ship["trail"][:max(0, len(ship["trail"]) - CFG["trail_points"])]
    ship.update(lat=lat, lon=lon, sog=sog, course=course, seen=time.time(),
                status=report.get("NavigationalStatus"))
    return True


# How long to wait for the ship feed to accept a connection. The service opens
# the line at once but can then take half a minute or more to answer (measured
# at 24-45 seconds on 1 December 2026). Giving up sooner than it answers means
# never getting through at all, however often one tries.
FEED_PATIENCE = 120
FEED_STAGGER = (0, 10)  # when each of the overlapping attempts starts, in seconds


async def open_feed(subscription):
    """Open the ship feed. The service sometimes ignores a connection attempt, so two
    are started a few seconds apart and the first one to get through is kept."""
    import websockets

    async def attempt(delay):
        await asyncio.sleep(delay)
        # Pings are relaxed too: a server this slow to answer must not be mistaken
        # for a dead line, or a working feed would be dropped and queued for again.
        socket = await websockets.connect(STREAM_URL, open_timeout=FEED_PATIENCE,
                                          ping_interval=30, ping_timeout=90)
        try:
            await socket.send(subscription)  # must arrive within 3 seconds
        except BaseException:
            await socket.close()
            raise
        return socket

    pending = {asyncio.create_task(attempt(delay)) for delay in FEED_STAGGER}
    winner, error = None, OSError("no connection")
    try:
        try:
            while pending and winner is None:
                done, pending = await asyncio.wait(pending, return_when=asyncio.FIRST_COMPLETED)
                for task in done:
                    if task.exception() is not None:
                        error = task.exception()
                    elif winner is None:
                        winner = task.result()
                    else:
                        await task.result().close()
        finally:
            for task in pending:
                task.cancel()
            for task in await asyncio.gather(*pending, return_exceptions=True):
                if not isinstance(task, BaseException):  # finished just before the cancel
                    await task.close()
    except BaseException:  # stopped while tidying up: do not leave the line open
        if winner is not None:
            await winner.close()
        raise
    if winner is None:
        raise error
    return winner


async def listen(view, ships, known, state):
    south, west, north, east = view.bounds()
    subscription = json.dumps({
        "APIKey": CFG["api_key"],
        "BoundingBoxes": [[[south, west], [north, east]]],
        "FilterMessageTypes": list(POSITION_TYPES) + ["ShipStaticData"],
    })
    def say(status):
        state["status"] = status
        state["dirty"] = True
        state["wake"].set()  # so the words change on screen now, planes or no planes

    failures = 0
    while True:
        began, socket = time.time(), None
        opening = asyncio.ensure_future(open_feed(subscription))
        try:
            # Say on screen that the wait is the service's, not a fault here.
            while not (await asyncio.wait([opening], timeout=15))[0]:
                say(f"waiting for the ship feed to answer ({round(time.time() - began)} s so far)")
            socket = opening.result()
            try:
                log(f"ship feed connected after {time.time() - began:.0f} s")
                say("")
                async for raw in socket:
                    nobody = not ships
                    if handle_message(raw, ships, known):
                        state["ships_dirty"] = True
                        failures = 0
                        if nobody:  # the first ship: draw it now, not at the next round
                            state["wake"].set()
            finally:
                await socket.close()
            log("ship feed closed by the service")
        except Exception as error:  # dropped connection, no internet, sleep...
            log(f"connection lost: {error!r}")
        finally:  # this job is being stopped: leave no attempt or open line behind
            if not opening.done():
                opening.cancel()
                await asyncio.gather(opening, return_exceptions=True)
            elif socket is None and not opening.cancelled() and opening.exception() is None:
                await opening.result().close()
        failures += 1
        say("connecting to ship feed")
        # Try again almost at once at first, then ease off.
        await asyncio.sleep((2 if failures < 8 else 30) + random.uniform(0, 2))


async def map_loader(view, state):
    """Fetches the map, then keeps trying for it, or for the chart layers still
    missing from it. Runs beside the ship and plane feeds, never ahead of them."""
    delay = 0
    while True:
        try:
            picture, state["credits"], complete = await asyncio.to_thread(build_basemap, view)
            state["basemap"] = dimmed(picture)
            state["dirty"] = True
            if complete:
                return
            delay = min(max(600, delay * 2), 3600)  # have a map; some chart layers to come
        except Exception as error:
            log(f"map download failed, plain background for now: {error!r}")
            delay = min(max(60, delay * 2), 3600)
        finally:
            state["map_tried"].set()
            state["wake"].set()
        await asyncio.sleep(delay)


async def ports_loader(state):
    """Fetches the port-name list in the background; retries if offline."""
    delay = 60
    while True:
        try:
            await asyncio.to_thread(load_ports)
            state["dirty"] = True
            return
        except Exception as error:
            log(f"port list not loaded yet: {error!r}")
            await asyncio.sleep(delay)
            delay = min(delay * 2, 3600)


def plane_interval():
    return CFG["plane_update_seconds_on_battery"] if on_battery() else CFG["plane_update_seconds"]


def plane_retry_seconds(error, misses, last_wait):
    """How long to wait before asking for plane positions again after a failure.

    misses is how many fetches in a row have failed, this one included. A timeout
    or a dropped line is usually a passing hiccup, so the first two are retried
    almost at once and the planes never visibly stop. Being told off for asking
    too often (429), or a struggling server (5xx), means ask less often for a while."""
    refused = isinstance(error, urllib.error.HTTPError) and (error.code == 429 or error.code >= 500)
    if refused:
        return min(300, max(30, last_wait * 2))
    if misses <= 2 and last_wait <= 5:  # not while already easing off after a refusal
        return 5
    return min(120, max(15, last_wait * 2))


async def plane_loop(view, state):
    """Fetches real aircraft positions now and then, moves the planes in between,
    and asks for a redraw each time."""
    last_error, fixes, fixed_at, next_fetch, wait, misses = "", [], 0.0, 0.0, 0, 0
    fetching = None  # the fetch under way, if any; the planes keep moving meanwhile
    while True:
        if fetching is None and time.time() >= next_fetch:
            # (if this job is stopped mid-fetch, the fetch just finishes unheard)
            fetching = asyncio.ensure_future(asyncio.to_thread(fetch_planes, view))
            fetching.add_done_callback(lambda done: done.cancelled() or done.exception())
        if fetching is not None and fetching.done():
            try:
                fixes = fetching.result()
                fixed_at, last_error, wait, misses = time.time(), "", 0, 0
                next_fetch = time.time() + max(CFG["plane_fetch_seconds"], plane_interval()) - 0.5
            except Exception as error:
                misses += 1
                wait = plane_retry_seconds(error, misses, wait)
                # only the quick retries of a hiccup may come sooner than the usual round
                next_fetch = time.time() + (wait if wait <= 5 else
                                            max(wait, CFG["plane_fetch_seconds"]))
                if repr(error) != last_error:  # log a fault once, not every few seconds
                    last_error = repr(error)
                    log(f"plane positions not available: {error!r}")
            fetching = None
        if time.time() - fixed_at > 120:
            fixes = []  # do not leave stale planes hanging in the sky
        state["planes"] = [moved(plane, time.time() - fixed_at) for plane in fixes]
        state["dirty"] = True
        state["wake"].set()
        pause = max(1, plane_interval())
        if fetching is None:
            await asyncio.sleep(pause)
        else:  # move on at the next round, or as soon as the answer is in
            await asyncio.wait([fetching], timeout=pause)


async def route_loop(state):
    """Looks up one unknown flight's destination at a time, gently."""
    try:
        ROUTES.update(json.loads(ROUTES_FILE.read_text("utf-8")))
    except Exception:
        pass
    retry_after, unsaved = {}, 0
    while True:
        await asyncio.sleep(3)
        now = time.time()
        for plane in state.get("planes") or []:
            call = plane["call"]
            known = ROUTES.get(call)
            # found routes are kept a week, unknown ones are asked about again after a day;
            # one kept by an earlier version, without the airports, is asked about again
            fresh = (known and "from_code" in known
                     and now - known["at"] < (7 if known["to"] else 1) * 86400)
            if not call or fresh or retry_after.get(call, 0) > now:
                continue
            try:
                ROUTES[call] = dict(await asyncio.to_thread(route_details, call), at=now)
                unsaved += 1
            except Exception as error:
                retry_after[call] = now + 600
                log(f"route lookup for {call} failed: {error!r}")
            break  # one lookup per turn
        if unsaved and (unsaved >= 10 or now % 60 < 3):
            unsaved = 0
            try:
                ROUTES_FILE.write_text(json.dumps(ROUTES), "utf-8")
            except OSError:
                pass


async def redraw_loop(view, ships, known, state):
    flip, snapshot, snapped = 0, None, 0.0
    try:  # hold the first picture for the map, so the desktop does not flash plain navy
        await asyncio.wait_for(state["map_tried"].wait(), timeout=180)
    except asyncio.TimeoutError:
        pass
    while True:
        cutoff = time.time() - CFG["forget_after_minutes"] * 60
        for mmsi in [m for m, s in ships.items() if s["seen"] < cutoff]:
            del ships[mmsi]
            state["ships_dirty"] = True

        # Ships are redrawn at their own rate: the picture of them is only
        # refreshed every ship_update_seconds, however often the planes move.
        state["wake"].clear()  # before looking, so a wake during the drawing is kept
        if PHOTO_NEWS.is_set():  # a ship photo has been found: show it
            PHOTO_NEWS.clear()
            state["dirty"] = True
        every = CFG["ship_update_seconds"]
        first_ships = not snapshot and bool(ships)  # do not sit on the first arrivals
        if snapshot is None or first_ships or (state["ships_dirty"]
                                               and time.time() - snapped >= every - 0.5):
            state["ships_dirty"] = False
            snapshot = {m: dict(s, trail=list(s["trail"])) for m, s in ships.items()}
            snapped = time.time()
            state["dirty"] = True

        if state["dirty"] and not (CFG["pause_drawing_on_battery"] and on_battery()):
            state["dirty"] = False
            flip ^= 1
            try:
                await asyncio.to_thread(render_and_set, state["basemap"], view, snapshot,
                                        state["status"], flip, list(state.get("planes") or []),
                                        list(state["credits"]))
            except Exception as error:
                log(f"redraw failed: {error!r}")

        if known.pop("changed", False):
            try:
                KNOWN_FILE.write_text(json.dumps(known), "utf-8")
            except OSError:
                pass
        if ships and time.time() - state.get("ships_saved", 0) >= 60:
            state["ships_saved"] = time.time()
            try:  # so a restart, or a feed that will not connect, does not empty the map
                SHIPS_FILE.write_text(json.dumps(ships), "utf-8")
            except (OSError, TypeError):
                pass
        # With planes on, each new set of plane positions triggers the next redraw.
        try:
            await asyncio.wait_for(state["wake"].wait(),
                                   timeout=max(1.0, min(every, snapped + every - time.time())))
        except asyncio.TimeoutError:
            pass


# -------------------------------------------------------------- running it

class SettingsChanged(Exception):
    """settings.json was saved: start again with the new settings."""


def settings_stamp():
    try:
        return SETTINGS_FILE.stat().st_mtime_ns
    except OSError:
        return 0


async def settings_watcher(stamp):
    while settings_stamp() == stamp:
        await asyncio.sleep(2)
    await asyncio.sleep(0.5)  # let the save finish
    raise SettingsChanged()


def make_view():
    width, height = screen_size()
    return View(area_around(CFG["latitude"], CFG["longitude"], CFG["radius_km"]), width, height)


def new_state(view):
    return {"dirty": True, "ships_dirty": True, "status": "", "credits": [],
            "basemap": Image.new("RGB", (view.width, view.height), NAVY),
            "planes": [], "wake": asyncio.Event(), "map_tried": asyncio.Event()}


def feed_jobs(view, ships, known, state):
    """The background jobs that bring in ships, planes and port names."""
    jobs = [ports_loader(state)]
    if not CFG["ships"]:
        log("Ships are switched off in the settings.")
    elif CFG["api_key"]:
        state["status"] = "connecting to ship feed"
        jobs.append(listen(view, ships, known, state))
    else:
        state["status"] = "no AISStream key in the settings: ships are off"
        log("No AISStream key set, so no ships.")
    if CFG["planes"]:
        jobs += [plane_loop(view, state), route_loop(state)]
    return jobs


async def run_jobs(jobs):
    """Run the jobs side by side until one of them fails, then stop them all."""
    tasks = [asyncio.ensure_future(job) for job in jobs]
    try:
        done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_EXCEPTION)
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
    for task in done:
        if not task.cancelled() and task.exception() is not None:
            raise task.exception()


async def wallpaper_session(stamp):
    """Draw the wallpaper with the current settings until they change."""
    view = make_view()
    ships, known = load_ships(), load_known()
    state = new_state(view)
    for old in DATA_DIR.glob("wallpaper_*.png"):  # left over from earlier versions
        try:
            old.unlink()
        except OSError:
            pass
    tidy_saved_maps()
    # Copies macOS kept from an earlier run, e.g. one stopped before it could tidy.
    await asyncio.to_thread(tidy_mac_wallpaper_copies, True)
    # Map, ships and planes all start together and none waits for another: a new
    # place needs a minute for its map, and the ship feed can take as long to answer.
    jobs = [settings_watcher(stamp), redraw_loop(view, ships, known, state),
            map_loader(view, state)]
    jobs += feed_jobs(view, ships, known, state)
    await run_jobs(jobs)


async def run_wallpaper():
    while True:
        stamp = settings_stamp()
        use_settings(load_settings())
        try:
            if has_place(CFG):
                log(f"showing {CFG['place'] or 'the chosen spot'} "
                    f"({CFG['latitude']:.4f}, {CFG['longitude']:.4f}), {CFG['radius_km']:g} km")
                await wallpaper_session(stamp)
            else:
                log("No place chosen yet. Run with --settings to choose one.")
                await settings_watcher(stamp)
        except SettingsChanged:
            log("settings changed: starting again with the new ones")


async def preview(seconds, output, apply):
    """Collect ships and planes for a while, then save one picture and stop."""
    view = make_view()
    state = new_state(view)
    ships, known = {}, load_known()
    tasks = [asyncio.ensure_future(job) for job in feed_jobs(view, ships, known, state)]
    try:  # the feeds connect while the map downloads
        picture, state["credits"], _ = await asyncio.to_thread(build_basemap, view)
        state["basemap"] = dimmed(picture)
    except Exception as error:
        print(f"The map could not be downloaded: {error!r}")
    await asyncio.sleep(max(0, seconds))
    for task in tasks:
        task.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)
    planes = list(state["planes"])
    image = await asyncio.to_thread(draw_wallpaper, state["basemap"], view, ships,
                                    state["status"], planes, state["credits"], [50])
    output = Path(output).resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    if output.suffix.lower() in (".jpg", ".jpeg"):
        image.save(output, quality=92, subsampling=0)
    else:
        image.save(output)
    print(f"{view.width}x{view.height}, {len(ships)} ships, {len(planes)} planes -> {output}")
    if apply:
        if IS_MAC:  # macOS remembers pictures by name, so give this one a new name
            copy = DATA_DIR / f"wallpaper_{int(time.time() * 10)}{output.suffix}"
            copy.write_bytes(output.read_bytes())
            output = copy
        how = set_wallpaper(output)
        print(f"wallpaper set ({how})" if how else "the wallpaper could not be set")
        return 0 if how else 1
    return 0


# ---------------------------------------------------------------- settings

def setup_wizard():
    """Ask the main questions in the terminal and save the answers."""
    settings = load_settings(use_env=False)

    def ask(question, default=""):
        hint = f" [{default}]" if default not in ("", None) else ""
        return input(f"{question}{hint}: ").strip() or str(default if default is not None else "")

    print("\nTransportFanatic setup. Press Enter to keep the value in [brackets].\n")
    while True:
        text = ask("Place to watch (a port, a town, or 'latitude, longitude')", settings["place"])
        if not text:
            continue
        if text == settings["place"] and has_place(settings):
            break
        try:
            found = find_places(text)
        except Exception as error:
            print(f"  Could not look that up ({error}). Check the internet connection, "
                  "or type coordinates like 34.7, 33.5")
            continue
        if not found:
            print("  Nothing found by that name. Try another spelling or a bigger town nearby.")
            continue
        for number, place in enumerate(found, start=1):
            print(f"  {number}. {place['name']}")
        try:
            chosen = found[int(ask("Which one", 1)) - 1 if len(found) > 1 else 0]
        except (ValueError, IndexError):
            continue
        settings.update(place=text, latitude=chosen["lat"], longitude=chosen["lon"])
        break
    settings["radius_km"] = ask("How far around it, in km", f"{settings['radius_km']:g}")
    settings["api_key"] = ask("AISStream key for ships (free at https://aisstream.io; "
                              "Enter to skip)", settings["api_key"])
    settings["ship_update_seconds"] = ask("Seconds between ship updates",
                                          settings["ship_update_seconds"])
    settings["planes"] = ask("Show planes too? (y/n)", "y" if settings["planes"] else "n")
    if clean_settings(settings)["planes"]:
        settings["plane_update_seconds"] = ask("Seconds between plane updates",
                                               settings["plane_update_seconds"])
    save_settings(clean_settings(settings))
    print(f"\nSaved to {SETTINGS_FILE}\n")


STOP_ANSWERS = {True: "Wallpaper stopped.", False: "The wallpaper was not running.",
                None: "The wallpaper is still running and could not be stopped. "
                      "End its Python process in Task Manager or Activity Monitor."}


def shown(value):
    """A setting as text for a box on screen, without losing digits of a position."""
    if value is None:
        return ""
    if isinstance(value, float):
        return f"{value:.5f}".rstrip("0").rstrip(".")
    return str(value)


def settings_window(start_after=True):
    """The settings window. True if the settings were saved."""
    import tkinter as tk
    from tkinter import messagebox, ttk

    settings = load_settings(use_env=False)
    root = tk.Tk()
    root.title("TransportFanatic settings")
    root.resizable(False, False)
    # Two tabs: the place and the map, then ships and planes side by side, each
    # with its own choices of what is shown on the map and in the list. Tabs and
    # columns keep the window small enough for a laptop screen.
    page = ttk.Frame(root, padding=16)
    page.grid()
    tabs = ttk.Notebook(page)
    tabs.grid(row=0, column=0, sticky="nsew")
    place_tab, craft_tab = ttk.Frame(tabs, padding=12), ttk.Frame(tabs, padding=12)
    tabs.add(place_tab, text="  Place and map  ")
    tabs.add(craft_tab, text="  Ships and planes  ")
    left, right = ttk.Frame(place_tab), ttk.Frame(place_tab)
    left.grid(row=0, column=0, sticky="nw")
    right.grid(row=0, column=1, sticky="nw", padx=(28, 0))
    ship_side, plane_side = ttk.Frame(craft_tab), ttk.Frame(craft_tab)
    ship_side.grid(row=0, column=0, sticky="nw")
    ttk.Separator(craft_tab, orient="vertical").grid(row=0, column=1, sticky="ns", padx=18)
    plane_side.grid(row=0, column=2, sticky="nw")
    bottom = ttk.Frame(page)
    bottom.grid(row=1, column=0, sticky="ew")
    col = [left]  # the part of the window being filled in
    values, found, saved, row = {}, [], [False], [0]

    def heading(text, big=False):
        ttk.Label(col[0], text=text, font=("", 12 if big else 10, "bold")).grid(
            row=row[0], column=0, columnspan=3, sticky="w", pady=(12 if row[0] else 0, 4))
        row[0] += 1

    def ticks(*pairs):
        """Several tick boxes side by side on one line: (key, text) pairs."""
        line = ttk.Frame(col[0])
        line.grid(row=row[0], column=0, columnspan=3, sticky="w", pady=1)
        for number, (key, text) in enumerate(pairs):
            values[key] = tk.BooleanVar(value=settings[key])
            ttk.Checkbutton(line, text=text, variable=values[key]).grid(
                row=0, column=number, sticky="w", padx=(0, 14))
        row[0] += 1

    def label(text, note=""):
        ttk.Label(col[0], text=text).grid(row=row[0], column=0, sticky="w", padx=(0, 12))
        if note:
            ttk.Label(col[0], text=note, foreground="#666666").grid(
                row=row[0], column=2, sticky="w", padx=(8, 0))

    def entry(key, text, width=10, note=""):
        values[key] = tk.StringVar(value=shown(settings[key]))
        label(text, note)
        ttk.Entry(col[0], textvariable=values[key], width=width).grid(
            row=row[0], column=1, columnspan=2 if width > 12 else 1, sticky="w", pady=2)
        row[0] += 1

    def tick(key, text):
        values[key] = tk.BooleanVar(value=settings[key])
        ttk.Checkbutton(col[0], text=text, variable=values[key]).grid(
            row=row[0], column=0, columnspan=3, sticky="w", pady=1)
        row[0] += 1

    def choice(key, text, note=""):
        values[key] = tk.StringVar(value=settings[key])
        label(text, note)
        ttk.Combobox(col[0], textvariable=values[key], values=CHOICES[key], width=13,
                     state="readonly").grid(row=row[0], column=1, sticky="w", pady=2)
        row[0] += 1

    def pick(event=None):
        place = found[matches.current()]
        values["latitude"].set(shown(place["lat"]))
        values["longitude"].set(shown(place["lon"]))
        looked_up[:] = [values["place"].get().strip(), values["latitude"].get(),
                        values["longitude"].get()]

    def find():
        root.config(cursor="watch")
        root.update_idletasks()
        try:
            found[:] = find_places(values["place"].get())
        except Exception as error:
            messagebox.showerror("TransportFanatic", "Could not look that place up.\n"
                                 f"Check the internet connection.\n\n{error}")
            return False
        finally:
            root.config(cursor="")
        if not found:
            messagebox.showinfo("TransportFanatic", "Nothing found by that name.\nTry another "
                                "spelling, a bigger town nearby, or type 'latitude, longitude'.")
            return False
        matches["values"] = [place["name"] for place in found]
        matches.current(0)
        pick()
        return True

    def save():
        new = dict(settings)
        new.update({key: value.get() for key, value in values.items()})
        new = clean_settings(new)
        typed = values["place"].get().strip()
        # A new name typed over the old one, with the old position still in the
        # boxes below it, means "go there": look it up rather than keep the old spot.
        renamed = (typed and typed != looked_up[0] and looked_up[1:] ==
                   [values["latitude"].get(), values["longitude"].get()])
        if renamed or not has_place(new):
            if not typed:
                tabs.select(place_tab)
                messagebox.showinfo("TransportFanatic", "Type a place name and press Find.")
                return
            if not find():
                return
            new.update(latitude=float(values["latitude"].get()),
                       longitude=float(values["longitude"].get()))
        save_settings(new)
        settings.update(new)
        for key, value in values.items():  # show what was really saved
            if not isinstance(new[key], bool):
                value.set(shown(new[key]))
        looked_up[:] = [new["place"], values["latitude"].get(), values["longitude"].get()]
        try:
            set_autostart(autostart.get())
        except Exception as error:
            log(f"autostart not changed: {error!r}")
        saved[0] = True
        if not start_after:
            root.destroy()
            return
        start_background()
        note.set("Saved. The wallpaper follows within a few seconds"
                 " (a new place needs a minute to download its map).")

    def stop():
        note.set(STOP_ANSWERS[stop_background()])

    heading("Where")
    values["place"] = tk.StringVar(value=settings["place"])
    # the place name and position that belong together: [name, latitude, longitude]
    looked_up = [settings["place"], shown(settings["latitude"]), shown(settings["longitude"])]
    label("Place")
    search = ttk.Frame(col[0])
    search.grid(row=row[0], column=1, columnspan=2, sticky="w", pady=2)
    box = ttk.Entry(search, textvariable=values["place"], width=48)
    box.grid(row=0, column=0)
    box.bind("<Return>", lambda event: find())
    ttk.Button(search, text="Find", command=find).grid(row=0, column=1, padx=(8, 0))
    row[0] += 1
    label("Matches")
    matches = ttk.Combobox(col[0], values=[], width=60, state="readonly")
    matches.grid(row=row[0], column=1, columnspan=2, sticky="w", pady=2)
    matches.bind("<<ComboboxSelected>>", pick)
    row[0] += 1
    entry("latitude", "Latitude", note="filled in by Find, or type your own")
    entry("longitude", "Longitude")
    entry("radius_km", "Radius (km)", note="how far the map reaches from that point")

    col[0], row[0] = right, 0
    heading("Map and charts")
    choice("map_style", "Map style")
    choice("charts", "Nautical chart", note="auto picks the best chart for the place")
    tick("chart_depth_colours", "Shade the sea by depth")
    tick("chart_depth_contours", "Depth contour lines")
    tick("chart_seamarks", "Buoys, lights and harbour symbols")

    heading("Screen")
    entry("screen_size", "Resolution", note="auto, or for example 3440x1440")
    entry("screen_inches", "Diagonal (inches)",
          note="e.g. 27: text is then the same real size on any screen (0 = not given)")

    entry("biggest_list_size", "Size of the list", note="percent of normal (50 to 200)")
    if IS_MAC:
        tick("tidy_mac_wallpaper_cache", "Remove the copies macOS keeps of old wallpapers")

    heading("Start-up")
    autostart = tk.BooleanVar(value=autostart_enabled())
    ttk.Checkbutton(col[0], text="Start with the computer", variable=autostart).grid(
        row=row[0], column=0, columnspan=3, sticky="w")
    row[0] += 1

    # The second tab: ships on one side, planes on the other.
    col[0], row[0] = ship_side, 0
    heading("Ships", big=True)
    tick("ships", "Show ships")
    entry("api_key", "AISStream key", width=36)
    ttk.Label(col[0], text="Free at https://aisstream.io (sign in, then API keys).\n"
              "Without a key the map and planes still work.", foreground="#666666").grid(
        row=row[0], column=1, columnspan=2, sticky="w")
    row[0] += 1
    entry("ship_update_seconds", "Update every", note="seconds")
    entry("ships_when_busy", "In busy places show", note="largest only (0 = all)")
    heading("On the map, each ship shows")
    ticks(("ship_label_name", "Name"), ("ship_label_flag", "Flag"),
          ("ship_label_speed", "Speed"), ("ship_label_destination", "Destination"))
    heading("In the list, bottom right")
    entry("biggest_list", "List the largest", note="ships (0 = no ship list)")
    tick("highlight_biggest", "Gold outline on those ships on the map")
    tick("ship_photos", "Photo of each ship")
    ticks(("ship_list_details", "Country, kind, size"), ("ship_list_status", "Speed, heading"))
    ticks(("ship_list_destination", "Destination"), ("ship_list_ids", "IMO and call sign"))

    col[0], row[0] = plane_side, 0
    heading("Planes", big=True)
    tick("planes", "Show planes")
    tick("planes_first", "Planes first: drawn over the ships, listed above them")
    entry("plane_update_seconds", "Move every", note="seconds, when plugged in")
    entry("plane_update_seconds_on_battery", "Move every", note="seconds, on battery")
    entry("plane_fetch_seconds", "Fetch every", note="seconds (real positions)")
    heading("Look")
    tick("plane_icons_by_type", "Icon by type (airliner, business jet, turboprop, light plane, helicopter)")
    choice("plane_colour_by", "Colour by", note="altitude, speed, type, or one colour")
    entry("plane_size", "Icon size", note="percent (50 to 250)")
    entry("plane_opacity", "Opacity", note="0.1 = faint, 1 = solid")
    heading("On the map, each plane shows")
    ticks(("plane_label_callsign", "Call sign"), ("plane_label_type", "Type"),
          ("plane_label_registration", "Registration"))
    ticks(("plane_label_altitude", "Altitude"), ("plane_label_speed", "Speed"))
    choice("plane_route_flags", "From/to flags", note="international = only abroad")
    heading("In the list, bottom right")
    entry("plane_list", "List", note="planes (0 = no plane list)")
    choice("plane_list_order", "Which", note="nearest the middle, lowest, highest, fastest")
    ticks(("plane_list_aircraft", "Aircraft and registration"),
          ("plane_list_flight", "Height, speed, heading"))
    ticks(("plane_list_route", "Airports it flies from and to"),)
    if has_place(settings):
        tabs.select(craft_tab)

    col[0], row[0] = bottom, 0
    note = tk.StringVar(value="Running now." if is_running() else "Not running yet.")
    ttk.Label(col[0], textvariable=note, foreground="#225588", wraplength=900).grid(
        row=row[0], column=0, columnspan=3, sticky="w", pady=(12, 6))
    row[0] += 1
    buttons = ttk.Frame(col[0])
    bottom.columnconfigure(0, weight=1)
    buttons.grid(row=row[0], column=0, columnspan=3, sticky="e")
    ttk.Button(buttons, text="Save and start", command=save).grid(row=0, column=0, padx=4)
    ttk.Button(buttons, text="Stop wallpaper", command=stop).grid(row=0, column=1, padx=4)
    ttk.Button(buttons, text="Close", command=root.destroy).grid(row=0, column=2, padx=4)
    root.mainloop()
    return saved[0]


def open_settings(start_after=True):
    """The settings window, or the questions in the terminal where there is no
    usable window toolkit. True if settings were saved."""
    try:
        import tkinter
        usable = not (IS_MAC and tkinter.TkVersion < 8.6)  # Apple's old Tk draws blank windows
    except ImportError:
        tkinter, usable = None, False
    if usable:
        try:
            return settings_window(start_after)
        except tkinter.TclError as error:
            log(f"settings window not available: {error!r}")
    if not (sys.stdin and sys.stdin.isatty()):
        log("no way to ask for settings here: edit settings.json by hand")
        return False
    setup_wizard()
    if start_after:
        start_background()
    return True


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="transport_fanatic", description="Live ships, planes and nautical charts as your "
        "desktop wallpaper. With no options it runs the wallpaper (and asks for settings "
        "the first time).")
    add = parser.add_argument
    add("--settings", action="store_true", help="open the settings window, then start")
    add("--setup", action="store_true", help="ask the main settings in the terminal instead")
    add("--start", action="store_true", help="start the wallpaper in the background")
    add("--stop", action="store_true", help="stop the wallpaper")
    add("--status", action="store_true", help="say whether it is running and where its files are")
    add("--autostart", choices=("on", "off"), help="start with the computer, or stop doing so")
    add("--run", action="store_true", help="run in this process (what --start and autostart use)")
    add("--preview", type=float, metavar="SECONDS",
        help="watch for this long, save one picture to --output and stop")
    add("--output", default="transport_fanatic_preview.jpg", help="where --preview saves the picture")
    add("--apply", action="store_true", help="with --preview: also set it as the wallpaper")
    add("--place", help="with --preview: a place name to use instead of the saved one")
    add("--lat", type=float, help="with --preview: latitude")
    add("--lon", type=float, help="with --preview: longitude")
    add("--radius-km", type=float, help="with --preview: radius in km")
    add("--size", help="with --preview: picture size, e.g. 1920x1080")
    add("--charts", choices=CHOICES["charts"], help="with --preview: chart source")
    add("--no-planes", action="store_true", help="with --preview: leave the planes out")
    add("--version", action="version", version=f"TransportFanatic {__version__}")
    args = parser.parse_args(argv)

    if args.setup:
        setup_wizard()
        return 0
    if args.settings:
        return 0 if open_settings() else 1
    if args.autostart:
        try:
            set_autostart(args.autostart == "on")
        except OSError as error:
            print(f"Could not change that: {error}")
            return 1
        print("TransportFanatic will start with the computer." if args.autostart == "on"
              else "TransportFanatic will no longer start with the computer.")
        return 0
    if args.stop:
        stopped = stop_background()
        print(STOP_ANSWERS[stopped])
        return 1 if stopped is None else 0
    if args.start:
        print("Started." if start_background() else "It is already running.")
        return 0
    if args.status:
        settings = load_settings()
        print(f"TransportFanatic {__version__}")
        print("Running:    " + ("yes" if is_running() else "no"))
        print("Place:      " + (f"{settings['place'] or '(unnamed)'} ({settings['latitude']:.4f}, "
                                f"{settings['longitude']:.4f}), radius {settings['radius_km']:g} km"
                                if has_place(settings) else "not chosen yet"))
        print("Ship key:   " + ("set" if settings["api_key"] else "not set (no ships)"))
        print("Autostart:  " + ("on" if autostart_enabled() else "off"))
        print(f"Files:      {DATA_DIR}")
        return 0

    if args.preview is not None:
        settings = load_settings()
        if args.place:
            found = find_places(args.place)
            if not found:
                print(f"No place found for '{args.place}'.")
                return 1
            settings.update(place=args.place, latitude=found[0]["lat"], longitude=found[0]["lon"])
        if args.lat is not None and args.lon is not None:
            settings.update(latitude=args.lat, longitude=args.lon)
        if args.radius_km:
            settings["radius_km"] = args.radius_km
        if args.size:
            settings["screen_size"] = args.size
        if args.charts:
            settings["charts"] = args.charts
        if args.no_planes:
            settings["planes"] = False
        use_settings(clean_settings(settings))
        if not has_place(CFG):
            print("No place chosen. Use --place NAME, or --lat and --lon.")
            return 1
        mac_stay_out_of_the_dock()
        return asyncio.run(preview(args.preview, args.output, args.apply))

    use_settings(load_settings())
    if not args.run and not has_place(CFG) and not open_settings(start_after=False):
        print("No place chosen yet. Run again with --settings.")
        return 1
    mac_stay_out_of_the_dock()  # after any settings window, which does need the Dock
    lock = take_lock()
    if lock is None:
        print("TransportFanatic is already running.")
        return 0
    try:
        PID_FILE.write_text(str(os.getpid()))
        asyncio.run(run_wallpaper())
    except KeyboardInterrupt:
        pass
    except Exception as error:
        log(f"stopped: {error!r}")
        raise
    finally:
        lock.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
