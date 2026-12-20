#!/usr/bin/env bash
# Score Time - one-shot installer for Raspberry Pi Zero 2 W (Raspberry Pi OS Lite 64-bit, Bookworm or newer)
#
# Normally started by install.sh, which checks the board first:
#   git clone https://github.com/hardynetworks/score-time.git
#   cd score-time && sudo ./device/setup/install.sh   (SERVER_URL=... to override)
#
# Same steps as install-pi4.sh, tuned for the Zero 2 W (512 MB RAM, 1 GHz Cortex-A53):
#   - adds a temporary 1 GB swap file while the LED driver compiles (stops the
#     build running out of memory), and removes it afterwards
#   - pip without a download cache, compile with 2 jobs
#   - config from config.zero2.example.json: gpio_slowdown 2, pwm_bits 10
#   - service from scoretime-zero2.service (smaller Python memory footprint)
#   - frees RAM and CPU for the display: GPU memory 16 MB (no monitor is used),
#     Bluetooth off, keyboard-hotkey daemon off
#   - sound off and CPU core 3 reserved for the LED refresh thread, with interrupts
#     and timer ticks kept off that core, Wi-Fi power saving off, fewer timers
#   - limit_refresh_rate_hz 120: a steady refresh rate, so busy moments don't flicker
# Reboot when it finishes.
set -euo pipefail

[ "$(id -u)" -eq 0 ] || { echo "Run with sudo"; exit 1; }
REPO_DIR="$(cd "$(dirname "$0")/../.." && pwd)"
SERVER_URL="${SERVER_URL:-https://score.hardynetworks.net}"
BOOT=/boot/firmware; [ -d "$BOOT" ] || BOOT=/boot
export PIP_NO_CACHE_DIR=1 MAKEFLAGS="-j2"

# --- temporary swap for the compile -------------------------------------------
SWAP=/var/swap-scoretime-build
cleanup_swap() {
  if [ -f "$SWAP" ]; then
    swapoff "$SWAP" 2>/dev/null || true
    rm -f "$SWAP"
  fi
}
trap cleanup_swap EXIT
# A software update (SCORETIME_UPDATE=1) keeps the LED driver that's already built.
NEED_DRIVER=1
if [ -n "${SCORETIME_UPDATE:-}" ] && /opt/scoretime/venv/bin/python -c 'import rgbmatrix' 2>/dev/null; then
  NEED_DRIVER=""
fi
mem_kb=$(awk '/MemTotal/ {print $2}' /proc/meminfo)
swap_kb=$(awk '/SwapTotal/ {print $2}' /proc/meminfo)
if [ -n "$NEED_DRIVER" ] && [ $((mem_kb + swap_kb)) -lt 1400000 ] && [ ! -f "$SWAP" ]; then
  echo "==> Adding a temporary 1 GB swap file for the build"
  if fallocate -l 1G "$SWAP" 2>/dev/null || dd if=/dev/zero of="$SWAP" bs=1M count=1024 status=none; then
    chmod 600 "$SWAP" && mkswap "$SWAP" >/dev/null && swapon "$SWAP" \
      || { echo "    (couldn't enable swap, continuing without it)"; rm -f "$SWAP"; }
  fi
fi

echo "==> Packages"
apt-get update
apt-get install -y git python3-venv python3-dev cython3 cmake build-essential network-manager rsync dnsmasq-base curl

echo "==> App -> /opt/scoretime"
mkdir -p /opt/scoretime
rsync -a --delete --exclude .git --exclude venv "$REPO_DIR"/ /opt/scoretime/
python3 -m venv /opt/scoretime/venv
/opt/scoretime/venv/bin/pip install --upgrade pip
/opt/scoretime/venv/bin/pip install -r /opt/scoretime/device/requirements.txt

if [ -n "$NEED_DRIVER" ]; then
  echo "==> LED matrix driver (this is the slow part on a Zero 2 W, about 10-20 minutes)"
  bash "$REPO_DIR/device/setup/build-led-driver.sh"
else
  echo "==> LED matrix driver already installed (software update)"
fi
cleanup_swap

echo "==> Config"
mkdir -p /etc/scoretime /var/lib/scoretime
if [ ! -f /etc/scoretime/config.json ]; then
  sed "s#https://score.hardynetworks.net#${SERVER_URL}#" /opt/scoretime/device/config.zero2.example.json > /etc/scoretime/config.json
else
  echo "    keeping existing /etc/scoretime/config.json (Zero 2 W defaults are in device/config.zero2.example.json)"
  # add Zero 2 W settings that older installs don't have yet (never overwrites a value)
  python3 - /etc/scoretime/config.json /opt/scoretime/device/config.zero2.example.json <<'PY'
import json, sys
path, example = sys.argv[1], sys.argv[2]
cfg, ex = json.load(open(path)), json.load(open(example))
hw = cfg.setdefault("hardware", {})
added = [k for k in ("limit_refresh_rate_hz",) if k not in hw]
for k in added:
    hw[k] = ex["hardware"][k]
if added:
    json.dump(cfg, open(path, "w"), indent=2)
    print("    added to config.json:", ", ".join(added))
PY
fi
echo "d /run/scoretime 0755 root root -" > /etc/tmpfiles.d/scoretime.conf
systemd-tmpfiles --create /etc/tmpfiles.d/scoretime.conf

echo "==> Service"
cp /opt/scoretime/device/systemd/scoretime-zero2.service /etc/systemd/system/scoretime.service
systemctl daemon-reload
systemctl enable scoretime.service

echo "==> LED timing tweaks"
# The on-board sound uses the same PWM hardware as the matrix driver.
grep -q '^dtparam=audio=off' "$BOOT/config.txt" || sed -i 's/^dtparam=audio=on/dtparam=audio=off/' "$BOOT/config.txt"
grep -q '^dtparam=audio=off' "$BOOT/config.txt" || echo 'dtparam=audio=off' >> "$BOOT/config.txt"
echo "blacklist snd_bcm2835" > /etc/modprobe.d/blacklist-rgb-matrix.conf
# Reserve CPU core 3 for the refresh thread and keep interrupts (Wi-Fi, SD card)
# and kernel timer ticks off it -> no flicker when the board polls the server.
# These are the settings the LED driver's README recommends.
ISOL='isolcpus=domain,managed_irq,3 nohz_full=3 rcu_nocbs=3 irqaffinity=0,1,2'
if ! grep -q 'nohz_full=3' "$BOOT/cmdline.txt"; then
  sed -i -E 's/ ?isolcpus=[^ ]*//; s/ ?irqaffinity=[^ ]*//; s/ ?rcu_nocbs=[^ ]*//' "$BOOT/cmdline.txt"
  sed -i "1 s/\$/ $ISOL/" "$BOOT/cmdline.txt"
fi

echo "==> Wi-Fi power saving off"
# Power-save wake-ups on the Zero 2 W's Wi-Fi chip cause bursts of interrupts.
mkdir -p /etc/NetworkManager/conf.d
printf '[connection]\nwifi.powersave = 2\n' > /etc/NetworkManager/conf.d/scoretime-wifi-powersave.conf

echo "==> Quieter background jobs"
# Background apt/man-db jobs wake up at odd times and load the CPU and SD card;
# the driver README lists jobs like these as a common cause of a short flicker.
systemctl disable --now apt-daily.timer apt-daily-upgrade.timer man-db.timer 2>/dev/null || true

echo "==> Zero 2 W memory and CPU tweaks"
# No monitor is attached, so give the GPU the minimum and the rest to Linux.
if grep -q '^gpu_mem=' "$BOOT/config.txt"; then
  sed -i 's/^gpu_mem=.*/gpu_mem=16/' "$BOOT/config.txt"
else
  echo 'gpu_mem=16' >> "$BOOT/config.txt"
fi
# Bluetooth isn't used; turning it off frees RAM and a little CPU.
grep -q '^dtoverlay=disable-bt' "$BOOT/config.txt" || echo 'dtoverlay=disable-bt' >> "$BOOT/config.txt"
for svc in hciuart.service bluetooth.service triggerhappy.service triggerhappy.socket; do
  systemctl disable --now "$svc" 2>/dev/null || true
done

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
echo "Done (Pi Zero 2 W). Reboot now: sudo reboot"
echo "Server: $SERVER_URL   (edit /etc/scoretime/config.json to change)"
echo "Flicker or garbage on the panels: change gpio_slowdown in /etc/scoretime/config.json (try 1 or 3)"
echo "Wiring/flicker tuning: see README.md (Hardware notes)"
