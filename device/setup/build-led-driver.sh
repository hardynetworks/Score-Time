#!/usr/bin/env bash
# Builds the hzeller/rpi-rgb-led-matrix Python bindings into the Score Time venv.
# Called by install-pi4.sh and install-zero2.sh (needs cmake, cython3, build-essential).
#
# The library is now packaged from its repo root (pyproject.toml + scikit-build-core).
# Its Pillow shim compiles against Pillow's C header Imaging.h, which the Pillow
# wheel doesn't ship, so we fetch the headers from the Pillow source release that
# matches the venv's Pillow version (the struct layout must match exactly).
set -euo pipefail

VENV="${VENV:-/opt/scoretime/venv}"
SRC="${LED_SRC:-/opt/rpi-rgb-led-matrix}"
PY="$VENV/bin/python"

if [ -d "$SRC/.git" ]; then
  git -C "$SRC" clean -fdxq bindings/python/rgbmatrix/shims && git -C "$SRC" pull --ff-only -q || echo "    (couldn't update $SRC, building the copy that's there)"
else
  rm -rf "$SRC"
  git clone --depth 1 https://github.com/hzeller/rpi-rgb-led-matrix.git "$SRC"
fi

PIL_VER="$("$PY" -c 'import PIL; print(PIL.__version__)')"
PIL_INC="/var/cache/scoretime/pillow-headers/$PIL_VER"
if [ ! -f "$PIL_INC/Imaging.h" ]; then
  echo "    fetching Pillow $PIL_VER C headers"
  "$PY" - "$PIL_VER" "$PIL_INC" <<'EOF'
import io, json, os, sys, tarfile, urllib.request
ver, dest = sys.argv[1], sys.argv[2]
meta = json.load(urllib.request.urlopen(f"https://pypi.org/pypi/pillow/{ver}/json", timeout=60))
url = next(u["url"] for u in meta["urls"] if u["packagetype"] == "sdist")
data = urllib.request.urlopen(url, timeout=600).read()
os.makedirs(dest, exist_ok=True)
n = 0
with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tf:
    for m in tf.getmembers():
        if m.isfile() and "/src/libImaging/" in m.name and m.name.endswith(".h"):
            with open(os.path.join(dest, os.path.basename(m.name)), "wb") as f:
                f.write(tf.extractfile(m).read())
            n += 1
if not os.path.exists(os.path.join(dest, "Imaging.h")):
    sys.exit("Imaging.h not found in the Pillow source release")
print(f"    {n} headers -> {dest}")
EOF
fi

# Put the headers next to the shim too, so they win over any distro copy of
# Imaging.h (python3-pil) for a different Pillow version.
SHIMS="$SRC/bindings/python/rgbmatrix/shims"
[ -d "$SHIMS" ] && cp "$PIL_INC"/*.h "$SHIMS"/

# Newer checkouts build from the repo root; older ones from bindings/python.
BUILD_DIR="$SRC"
[ -f "$SRC/pyproject.toml" ] || BUILD_DIR="$SRC/bindings/python"
(cd "$BUILD_DIR" && CPATH="$PIL_INC${CPATH:+:$CPATH}" "$VENV/bin/pip" install .)

"$PY" -c 'from rgbmatrix import RGBMatrix, RGBMatrixOptions' && echo "    rgbmatrix installed"
