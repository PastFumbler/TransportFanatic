#!/usr/bin/env bash
# Ship Wallpaper installer for macOS.
#
#   curl -fsSL https://raw.githubusercontent.com/PastFumbler/TransportFanatic/main/install.sh | bash
#
# Puts the program in ~/Library/Application Support/ShipWallpaper/app with its
# own private Python packages, asks where you want to look, and starts the
# wallpaper. Nothing needs sudo. Run it again any time to update.
set -euo pipefail

REPO="PastFumbler/TransportFanatic"
RAW="https://raw.githubusercontent.com/$REPO/main"
if [ "$(uname -s)" = "Darwin" ]; then
    HOME_DIR="$HOME/Library/Application Support/ShipWallpaper"
else
    HOME_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/ShipWallpaper"
fi
APP="${SHIPWALLPAPER_HOME:-$HOME_DIR}/app"
SCRIPT="$APP/ship_wallpaper.py"

if [ "$(uname -s)" != "Darwin" ] && [ -z "${SHIPWALLPAPER_NO_SETUP:-}" ]; then
    echo "Ship Wallpaper works on macOS and Windows only."
    exit 1
fi

echo
echo "Installing Ship Wallpaper..."

# The newest Python 3 that works. "Works" includes being able to make a secure
# connection: Python from python.org cannot until its "Install Certificates"
# step has been run, and would install fine but then download nothing.
SECURE='import socket, ssl
ssl.create_default_context().wrap_socket(
    socket.create_connection(("raw.githubusercontent.com", 443), 15),
    server_hostname="raw.githubusercontent.com").close()'
PYTHON=""
for candidate in ${SHIPWALLPAPER_PYTHON:-} python3.13 python3.12 python3.11 python3.10 python3 /usr/bin/python3; do
    if command -v "$candidate" >/dev/null 2>&1 &&
        "$candidate" -c 'import sys; sys.exit(sys.version_info < (3, 9))' >/dev/null 2>&1 &&
        "$candidate" -c "$SECURE" >/dev/null 2>&1; then
        PYTHON="$candidate"
        break
    fi
done
if [ -z "$PYTHON" ]; then
    echo "Python 3 is needed and was not found."
    echo "Install it from https://www.python.org/downloads/ (or run: xcode-select --install)"
    echo "and then run this installer again."
    exit 1
fi

mkdir -p "$APP"
if [ -x "$APP/venv/bin/python" ] && [ -f "$SCRIPT" ]; then
    "$APP/venv/bin/python" "$SCRIPT" --stop >/dev/null 2>&1 || true  # updating
fi
if [ -n "${SHIPWALLPAPER_SOURCE:-}" ]; then
    cp "$SHIPWALLPAPER_SOURCE/ship_wallpaper.py" "$SCRIPT"
else
    curl -fsSL "$RAW/ship_wallpaper.py" -o "$SCRIPT"
fi

if [ ! -x "$APP/venv/bin/python" ]; then
    "$PYTHON" -m venv "$APP/venv"
fi
"$APP/venv/bin/python" -m pip install --quiet --disable-pip-version-check --upgrade pip
"$APP/venv/bin/python" -m pip install --quiet --disable-pip-version-check --upgrade pillow websockets

echo "Installed."
if [ -n "${SHIPWALLPAPER_NO_SETUP:-}" ]; then
    exit 0
fi

# The questions are read from the keyboard even when this script came through a pipe.
"$APP/venv/bin/python" "$SCRIPT" --setup </dev/tty
"$APP/venv/bin/python" "$SCRIPT" --autostart on
"$APP/venv/bin/python" "$SCRIPT" --start

echo
echo "Your wallpaper will change in a minute or so, once the map has downloaded."
echo "To change settings later, run:"
echo "  \"$APP/venv/bin/python\" \"$SCRIPT\" --setup"
