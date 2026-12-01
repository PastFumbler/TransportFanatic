#!/bin/bash
# Double-click this (after downloading the ZIP from GitHub) to install
# TransportFanatic on a Mac. It runs install.sh from the same folder, using the
# copy of the program that came in the ZIP.
cd "$(dirname "$0")" || exit 1
TRANSPORTFANATIC_SOURCE="$PWD" bash ./install.sh
result=$?
echo
if [ "$result" -eq 0 ]; then
    echo "Done. You can close this window."
else
    echo "The install did not finish. The lines above say why."
fi
exit "$result"
