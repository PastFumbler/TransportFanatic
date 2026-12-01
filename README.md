# Ship Wallpaper

**Your desktop, as a live traffic chart.** Pick any harbour, strait or coastline in the world and a radius. Your wallpaper becomes a nautical chart of that water with the ships that are really there right now, and the aircraft overhead, moving in near real time.

Free, open source, for Windows and macOS. No account needed except a free AIS key for the ships.

![Time-lapse of New York harbour: ships on the official NOAA chart with aircraft crossing overhead](screenshots/live-new-york.gif)

*New York harbour on the official NOAA chart: five minutes of real traffic squeezed into seven seconds. Unedited output, shrunk to fit the page.*

## What you see

### Ships (live AIS)

- **Every vessel transmitting AIS in your area**, Class A and Class B, from the [AISStream](https://aisstream.io) network of shore receivers.
- **Colour by type**: tankers red, cargo green, passenger blue (AIS type codes 80–89, 70–79 and 60–69). Tugs, pilots, fishing boats, yachts and everything else are small white dots.
- **Arrowheads point along the course over ground** when a ship is making way (falling back to true heading). A ship at anchor or alongside is a round dot.
- **Track lines** behind each ship, from its last 30 reported positions.
- **Nameplates with the flag of registry**, worked out from the MMSI's country digits (MID). Plates dodge each other in a crowded anchorage and join back to their ship with a leader line.
- **"Largest ships in view" panel** with, for each ship:
  - name, flag state and type
  - length × beam and current draught, in metres
  - navigational status (under way, at anchor, moored, constrained by draught, …), speed in knots and compass heading
  - destination, decoded from the crew's UN/LOCODE entry (`EGPSD>CY LMS` becomes "Limassol, Cyprus"), and ETA
  - IMO number and call sign
  - a photo, looked up by IMO number on Wikimedia Commons
- Ships are remembered between restarts, and dropped after 20 minutes of silence.

### Aircraft (live ADS-B)

- **Every airborne aircraft over the area**, from the community feeders of [adsb.lol](https://adsb.lol). No key needed.
- **ICAO type designator beside each one** (`A20N`, `B77W`, `C208`, …) and the **flag of the country it is flying to**, from the flight number's usual route on [adsbdb](https://www.adsbdb.com).
- Icons are turned to the aircraft's track and **glide between fixes**: positions are fetched every 15 seconds and each aircraft is carried along its own track at its own ground speed in between.
- Drawn see-through and underneath the ships, so the shipping stays readable.

### Charts (picked automatically for your area)

The chart source is chosen by where you point it. Nothing to configure.

| Where | Source | What you get |
|---|---|---|
| United States waters | [NOAA ENC](https://nauticalcharts.noaa.gov/charts/noaa-enc.html), the official electronic charts | Depth areas, soundings, depth contours, obstructions, traffic separation schemes, buoys, beacons and lights with their characteristics (`Fl(2)W 15s 16.5m`) |
| European seas | [EMODnet Bathymetry](https://emodnet.ec.europa.eu/en/bathymetry) + [OpenSeaMap](https://www.openseamap.org) | High-resolution depth shading, depth contour lines, buoys, lights and harbour symbols |
| Everywhere else | [GEBCO](https://www.gebco.net) world grid + OpenSeaMap | Depth shading (coarser, about 450 m), buoys, lights and harbour symbols |

The land is [OpenTopoMap](https://opentopomap.org): relief shading, contour lines, towns, roads, railways and airports. A plain dark style is there too if you like your desktop calmer.

> **Not for navigation.** These charts are decoration. Positions are delayed and incomplete.

## Gallery

**Rotterdam, Europoort and the Maas approaches** (EMODnet depths and contours)
![Rotterdam](screenshots/rotterdam.jpg)

**Singapore Strait**, 336 vessels in a 22 km radius (GEBCO world depths, OpenSeaMap traffic lanes and anchorages)
![Singapore](screenshots/singapore.jpg)

**South coast of Cyprus: Limassol, Vasiliko and Larnaca**
![Cyprus](screenshots/cyprus.jpg)

**New York and New Jersey** (NOAA ENC)
![New York](screenshots/new-york.jpg)

**One spot, any radius**: Rotterdam from 6 km out to 100 km, all drawn from the same minute of data. At 100 km that was 4,017 vessels (every inland barge in the delta included) and 89 aircraft.
![The same place at five radii](screenshots/radius.gif)

All of these are the program's own output at 1920×1080, captured on 1 December 2026.

## Install

### Windows 10 / 11

Press **Start**, type **PowerShell**, open it, paste this line and press Enter:

```powershell
irm https://raw.githubusercontent.com/PastFumbler/ship-wallpaper/main/install.ps1 | iex
```

It fetches Python through Windows' own installer (winget) if you do not have it, opens the settings window, and sets the wallpaper to start with Windows. No administrator rights needed.

Prefer clicking? Download the [ZIP](https://github.com/PastFumbler/ship-wallpaper/archive/refs/heads/main.zip), unzip it and double-click **install.bat**.

### macOS

Open **Terminal** (Cmd+Space, type "Terminal"), paste this line and press Return:

```bash
curl -fsSL https://raw.githubusercontent.com/PastFumbler/ship-wallpaper/main/install.sh | bash
```

It asks where you want to look, then starts the wallpaper and sets it to start at login. It uses the Python that comes with Apple's developer tools; if macOS offers to install those, say yes and run the line again.

### Get a ship key (free, two minutes)

Ships come from AISStream, which wants a free key:

1. Go to <https://aisstream.io> and sign in (GitHub or Google).
2. Open **API Keys** and create one.
3. Paste it into the settings.

Without a key you still get the chart and the aircraft.

## Settings

![The settings window](screenshots/settings-window.png)

Type a place, press **Find**, choose a radius, press **Save and start**. A running wallpaper picks up any change within a few seconds; a new place takes a minute to download its map, which is then kept.

Everything is stored in `settings.json` (run `--status` to see where), which you can also edit by hand:

| Setting | Default | What it does |
|---|---|---|
| `place` | | The name you searched for |
| `latitude`, `longitude` | | Centre of the map |
| `radius_km` | `40` | Distance from the centre to the nearest screen edge, 1–500 km |
| `api_key` | | Your AISStream key |
| `ship_update_seconds` | `60` | How often ship positions are redrawn |
| `planes` | `true` | Show aircraft |
| `plane_update_seconds` | `2` (macOS `15`) | How often aircraft move, on mains power |
| `plane_update_seconds_on_battery` | `30` (macOS `60`) | … and on battery |
| `plane_fetch_seconds` | `15` | How often real aircraft positions are fetched |
| `plane_opacity` | `0.6` | How solid the aircraft are drawn |
| `map_style` | `topo` | `topo` or `dark` |
| `map_brightness` | `1.0` | Below 1 dims the map behind your icons |
| `charts` | `auto` | `auto`, `noaa`, `emodnet`, `gebco` or `off` |
| `chart_depth_colours` | `true` | Shade the sea by depth |
| `chart_depth_style` | `blue` | `blue` (calm) or `rainbow` (as supplied) |
| `chart_depth_contours` | `true` | Depth contour lines |
| `chart_seamarks` | `true` | Buoys, lights, harbour symbols |
| `biggest_list` | `5` | How many of the largest ships to list, 0–8 |
| `ship_photos` | `true` | Look up a photo for listed ships |
| `use_vesselfinder` | `false` | Also try vesselfinder.com for photos. Those are copyrighted: private desktops only |
| `forget_after_minutes` | `20` | Drop a ship after this much silence |
| `trail_points` | `30` | Length of the track line behind each ship |
| `pause_drawing_on_battery` | `false` | Only redraw while plugged in |
| `screen_size` | `auto` | Or a fixed size such as `2560x1440` |

## Commands

The installer prints the full command for your computer. In short:

```
ship_wallpaper.py --settings     open the settings window, then start
ship_wallpaper.py --setup        ask the main settings in the terminal instead
ship_wallpaper.py --start        start in the background
ship_wallpaper.py --stop         stop
ship_wallpaper.py --status       is it running, and where are its files
ship_wallpaper.py --autostart on|off
ship_wallpaper.py --preview 120 --place "Strait of Gibraltar" --radius-km 30 --output gib.jpg
```

`--preview` watches for the given number of seconds and saves one picture without touching your wallpaper. That is how the screenshots on this page were made. Give it five minutes or more: ships only announce their name, type and size every six minutes.

## Good to know

- **Coverage depends on volunteers.** AIS and ADS-B both come from receivers on land. Busy coasts are covered well; mid-ocean is empty, and some regions have few receivers.
- **Types are coarse.** AIS only says "cargo", so a container ship and a bulk carrier look the same; a cruise ship and a ferry are both "passenger".
- **It is light.** One small Python process. The map is downloaded once per place and kept. On battery, aircraft update less often by themselves.
- **macOS** sets the picture on every screen for the Space you are in. Aircraft move every 15 seconds by default there, because macOS fades between wallpapers.
- **Privacy.** The only things sent anywhere are the map area you chose (to the chart, ship and aircraft services) and the place name you search for (to OpenStreetMap). No analytics, no account.

## Uninstall

Windows (PowerShell):

```powershell
$app = "$env:LOCALAPPDATA\ShipWallpaper"
& "$app\app\venv\Scripts\python.exe" "$app\app\ship_wallpaper.py" --stop
& "$app\app\venv\Scripts\python.exe" "$app\app\ship_wallpaper.py" --autostart off
Remove-Item $app -Recurse
```

macOS (Terminal):

```bash
APP="$HOME/Library/Application Support/ShipWallpaper"
"$APP/app/venv/bin/python" "$APP/app/ship_wallpaper.py" --stop
"$APP/app/venv/bin/python" "$APP/app/ship_wallpaper.py" --autostart off
rm -rf "$APP"
```

Then choose any wallpaper you like in your system settings.

## Something not working?

Look at `log.txt` in the data folder (`--status` shows where). The usual causes:

- **No ships:** the key is missing or mistyped, or nobody has a receiver near that water.
- **"connecting to ship feed" for a long time:** AISStream is busy. It keeps trying by itself.
- **Plain dark background:** the map could not be downloaded yet. It retries.

## Credits

Map © [OpenStreetMap](https://www.openstreetmap.org/copyright) contributors, SRTM; map style © [OpenTopoMap](https://opentopomap.org) (CC-BY-SA). Charts: NOAA Office of Coast Survey; EMODnet Bathymetry Consortium; GEBCO Compilation Group; [OpenSeaMap](https://www.openseamap.org) contributors. Ships: [aisstream.io](https://aisstream.io). Aircraft: [adsb.lol](https://adsb.lol) (ODbL) and [adsbdb.com](https://www.adsbdb.com). Ship photos in the screenshots: [Wikimedia Commons](https://commons.wikimedia.org), under each photo's own free licence. Port names: UN/LOCODE. Flags: [flagcdn.com](https://flagcdn.com).

Please be gentle with these free services: the defaults already are.

## Licence

[MIT](LICENSE).
