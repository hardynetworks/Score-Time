#!/usr/bin/env bash
# Score Time - builds a ready-to-flash SD card image for one board.
#
#   sudo image/build-image.sh <pi4|zero2> <raspios-lite-arm64.img> <output.img>
#
# Takes an official Raspberry Pi OS Lite (64-bit) image, runs the normal
# Score Time installer inside it (chroot), applies the first-boot settings
# below, then shrinks the image. Needs an arm64 Linux host (or an x86 host with
# qemu-user-static + binfmt), plus: parted, e2fsprogs, util-linux, rsync.
# The GitHub Actions workflow .github/workflows/pi-images.yml runs this.
#
# What the image does on first boot:
#   - expands to fill the SD card (stock Raspberry Pi OS behaviour)
#   - starts Score Time: boot splash, then the ScoreTime-NNNN setup hotspot
#     with its password on the LEDs, then the 6-character code to add it in the app
#   - Wi-Fi country set (WIFI_COUNTRY, default US) so the hotspot can start
#   - software updates from GitHub (on by default; Settings > Software updates in the app)
#   - hostname "scoretime", user "scoretime" / password "scoretime" with SSH on;
#     the password must be changed at the first login
# Raspberry Pi Imager's "OS customisation" (user, Wi-Fi, SSH key...) still works
# on top of this and wins over these defaults.
set -euo pipefail

BOARD="${1:?board: pi4 or zero2}"
SRC_IMG="${2:?source Raspberry Pi OS Lite arm64 .img}"
OUT_IMG="${3:?output .img}"
WIFI_COUNTRY="${WIFI_COUNTRY:-US}"
IMG_USER="${IMG_USER:-scoretime}"
IMG_PASS="${IMG_PASS:-scoretime}"
IMG_HOSTNAME="${IMG_HOSTNAME:-scoretime}"
GROW_MB="${GROW_MB:-3072}"          # room for packages + the LED driver build
SPARE_MB="${SPARE_MB:-300}"         # free space left in the shrunk image

case "$BOARD" in pi4|zero2) ;; *) echo "board must be pi4 or zero2"; exit 1 ;; esac
[ "$(id -u)" -eq 0 ] || { echo "Run with sudo"; exit 1; }
REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"
WORK="$(mktemp -d)"
MNT="$WORK/root"
LOOP=""

cleanup() {
  set +e
  for m in "$MNT/boot/firmware" "$MNT/dev/pts" "$MNT/dev" "$MNT/proc" "$MNT/sys" "$MNT"; do
    mountpoint -q "$m" && umount -l "$m"
  done
  [ -n "$LOOP" ] && losetup -d "$LOOP"
  rm -rf "$WORK"
}
trap cleanup EXIT

echo "==> Copying $SRC_IMG -> $OUT_IMG and adding ${GROW_MB} MB"
cp --sparse=always "$SRC_IMG" "$OUT_IMG"
truncate -s "+${GROW_MB}M" "$OUT_IMG"
parted -s "$OUT_IMG" resizepart 2 100%

LOOP="$(losetup -fP --show "$OUT_IMG")"
partprobe "$LOOP" 2>/dev/null || true
sleep 1
e2fsck -fy "${LOOP}p2" || [ $? -le 1 ]
resize2fs "${LOOP}p2"

mkdir -p "$MNT"
mount "${LOOP}p2" "$MNT"
mkdir -p "$MNT/boot/firmware"
mount "${LOOP}p1" "$MNT/boot/firmware"
mount --bind /dev "$MNT/dev"
mount --bind /dev/pts "$MNT/dev/pts"
mount -t proc proc "$MNT/proc"
mount -t sysfs sys "$MNT/sys"

# DNS inside the chroot, and no services starting during apt installs.
cp -L /etc/resolv.conf "$MNT/etc/resolv.conf.scoretime"
[ -e "$MNT/etc/resolv.conf" ] || [ -L "$MNT/etc/resolv.conf" ] && mv "$MNT/etc/resolv.conf" "$MNT/etc/resolv.conf.orig" || true
mv "$MNT/etc/resolv.conf.scoretime" "$MNT/etc/resolv.conf"
printf '#!/bin/sh\nexit 101\n' > "$MNT/usr/sbin/policy-rc.d"
chmod 755 "$MNT/usr/sbin/policy-rc.d"

echo "==> Copying Score Time into the image"
mkdir -p "$MNT/tmp/score-time"
rsync -a --exclude .git --exclude venv --exclude '*.img' --exclude '*.img.xz' "$REPO_DIR"/ "$MNT/tmp/score-time/"

echo "==> Running the $BOARD installer in the image"
VERSION_SHA="${SCORETIME_VERSION:-$(git -C "$REPO_DIR" rev-parse HEAD 2>/dev/null || true)}"
chroot "$MNT" /usr/bin/env SCORETIME_BOARD="$BOARD" SCORETIME_VERSION="$VERSION_SHA" DEBIAN_FRONTEND=noninteractive \
  bash /tmp/score-time/device/setup/install.sh

echo "==> First-boot settings"
chroot "$MNT" /usr/bin/env WIFI_COUNTRY="$WIFI_COUNTRY" IMG_USER="$IMG_USER" IMG_PASS="$IMG_PASS" \
  IMG_HOSTNAME="$IMG_HOSTNAME" BOARD="$BOARD" bash -s <<'CHROOT'
set -euo pipefail
BOOT=/boot/firmware

# Wi-Fi country: without it Raspberry Pi OS keeps Wi-Fi blocked and the setup
# hotspot can't start. This is what raspi-config does on Bookworm and newer.
sed -i -E 's/ ?cfg80211\.ieee80211_regdom=[^ ]*//' "$BOOT/cmdline.txt"
sed -i "1 s/\$/ cfg80211.ieee80211_regdom=${WIFI_COUNTRY}/" "$BOOT/cmdline.txt"
if [ -d /var/lib/systemd/rfkill ]; then
  for f in /var/lib/systemd/rfkill/*:wlan; do [ -e "$f" ] && echo 0 > "$f"; done
fi
mkdir -p /var/lib/systemd/rfkill
echo 0 > "/var/lib/systemd/rfkill/platform-3f300000.mmcnr:wlan"   # Zero 2 W
echo 0 > "/var/lib/systemd/rfkill/platform-fe300000.mmcnr:wlan"   # Pi 4

# Raspberry Pi OS ships with Wi-Fi switched off in NetworkManager until the
# country is set (Imager or raspi-config normally turn it on). Left off, the
# setup hotspot can't start, so switch it on here.
NMSTATE=/var/lib/NetworkManager/NetworkManager.state
mkdir -p "$(dirname "$NMSTATE")"
[ -f "$NMSTATE" ] || printf '[main]\n' > "$NMSTATE"
if grep -q '^WirelessEnabled=' "$NMSTATE"; then
  sed -i 's/^WirelessEnabled=.*/WirelessEnabled=true/' "$NMSTATE"
else
  sed -i '/^\[main\]/a WirelessEnabled=true' "$NMSTATE"
fi
echo "$WIFI_COUNTRY" > /etc/scoretime/wifi-country

# Hostname
echo "$IMG_HOSTNAME" > /etc/hostname
sed -i -E "s/^127\.0\.1\.1.*/127.0.1.1\t$IMG_HOSTNAME/" /etc/hosts
grep -q '^127\.0\.1\.1' /etc/hosts || printf '127.0.1.1\t%s\n' "$IMG_HOSTNAME" >> /etc/hosts

# Login user, so the board never stops at the "create a user" first-boot wizard.
HASH="$(echo "$IMG_PASS" | openssl passwd -6 -stdin)"
if [ -x /usr/lib/userconf-pi/userconf ]; then
  /usr/lib/userconf-pi/userconf "$IMG_USER" "$HASH"
else
  echo "$IMG_USER:$HASH" > "$BOOT/userconf.txt"
fi
if id "$IMG_USER" >/dev/null 2>&1; then
  chage -d 0 "$IMG_USER"            # must pick a new password at first login
fi

# SSH on (host keys are generated fresh on each board's first boot).
systemctl enable ssh 2>/dev/null || touch "$BOOT/ssh"

# Small marker so it's easy to tell an image install apart.
printf 'board=%s\nbuilt=%s\n' "$BOARD" "$(date -u +%Y-%m-%dT%H:%MZ)" > /etc/scoretime/image-info
CHROOT

echo "==> Checking the image"
chroot "$MNT" bash -s <<'CHECK'
set +e
echo "-- OS:"; grep PRETTY_NAME /etc/os-release
echo "-- cmdline.txt:"; cat /boot/firmware/cmdline.txt
echo "-- enabled units:"; ls /etc/systemd/system/multi-user.target.wants/ | tr '\n' ' '; echo
echo "-- rfkill state:"; for f in /var/lib/systemd/rfkill/*; do echo "$f = $(cat "$f")"; done
echo "-- NetworkManager state:"; cat /var/lib/NetworkManager/NetworkManager.state 2>/dev/null
echo "-- NetworkManager conf:"; cat /etc/NetworkManager/NetworkManager.conf; ls -R /etc/NetworkManager/conf.d /usr/lib/NetworkManager/conf.d 2>/dev/null
echo "-- netplan:"; ls -l /etc/netplan /lib/netplan 2>/dev/null
echo "-- cloud-init:"; ls /etc/cloud/cloud.cfg.d 2>/dev/null; ls /boot/firmware | tr '\n' ' '; echo
echo "-- users:"; getent passwd 1000
echo "-- rfkill-related units/scripts:"; grep -rl "rfkill" /usr/lib/systemd/system /etc/systemd/system /usr/lib/raspberrypi-sys-mods /usr/bin/raspi-config 2>/dev/null | head -20
grep -q '^WirelessEnabled=false' /var/lib/NetworkManager/NetworkManager.state && { echo "PROBLEM: Wi-Fi is switched off in NetworkManager"; exit 1; }
for u in scoretime.service scoretime-setup.service NetworkManager.service; do
  [ -e "/etc/systemd/system/multi-user.target.wants/$u" ] || { echo "MISSING: $u not enabled"; exit 1; }
done
CHECK

echo "==> Cleaning up"
chroot "$MNT" apt-get clean
rm -rf "$MNT/tmp/score-time" "$MNT/var/cache/scoretime" "$MNT/root/.cache" "$MNT/var/lib/apt/lists/"*
rm -f "$MNT/usr/sbin/policy-rc.d"
rm -f "$MNT/var/lib/scoretime/"*            # each board makes its own identity on first boot
rm -f "$MNT/etc/resolv.conf"
[ -e "$MNT/etc/resolv.conf.orig" ] || [ -L "$MNT/etc/resolv.conf.orig" ] && mv "$MNT/etc/resolv.conf.orig" "$MNT/etc/resolv.conf" || true
# Fresh machine-id per board.
[ -f "$MNT/etc/machine-id" ] && : > "$MNT/etc/machine-id"
rm -f "$MNT/var/lib/dbus/machine-id"

for m in "$MNT/boot/firmware" "$MNT/dev/pts" "$MNT/dev" "$MNT/proc" "$MNT/sys" "$MNT"; do
  umount "$m"
done

echo "==> Shrinking"
e2fsck -fy "${LOOP}p2" || [ $? -le 1 ]
resize2fs -M "${LOOP}p2"
BLOCKS="$(dumpe2fs -h "${LOOP}p2" 2>/dev/null | awk -F: '/^Block count/ {gsub(/ /,"",$2); print $2}')"
BSIZE="$(dumpe2fs -h "${LOOP}p2" 2>/dev/null | awk -F: '/^Block size/ {gsub(/ /,"",$2); print $2}')"
NEW_BYTES=$(( BLOCKS * BSIZE + SPARE_MB * 1024 * 1024 ))
NEW_BYTES=$(( (NEW_BYTES + 4194303) / 4194304 * 4194304 ))   # round up to 4 MiB
resize2fs "${LOOP}p2" "$(( NEW_BYTES / 1024 ))K"
zerofree "${LOOP}p2" 2>/dev/null || true
START_SECTOR="$(partx -g -o START -n 2 "$OUT_IMG" | tr -d ' ')"
losetup -d "$LOOP"; LOOP=""
NEW_SECTORS=$(( NEW_BYTES / 512 ))
echo "${START_SECTOR},${NEW_SECTORS}" | sfdisk --no-reread --no-tell-kernel -N 2 "$OUT_IMG"
truncate -s "$(( (START_SECTOR + NEW_SECTORS) * 512 ))" "$OUT_IMG"

echo "==> Done: $OUT_IMG ($(du -h --apparent-size "$OUT_IMG" | cut -f1))"
