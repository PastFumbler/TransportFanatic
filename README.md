# TransportFanatic

**Your desktop, as a live traffic chart.** Pick any harbour, strait or coastline in the world and a radius. Your wallpaper becomes a nautical chart of that water with the ships that are really there right now, and the aircraft overhead, moving in near real time.

Free, open source, for Windows and macOS. No account needed except a free AIS key for the ships.

![Time-lapse of New York harbour: ships on the official NOAA chart with aircraft crossing overhead](screenshots/live-new-york.gif)

*New York harbour on the official NOAA chart: five minutes of real traffic squeezed into seven seconds. Unedited output, shrunk to fit the page.*

## Install

### Windows 10 / 11

1. **[Download the ZIP](https://github.com/PastFumbler/TransportFanatic/archive/refs/heads/main.zip).**
2. **Unzip it**: right-click the downloaded file and choose **Extract All**.
3. In the unzipped folder, **double-click `install.bat`**. If Windows asks whether to run it, choose **Run**.
4. The settings window opens. Type a place, press **Find**, then press **Save and start**.

That is all: your wallpaper is now live, and it starts with Windows from now on. The installer fetches Python through Windows' own installer (winget) if you do not have it. No administrator rights needed.

**To open it again later**, double-click **`start.bat`** in the same folder, or open the Start Menu and type **TransportFanatic**.

**To update**, download the ZIP again, unzip it and double-click **`start.bat`** in the new folder: it notices the newer version, installs it, and opens the settings.

<details>
<summary>Rather paste one line into PowerShell?</summary>

Press **Start**, type **PowerShell**, open it, paste this line and press Enter. It does the same as `install.bat`.

```powershell
irm https://raw.githubusercontent.com/PastFumbler/TransportFanatic/main/install.ps1 | iex
```

</details>

### macOS

1. **[Download the ZIP](https://github.com/PastFumbler/TransportFanatic/archive/refs/heads/main.zip).** Safari unzips it for you; otherwise double-click the downloaded file.
2. In the unzipped folder, **double-click `install.command`**. A Terminal window opens.
3. Answer its questions: where you want to look, and how far around.

That is all: the wallpaper starts, and it starts again at every login. The installer uses the newest working Python 3 it finds, or the one that comes with Apple's developer tools; if macOS offers to install those, say yes and double-click `install.command` again.

**If macOS will not open `install.command`** because it was downloaded from the internet: right-click it and choose **Open**, or, on macOS 15 and later, open **System Settings → Privacy & Security** and press **Open Anyway**. Or skip the ZIP and use the one line below.

**To open the settings again later**, double-click **TransportFanatic Settings** in the Applications folder inside your home folder.

<details>
<summary>Rather paste one line into Terminal?</summary>

Open **Terminal** (Cmd+Space, type "Terminal"), paste this line and press Return. It does the same as `install.command`, and macOS does not ask about opening a downloaded file.

```bash
curl -fsSL https://raw.githubusercontent.com/PastFumbler/TransportFanatic/main/install.sh | bash
```

</details>

### Get a ship key (free, two minutes)

> **Heads-up:** AISStream has announced that it will shut down on 31 December 2026. Ships will stop appearing then unless another ship source has been added by that time; the chart and the aircraft are not affected.

Ships come from AISStream, which wants a free key:

1. Go to <https://aisstream.io> and sign in (GitHub or Google).
2. Open **API Keys** and create one.
3. Paste it into the settings.

Without a key you still get the chart and the aircraft.

## What you see

### Ships (live AIS)

- **Every vessel transmitting AIS in your area**, Class A and Class B, from the [AISStream](https://aisstream.io) network of shore receivers.
- **Colour by type**: tankers red, cargo green, passenger blue (AIS type codes 80–89, 70–79 and 60–69). Tugs, pilots, fishing boats, yachts and everything else are small white dots, with no arrow, track or nameplate.
- **Arrowheads point along the course over ground** when a ship is making way (falling back to true heading). A ship at anchor or alongside is a round dot.
- **Track lines** behind each tanker, cargo and passenger ship, from its last 30 reported positions.
- **Nameplates with the flag of registry**, worked out from the MMSI's country digits (MID). Plates dodge each other in a crowded anchorage and join back to their ship with a leader line.
- **Busy harbours stay readable.** With more than 40 tankers, cargo and passenger ships in view (Rotterdam has over two thousand vessels), only the 10 largest are drawn, so you see the giants instead of a carpet of labels. The number is yours to set, or switch it off to see everything.
- **The largest ships are picked out in gold** on the map (a thin gold ring and a gold-edged nameplate), so you can find the giants at a glance. Can be switched off.
- **"Largest ships in view" panel** with, for each ship:
  - name, flag state and type
  - length × beam and current draught, in metres
  - navigational status (under way, at anchor, moored, constrained by draught, …), speed in knots and compass heading
  - destination, decoded from the crew's UN/LOCODE entry (`EGPSD>CY LMS` becomes "Limassol, Cyprus"), and ETA
  - IMO number and call sign
  - a photo, searched for on Wikimedia Commons and Wikidata by IMO number, MMSI number and name. Small boats without an IMO number are found too, when a photo names them and was taken nearby or names the place you are watching, so a namesake on another continent is not shown
- Ships are remembered between restarts, and dropped after 20 minutes of silence.

### Aircraft (live ADS-B)

- **Airborne aircraft over the area**, from the community feeders of [adsb.fi](https://adsb.fi), or of [adsb.lol](https://adsb.lol) when that one is not answering. No key needed.
- **An icon for each kind of aircraft**: airliner, business jet, turboprop, light propeller plane, helicopter, military jet and glider. The kind comes from the size class each aircraft broadcasts and its ICAO type designator, so a Cessna 172 looks like a Cessna, not a 737.
- **Coloured by altitude** (orange near the ground through green to violet at 40,000 ft), or by speed, by kind, or all one colour. The key in the bottom strip shows the scale.
- **A label beside each one**, made of what you pick: the ATC call sign (the flight number with its airline code for airliners, `UAL2148`, or the tail number for private planes, `N6869T`), the ICAO type (`A20N`, `C172`), the registration, altitude and speed. Then **where it is flying from and to**: the flag of the country it left, an arrow, and the flag of the country it is bound for, from the flight number's usual route on [adsbdb](https://www.adsbdb.com). The flags can be shown always, only for international flights (so US-to-US flights carry none), or never. Labels never sit on top of each other: in a busy spot some aircraft go without one.
- **"Planes nearest the middle" list** beside the ships (or instead of them), with call sign and airline, aircraft type and registration, altitude, speed and heading, and the airports it flies between. You can list the lowest, highest or fastest instead.
- Icons are turned to the aircraft's track and **glide between fixes**: positions are fetched every 15 seconds and each aircraft is carried along its own track at its own ground speed in between.
- Drawn see-through and underneath the ships, so the shipping stays readable, or **planes first**: drawn over the ships and listed above them, for those who watch the sky more than the sea.

![Salt Lake City, aircraft only: light planes, business jets, turboprops, helicopters and airliners, coloured by altitude](screenshots/salt-lake-city.jpg)
*Salt Lake City with ships switched off, captured on 2 December 2026: Cessnas, Pipers and Diamonds over the valley, Embraer and Boeing jets, a Pilatus PC-12, helicopters, and two F-5s on the left.*

### Charts (picked automatically for your area)

The chart source is chosen by where you point it. Nothing to configure.

| Where | Source | What you get |
|---|---|---|
| United States waters | [NOAA ENC](https://nauticalcharts.noaa.gov/charts/noaa-enc.html), the official electronic charts | Depth areas, soundings, depth contours, obstructions, traffic separation schemes, buoys, beacons and lights with their characteristics (`Fl(2)W 15s 16.5m`) |
| European seas | [EMODnet Bathymetry](https://emodnet.ec.europa.eu/en/bathymetry) + [OpenSeaMap](https://www.openseamap.org) | High-resolution depth shading, depth contour lines, buoys, lights and harbour symbols |
| Everywhere else | [GEBCO](https://www.gebco.net) world grid + OpenSeaMap | Depth shading (coarser, about 450 m), buoys, lights and harbour symbols |

The land comes in eight styles: **topo** (OpenTopoMap: relief shading, contour lines, towns, roads, railways and airports), **dark** and **light** (calm, so the ships stand out), **street**, **atlas**, **satellite** (aerial photographs), **ocean** (seabed relief) and **natgeo** (National Geographic's classic look).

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

## Settings

![The settings window](screenshots/settings-window.png)

**To open the settings again later:** on Windows, open the Start Menu and type **TransportFanatic**, or type `transportfanatic` in PowerShell, or double-click **start.bat** from the downloaded ZIP. On macOS, double-click **TransportFanatic Settings** in the Applications folder inside your home folder.

Type a place, press **Find**, choose a radius, press **Save and start**. A running wallpaper picks up any change within a few seconds; a new place takes a minute to download its map, which is then kept.

The window has two tabs. **Place and map** holds the place, map style, charts and screen. **Ships and planes** has ships on one side and planes on the other, each with its own choices: whether it is shown at all, what its label on the map says, and what goes in the list bottom right.

Everything is stored in `settings.json` (run `--status` to see where), which you can also edit by hand:

| Setting | Default | What it does |
|---|---|---|
| `place` | | The name you searched for |
| `latitude`, `longitude` | | Centre of the map |
| `radius_km` | `40` | Distance from the centre to the nearest screen edge, 1–500 km. Aircraft are only available within 250 nautical miles (about 460 km) of the centre, so above roughly 225 km the outer parts of the screen show none |
| `ships` | `true` | Show ships (even with a key, `false` leaves them out) |
| `api_key` | | Your AISStream key |
| `ship_update_seconds` | `60` | How often ship positions are redrawn |
| `planes` | `true` | Show aircraft |
| `plane_update_seconds` | `2` (macOS `15`) | How often aircraft move, on mains power |
| `plane_update_seconds_on_battery` | `30` (macOS `60`) | … and on battery |
| `plane_fetch_seconds` | `15` | How often real aircraft positions are fetched |
| `plane_opacity` | `0.6` | How solid the aircraft are drawn |
| `plane_size` | `100` | Size of the aircraft icons, in percent (50–250) |
| `planes_first` | `false` | Draw aircraft over the ships and list them above the ships |
| `plane_icons_by_type` | `true` | A different icon for each kind of aircraft; `false` draws them all as airliners |
| `plane_colour_by` | `altitude` | `altitude`, `speed`, `type` or `single` (one colour) |
| `plane_label_callsign` | `true` | ATC call sign on the label |
| `plane_label_type` | `true` | ICAO type code on the label |
| `plane_label_registration` | `false` | Registration on the label (not repeated when it is also the call sign) |
| `plane_label_altitude` | `false` | Altitude in feet on the label |
| `plane_label_speed` | `false` | Ground speed in knots on the label |
| `plane_route_flags` | `all` | Flags of where it flies from and to: `all`, `international` (only when the two countries differ) or `off` |
| `plane_list` | `3` | How many aircraft to list bottom right, 0–8 |
| `plane_list_order` | `nearest` | Which ones: `nearest` the middle of the map, `lowest`, `highest` or `fastest` |
| `plane_list_aircraft`, `plane_list_flight`, `plane_list_route` | `true` | The list's lines: type and registration; altitude, speed and heading; the airports |
| `map_style` | `topo` | `topo`, `dark`, `light`, `street`, `atlas`, `satellite`, `ocean` or `natgeo` |
| `map_brightness` | `1.0` | Below 1 dims the map behind your icons |
| `charts` | `auto` | `auto`, `noaa`, `emodnet`, `gebco` or `off` |
| `chart_depth_colours` | `true` | Shade the sea by depth |
| `chart_depth_style` | `blue` | `blue` (calm) or `rainbow` (as supplied) |
| `chart_depth_contours` | `true` | Depth contour lines |
| `chart_seamarks` | `true` | Buoys, lights, harbour symbols |
| `biggest_list` | `5` | How many of the largest ships to list, 0–8 |
| `biggest_list_size` | `100` | Size of that list, in percent of normal (50–200) |
| `ships_when_busy` | `10` | In a busy place (over 40 tankers, cargo and passenger ships in view) show only this many of the largest and hide the rest. 0 shows everything |
| `highlight_biggest` | `true` | A thin gold outline on the map around the ships in that list, which also get first pick of the name-plate spots |
| `ship_photos` | `true` | Look up a photo for listed ships. Searches run in the background and never hold up the picture |
| `ship_label_name`, `ship_label_flag` | `true` | Name and flag on each ship's nameplate |
| `ship_label_speed`, `ship_label_destination` | `false` | Speed and destination on the nameplate too |
| `ship_list_details`, `ship_list_status`, `ship_list_destination`, `ship_list_ids` | `true` | The list's lines: country, kind and size; status, speed and heading; destination and ETA; IMO number and call sign |
| `use_vesselfinder` | `false` | Also try vesselfinder.com when the free sources have nothing. It has a photo of most ships and small boats (about nine in ten in testing, against one in three without it), but those photos are copyrighted: for your own desktop only, never for screenshots you publish |
| `forget_after_minutes` | `20` | Drop a ship after this much silence |
| `trail_points` | `30` | Length of the track line behind each coloured ship |
| `pause_drawing_on_battery` | `false` | Only redraw while plugged in |
| `screen_size` | `auto` | Or a fixed size such as `2560x1440` |
| `screen_inches` | `0` | Your screen's diagonal in inches, e.g. `27` or `34`. Text, markers and the list are then drawn the same real size on any screen; with `0` they simply scale with the picture's height |
| `tidy_mac_wallpaper_cache` | `true` | macOS only: remove the copies macOS keeps of earlier wallpapers (see Good to know) |

## Commands

On Windows the installer adds a `transportfanatic` command: on its own it opens the settings, and it takes the options below (`transportfanatic --status`). Anywhere else, run the script with the Python the installer set up; it prints the full command for your computer. In short:

```
transport_fanatic.py --settings     open the settings window, then start
transport_fanatic.py --setup        ask the main settings in the terminal instead
transport_fanatic.py --start        start in the background
transport_fanatic.py --stop         stop
transport_fanatic.py --status       is it running, and where are its files
transport_fanatic.py --autostart on|off
transport_fanatic.py --preview 120 --place "Strait of Gibraltar" --radius-km 30 --output gib.jpg
```

`--preview` watches for the given number of seconds and saves one picture without touching your wallpaper. That is how the screenshots on this page were made. Give it five minutes or more: ships only announce their name, type and size every six minutes.

## Good to know

- **Coverage depends on volunteers.** AIS and ADS-B both come from receivers on land. Busy coasts are covered well; mid-ocean is empty, and some regions have few receivers.
- **Types are coarse.** AIS only says "cargo", so a container ship and a bulk carrier look the same; a cruise ship and a ferry are both "passenger".
- **It is light.** One small Python process. The map is downloaded once per place and kept, for the last eight places and styles; older ones are removed. On battery, aircraft update less often by themselves.
- **It does not fill your disk.** It keeps only the last two pictures it made. macOS, however (Sonoma and later), quietly keeps its own full-size copy of every picture that has ever been the wallpaper and never clears them out; with the picture changing every 15 seconds that can reach hundreds of gigabytes in a day or two. TransportFanatic removes those copies once a minute, apart from the newest few, and at each start clears whatever an earlier run left behind. Only that one folder of wallpaper copies is touched. macOS may ask once whether Python may access data from other apps: say yes, or the copies cannot be removed (the log then says so). It can be switched off with `tidy_mac_wallpaper_cache`. Windows keeps a single copy, so nothing builds up there.
- **macOS** sets the picture on every screen for the Space you are in. Aircraft move every 15 seconds by default there, because macOS fades between wallpapers.
- **Privacy.** No analytics, no account. The program talks only to the services listed under Credits: the map area you chose goes to the map, chart, ship and aircraft services; the IMO number, MMSI number and name of each listed ship go to Wikimedia Commons and Wikidata to find photos, and to vesselfinder.com as well if you switch `use_vesselfinder` on (turn `ship_photos` off to skip all of this); flight numbers go to adsbdb for destinations; the place name you search for goes to OpenStreetMap; your AIS key goes to AISStream. Each of them sees your IP address.
- **The date line.** A view that crosses 180° longitude (Fiji, the Aleutians) shows ships and aircraft on one side of the line only.

## Uninstall

Windows (PowerShell):

```powershell
$app = "$env:LOCALAPPDATA\TransportFanatic"
& "$app\app\venv\Scripts\python.exe" "$app\app\transport_fanatic.py" --stop
& "$app\app\venv\Scripts\python.exe" "$app\app\transport_fanatic.py" --autostart off
Remove-Item $app -Recurse
Remove-Item "$env:APPDATA\Microsoft\Windows\Start Menu\Programs\TransportFanatic settings.lnk"
Remove-Item "$env:LOCALAPPDATA\Microsoft\WindowsApps\transportfanatic.cmd"
```

macOS (Terminal):

```bash
APP="$HOME/Library/Application Support/TransportFanatic"
"$APP/app/venv/bin/python" "$APP/app/transport_fanatic.py" --stop
"$APP/app/venv/bin/python" "$APP/app/transport_fanatic.py" --autostart off
rm -rf "$APP" "$HOME/Applications/TransportFanatic Settings.command"
```

Then choose any wallpaper you like in your system settings.

## Something not working?

Look at `log.txt` in the data folder (`--status` shows where). The usual causes:

- **No ships:** the key is missing or mistyped, or nobody has a receiver near that water.
- **"waiting for the ship feed to answer":** normal for the first half minute or so. AISStream is slow to accept connections (24–45 seconds when measured in December 2026); the map and aircraft carry on meanwhile and the ships appear once it answers. If it goes on for many minutes the service is down; the program keeps trying by itself.
- **Plain dark background:** the map could not be downloaded yet. It retries.

## Credits

Map © [OpenStreetMap](https://www.openstreetmap.org/copyright) contributors, SRTM; map style © [OpenTopoMap](https://opentopomap.org) (CC-BY-SA). The atlas, satellite, ocean and natgeo styles: © [Esri](https://www.esri.com) and its data providers (Maxar, Earthstar Geographics, GEBCO, NOAA, Garmin, National Geographic). Charts: NOAA Office of Coast Survey; EMODnet Bathymetry Consortium; GEBCO Compilation Group; [OpenSeaMap](https://www.openseamap.org) contributors. Ships: [aisstream.io](https://aisstream.io). Aircraft: [adsb.fi](https://adsb.fi), [adsb.lol](https://adsb.lol) (ODbL) and [adsbdb.com](https://www.adsbdb.com). Ship photos: [Wikimedia Commons](https://commons.wikimedia.org) and [Wikidata](https://www.wikidata.org); optionally [VesselFinder](https://www.vesselfinder.com). Port names: UN/LOCODE. Flags: [flagcdn.com](https://flagcdn.com).

The screenshots and GIFs on this page contain map, chart and photo material from those sources, which stays under its own terms and is not covered by this project's licence. The ship photos in them are from [Wikimedia Commons](https://commons.wikimedia.org), cropped to fit:

| Ship in the screenshot | Photo | Author | Licence |
|---|---|---|---|
| MSC Lirica | [Croisiére MSC LIRICA à quai à casablanca](https://commons.wikimedia.org/wiki/File:Croisi%C3%A9re_MSC_LIRICA_%C3%A0_quai_%C3%A0_casablanca.jpg) | Farid mernissi | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |
| Attila | [Navire BIRTE au port de Casablanca](https://commons.wikimedia.org/wiki/File:Navire_BIRTE_au_port_de_Casablanca.jpg) | Farid mernissi | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |
| Carmelia | [General cargo ships 'Mick' and 'Türk Yildizi-4' in the port of Haifa](https://commons.wikimedia.org/wiki/File:General_cargo_ships_%27Mick%27_(dship_Carriers)_and_%27T%C3%BCrk_Yildizi-4%27_in_the_port_of_Haifa,_Israel_-_2023-03-11_(DSC1193).jpg) | DmitTrix | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |
| MSC Juliana III | [Cargo ship approaching to Puerto Rico 2019-10-27](https://commons.wikimedia.org/wiki/File:Cargo_ship_approaching_to_Puerto_Rico_2019-10-27.jpg) | Alexey Komarov | [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/) |
| Ever Aeon | [Container ship Ever Aeon, Burchardkai, Hamburg](https://commons.wikimedia.org/wiki/File:Container_ship_Ever_Aeon_-_IMO9943279_-_moored_at_Container_Terminal_Burchardkai,_Hamburg-9456.jpg) | Raimond Spekking | [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/) |
| Michalis Jr | [Bao May, Mississippihaven, Port of Rotterdam](https://commons.wikimedia.org/wiki/File:Bao_May_(ship,_2010)_IMO_9410155,_Mississippihaven,_Port_of_Rotterdam_pic1.JPG) | Alf van Beem | Public domain |
| MSC Madhu B | [MSC MADHU B](https://commons.wikimedia.org/wiki/File:MSC_MADHU_B_(41037199431).jpg) | kees torn | [CC BY-SA 2.0](https://creativecommons.org/licenses/by-sa/2.0/) |
| Stena Hollandica | [Breakfast on the Stena Hollandica](https://commons.wikimedia.org/wiki/File:Breakfast_on_the_Stena_Hollandica_(11355376793).jpg) | Clay Gilliland | [CC BY-SA 2.0](https://creativecommons.org/licenses/by-sa/2.0/) |
| Queen Victoria | [Cunard Queen Victoria in Lahaina, Hawaii](https://commons.wikimedia.org/wiki/File:2016-02-13_Cunard_Queen_Victoria_in_Lahaina_Hawaii.jpg) | Gary Bembridge | [CC BY 2.0](https://creativecommons.org/licenses/by/2.0/) |

The program finds photos by IMO number first, then by MMSI number and by name, so now and then the picture shows the ship under an earlier name, or sharing the frame with another. A name match is only accepted with supporting evidence (the photo is filed under that vessel, was taken nearby, or names the place you are watching); when in doubt it shows no photo rather than a namesake.

Please be gentle with these free services: the defaults already are.

## Licence

[MIT](LICENSE) for the program itself.
