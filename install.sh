#!/usr/bin/env bash
# TransportFanatic installer for macOS.
#
#   curl -fsSL https://raw.githubusercontent.com/PastFumbler/TransportFanatic/main/install.sh | bash
#
# or double-click install.command from the downloaded ZIP, which runs this file.
#
# Puts the program in ~/Library/Application Support/TransportFanatic/app with its
# own private Python packages, asks where you want to look, and starts the
# wallpaper. Nothing needs sudo. Run it again any time to update.
set -euo pipefail

REPO="PastFumbler/TransportFanatic"
RAW="https://raw.githubusercontent.com/$REPO/main"
if [ "$(uname -s)" = "Darwin" ]; then
    HOME_DIR="$HOME/Library/Application Support/TransportFanatic"
else
    HOME_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/TransportFanatic"
fi
APP="${TRANSPORTFANATIC_HOME:-$HOME_DIR}/app"
SCRIPT="$APP/transport_fanatic.py"

if [ "$(uname -s)" != "Darwin" ] && [ -z "${TRANSPORTFANATIC_NO_SETUP:-}" ]; then
    echo "TransportFanatic works on macOS and Windows only."
    exit 1
fi

echo
echo "Installing TransportFanatic..."

# The newest Python 3 that works. "Works" includes being able to make a secure
# connection: Python from python.org cannot until its "Install Certificates"
# step has been run, and would install fine but then download nothing.
SECURE='import socket, ssl
ssl.create_default_context().wrap_socket(
    socket.create_connection(("raw.githubusercontent.com", 443), 15),
    server_hostname="raw.githubusercontent.com").close()'
PYTHON=""
for candidate in ${TRANSPORTFANATIC_PYTHON:-} python3.13 python3.12 python3.11 python3.10 python3 /usr/bin/python3; do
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
if [ -n "${TRANSPORTFANATIC_SOURCE:-}" ]; then
    cp "$TRANSPORTFANATIC_SOURCE/transport_fanatic.py" "$SCRIPT"
else
    curl -fsSL "$RAW/transport_fanatic.py" -o "$SCRIPT"
fi

if [ ! -x "$APP/venv/bin/python" ]; then
    "$PYTHON" -m venv "$APP/venv"
fi
"$APP/venv/bin/python" -m pip install --quiet --disable-pip-version-check --upgrade pip
"$APP/venv/bin/python" -m pip install --quiet --disable-pip-version-check --upgrade pillow websockets

# An easy way back to the settings: a file to double-click in the Applications
# folder of your home folder. (Made here, so macOS does not treat it as a download.)
# It is not needed for the wallpaper itself, so a failure here only warns.
OPENER="$HOME/Applications/TransportFanatic Settings.command"
make_opener() {
    mkdir -p "$HOME/Applications" &&
        printf '#!/bin/bash\n"%s" "%s" --setup && "%s" "%s" --start\n' \
            "$APP/venv/bin/python" "$SCRIPT" "$APP/venv/bin/python" "$SCRIPT" > "$OPENER" &&
        chmod +x "$OPENER"
}
HAVE_OPENER=""
if [ "$(uname -s)" = "Darwin" ]; then
    if make_opener; then
        HAVE_OPENER=1
    else
        echo "(The double-click settings file could not be created; the command below still works.)"
    fi
fi

echo "Installed."
if [ -n "${TRANSPORTFANATIC_NO_SETUP:-}" ]; then
    exit 0
fi

# The questions are read from the keyboard even when this script came through a pipe.
"$APP/venv/bin/python" "$SCRIPT" --setup </dev/tty
"$APP/venv/bin/python" "$SCRIPT" --autostart on
"$APP/venv/bin/python" "$SCRIPT" --start

echo
echo "Your wallpaper will change in a minute or so, once the map has downloaded."
if [ -n "$HAVE_OPENER" ]; then
    echo "To change settings later, double-click \"TransportFanatic Settings\" in the"
    echo "Applications folder inside your home folder, or run:"
else
    echo "To change settings later, run:"
fi
echo "  \"$APP/venv/bin/python\" \"$SCRIPT\" --setup"
