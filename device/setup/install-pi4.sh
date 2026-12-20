#!/usr/bin/env bash
# Score Time - one-shot installer for Raspberry Pi 4 (Raspberry Pi OS Lite, Bookworm or newer)
#
# Normally started by install.sh, which checks the board first:
#   git clone https://github.com/hardynetworks/score-time.git
#   cd score-time && sudo ./device/setup/install.sh   (SERVER_URL=... to override)
#
# What it does:
#   1. installs the LED driver (hzeller/rpi-rgb-led-matrix Python bindings)
#   2. installs this app to /opt/scoretime and a systemd service
#   3. installs the setup portal: when the Pi can't reach a known Wi-Fi it
#      starts a "ScoreTime-1234" hotspot (password shown on the LEDs) with a
#      captive page to pick the home Wi-Fi
#   4. applies Pi tweaks the LED driver needs (sound off, one CPU core reserved)
# Reboot when it finishes.
set -euo pipefail

[ "$(id -u)" -eq 0 ] || { echo "Run with sudo"; exit 1; }
REPO_DIR="$(cd "$(dirname "$0")/../.." && pwd)"
SERVER_URL="${SERVER_URL:-https://score.hardynetworks.net}"
BOOT=/boot/firmware; [ -d "$BOOT" ] || BOOT=/boot

echo "==> Packages"
apt-get update
apt-get install -y git python3-venv python3-dev cython3 cmake build-essential network-manager rsync dnsmasq-base curl

echo "==> App -> /opt/scoretime"
mkdir -p /opt/scoretime
rsync -a --delete --exclude .git --exclude venv "$REPO_DIR"/ /opt/scoretime/
python3 -m venv /opt/scoretime/venv
/opt/scoretime/venv/bin/pip install --upgrade pip
/opt/scoretime/venv/bin/pip install -r /opt/scoretime/device/requirements.txt

# A software update (SCORETIME_UPDATE=1) keeps the LED driver that's already built.
if [ -n "${SCORETIME_UPDATE:-}" ] && /opt/scoretime/venv/bin/python -c 'import rgbmatrix' 2>/dev/null; then
  echo "==> LED matrix driver already installed (software update)"
else
  echo "==> LED matrix driver"
  bash "$REPO_DIR/device/setup/build-led-driver.sh"
fi

echo "==> Config"
mkdir -p /etc/scoretime /var/lib/scoretime
if [ ! -f /etc/scoretime/config.json ]; then
  sed "s#https://score.hardynetworks.net#${SERVER_URL}#" /opt/scoretime/device/config.example.json > /etc/scoretime/config.json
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

echo "==> Keep logs across reboots (capped at 50 MB)"
mkdir -p /var/log/journal /etc/systemd/journald.conf.d
printf '[Journal]\nStorage=persistent\nSystemMaxUse=50M\n' > /etc/systemd/journald.conf.d/scoretime.conf
# (skipped when building an SD card image in a chroot, where nothing is running)
[ -d /run/systemd/system ] && systemctl restart systemd-journald || true

echo "==> Wi-Fi setup hotspot + captive portal"
# NetworkManager runs a dnsmasq for the hotspot; answer every DNS name with the
# Pi so phones pop up the setup page automatically (captive portal).
mkdir -p /etc/NetworkManager/dnsmasq-shared.d
echo "address=/#/10.42.0.1" > /etc/NetworkManager/dnsmasq-shared.d/scoretime-captive.conf
install -m 0755 /opt/scoretime/device/setup/scoretime-wifi-reset /usr/local/bin/
cp /opt/scoretime/device/systemd/scoretime-setup.service /etc/systemd/system/
systemctl daemon-reload
systemctl enable NetworkManager.service scoretime-setup.service
# Older images used dhcpcd/wpa_supplicant directly; NetworkManager must own Wi-Fi.
systemctl disable --now dhcpcd.service 2>/dev/null || true

source "$REPO_DIR/device/setup/install-updates.sh"

echo
echo "Done. Reboot now: sudo reboot"
echo "Server: $SERVER_URL   (edit /etc/scoretime/config.json to change)"
echo "Wiring/flicker tuning: see README.md (Hardware notes)"
