# Score Time - software-update pieces, sourced by install-pi4.sh and install-zero2.sh
# (needs REPO_DIR). Records which version is installed and installs the updater
# that the app's "Software updates" setting drives.

echo "==> Software updates"
VERSION_SHA="${SCORETIME_VERSION:-$(git -C "$REPO_DIR" rev-parse HEAD 2>/dev/null || true)}"
if [ -n "$VERSION_SHA" ]; then
  echo "$VERSION_SHA" > /opt/scoretime/VERSION
else
  rm -f /opt/scoretime/VERSION        # unknown: the first check installs the newest version
fi
install -m 0755 /opt/scoretime/device/setup/scoretime-update /usr/local/bin/
cp /opt/scoretime/device/systemd/scoretime-update.service /etc/systemd/system/
[ -f /etc/scoretime/update.conf ] || printf 'REPO=hardynetworks/score-time\nBRANCH=main\n' > /etc/scoretime/update.conf
systemctl daemon-reload
