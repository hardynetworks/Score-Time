#!/usr/bin/env bash
# Score Time - installer entry point. Checks which Raspberry Pi it is running
# on and hands off to the matching installer:
#
#   Raspberry Pi Zero 2 W  -> device/setup/install-zero2.sh  (tuned for 512 MB / slower CPU)
#   Raspberry Pi 4 / 400   -> device/setup/install-pi4.sh
#   anything else          -> install-pi4.sh, with a warning
#
#   git clone https://github.com/hardynetworks/score-time.git
#   cd score-time && sudo ./device/setup/install.sh   (SERVER_URL=... to override)
#
# Force a choice with SCORETIME_BOARD=zero2 or SCORETIME_BOARD=pi4.
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
MODEL_FILE="${SCORETIME_MODEL_FILE:-/proc/device-tree/model}"

model=""
[ -r "$MODEL_FILE" ] && model="$(tr -d '\0' < "$MODEL_FILE")"

board="${SCORETIME_BOARD:-}"
if [ -z "$board" ]; then
  case "$model" in
    *"Zero 2"*)                          board=zero2 ;;
    *"Raspberry Pi 4"*|*"Raspberry Pi 400"*|*"Compute Module 4"*) board=pi4 ;;
    *)                                   board=unknown ;;
  esac
fi

echo "==> Detected: ${model:-unknown board}"
case "$board" in
  zero2)
    echo "==> Using the Pi Zero 2 W installer"
    exec bash "$HERE/install-zero2.sh" "$@" ;;
  pi4)
    echo "==> Using the Pi 4 installer"
    exec bash "$HERE/install-pi4.sh" "$@" ;;
  unknown)
    echo "!!  This board isn't a Pi 4 or Pi Zero 2 W. Using the Pi 4 installer;"
    echo "!!  set SCORETIME_BOARD=zero2 to use the low-memory installer instead."
    exec bash "$HERE/install-pi4.sh" "$@" ;;
  *)
    echo "Unknown SCORETIME_BOARD '$board' (use zero2 or pi4)"; exit 1 ;;
esac
