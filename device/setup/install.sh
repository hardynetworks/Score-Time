#!/usr/bin/env bash
# Score Time - one-shot installer for Raspberry Pi 4 (Raspberry Pi OS Lite, Bookworm or newer)
#
#   git clone https://github.com/hardynetworks/score-time.git
#   cd score-time && sudo ./device/setup/install.sh   (SERVER_URL=... to override)
#
# What it does:
#   1. installs the LED driver (hzeller/rpi-rgb-led-matrix Python bindings)
#   2. installs this app to /opt/scoretime and a systemd service
#   3. installs Comitup so the Pi broadcasts a "ScoreTime-XXXX" setup hotspot
#      whenever it can't reach a known Wi-Fi network
#   4. applies Pi tweaks the LED driver needs (sound off, one CPU core reserved)
# Reboot when it finishes.
set -euo pipefail

[ "$(id -u)" -eq 0 ] || { echo "Run with sudo"; exit 1; }
REPO_DIR="$(cd "$(dirname "$0")/../.." && pwd)"
SERVER_URL="${SERVER_URL:-https://scores.hardynetworks.net}"
SKIP_COMITUP="${SKIP_COMITUP:-0}"
BOOT=/boot/firmware; [ -d "$BOOT" ] || BOOT=/boot

echo "==> Packages"
apt-get update
apt-get install -y git python3-venv python3-dev cython3 build-essential network-manager rsync

echo "==> App -> /opt/scoretime"
mkdir -p /opt/scoretime
rsync -a --delete --exclude .git --exclude venv "$REPO_DIR"/ /opt/scoretime/
python3 -m venv /opt/scoretime/venv
/opt/scoretime/venv/bin/pip install --upgrade pip
/opt/scoretime/venv/bin/pip install -r /opt/scoretime/device/requirements.txt

echo "==> LED matrix driver"
if [ ! -d /opt/rpi-rgb-led-matrix ]; then
  git clone --depth 1 https://github.com/hzeller/rpi-rgb-led-matrix.git /opt/rpi-rgb-led-matrix
fi
(cd /opt/rpi-rgb-led-matrix/bindings/python && /opt/scoretime/venv/bin/pip install .)

echo "==> Config"
mkdir -p /etc/scoretime /var/lib/scoretime
if [ ! -f /etc/scoretime/config.json ]; then
  sed "s#https://scores.hardynetworks.net#${SERVER_URL}#" /opt/scoretime/device/config.example.json > /etc/scoretime/config.json
fi
echo "d /run/scoretime 0755 root root -" > /etc/tmpfiles.d/scoretime.conf
systemd-tmpfiles --create /etc/tmpfiles.d/scoretime.conf

echo "==> Service"
cp /opt/scoretime/device/systemd/scoretime.service /etc/systemd/system/
systemctl daemon-reload
systemctl enable scoretime.service

echo "==> LED timing tweaks"
# The on-board sound uses the same PWM hardware as the matrix driver.
grep -q '^dtparam=audio=off' "$BOOT/config.txt" || sed -i 's/^dtparam=audio=on/dtparam=audio=off/' "$BOOT/config.txt"
grep -q '^dtparam=audio=off' "$BOOT/config.txt" || echo 'dtparam=audio=off' >> "$BOOT/config.txt"
echo "blacklist snd_bcm2835" > /etc/modprobe.d/blacklist-rgb-matrix.conf
# Reserve CPU core 3 for the refresh thread -> less flicker.
grep -q 'isolcpus=3' "$BOOT/cmdline.txt" || sed -i 's/$/ isolcpus=3/' "$BOOT/cmdline.txt"

if [ "$SKIP_COMITUP" != "1" ]; then
  echo "==> Wi-Fi setup hotspot (Comitup)"
  # Steps from https://github.com/davesteele/comitup/wiki/Installing-Comitup
  tmp=$(mktemp -d)
  wget -qO "$tmp/src.deb" https://davesteele.github.io/comitup/latest/davesteele-comitup-apt-source_latest.deb
  dpkg -i --force-all "$tmp/src.deb"; rm -rf "$tmp"
  apt-get update
  apt-get install -y comitup comitup-watch
  install -m 0644 /opt/scoretime/device/setup/comitup.conf /etc/comitup.conf
  install -m 0755 /opt/scoretime/device/setup/scoretime-wifi-callback /usr/local/bin/
  install -m 0755 /opt/scoretime/device/setup/scoretime-wifi-reset /usr/local/bin/
  # Comitup wants NetworkManager to own Wi-Fi exclusively.
  [ -f /etc/network/interfaces ] && mv /etc/network/interfaces /etc/network/interfaces.bak || true
  [ -f /etc/wpa_supplicant/wpa_supplicant.conf ] && mv /etc/wpa_supplicant/wpa_supplicant.conf /etc/wpa_supplicant/wpa_supplicant.conf.bak || true
  for s in dnsmasq systemd-resolved dhcpd dhcpcd wpa-supplicant; do systemctl mask "$s.service" 2>/dev/null || true; done
  systemctl enable NetworkManager.service comitup.service
fi

echo
echo "Done. Reboot now: sudo reboot"
echo "Server: $SERVER_URL   (edit /etc/scoretime/config.json to change)"
echo "Wiring/flicker tuning: see README.md (Hardware notes)"
