"""
Wi-Fi setup for the board (replaces Comitup). Runs as root via scoretime-setup.service.

  * Connected to a known Wi-Fi?  Do nothing, keep checking every 15 s.
  * Offline for SETUP_AFTER seconds (or never set up)?  Start a WPA2 hotspot
    "ScoreTime-1234" whose password only appears on the LEDs, and serve a
    captive portal at http://10.42.0.1 where the user picks their home Wi-Fi.
  * After the board is online the display service shows a QR code; scanning it
    signs the user in on the cloud app and links the board. No account
    password ever touches the Pi.

Uses only NetworkManager (nmcli) and the Python standard library.

  sudo python -m scoretime.setup_portal            # real thing
  python -m scoretime.setup_portal --dry-run       # preview the portal on http://localhost:8080
"""
from __future__ import annotations

import argparse
import html
import logging
import os
import secrets
import subprocess
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

log = logging.getLogger("scoretime.setup")

STATE_DIR = Path(os.environ.get("SCORETIME_STATE_DIR", "/var/lib/scoretime"))
WIFI_STATE = Path(os.environ.get("SCORETIME_WIFI_STATE", "/run/scoretime/wifi_state"))
IFACE = os.environ.get("SCORETIME_WIFI_IFACE", "wlan0")
AP_CON = "scoretime-setup"
AP_ADDR = "10.42.0.1"
SETUP_AFTER = int(os.environ.get("SCORETIME_SETUP_AFTER", "90"))   # seconds offline before hotspot
RETRY_HOME_AFTER = int(os.environ.get("SCORETIME_RETRY_HOME", "300"))  # idle hotspot -> try saved Wi-Fi again
AP_CHANNEL = 6
BOOT_DIR = Path(os.environ.get("SCORETIME_BOOT_DIR", "/boot/firmware"))
BOOT_LOG = "scoretime-wifi-log.txt"      # on the SD card's boot partition: readable on any computer
BOOT_WIFI = "scoretime-wifi.txt"         # optional: home Wi-Fi typed in on a computer (see read_boot_wifi)
WIFI_COUNTRY_FILE = Path("/etc/scoretime/wifi-country")


def boot_log(msg: str, nm: "NM | None" = None) -> None:
    """Append a problem to a small log on the boot partition, so it can be read by
    putting the SD card in a computer (the board may have no network to look at)."""
    log.warning(msg)
    try:
        if not BOOT_DIR.is_dir():
            return
        f = BOOT_DIR / BOOT_LOG
        lines = [time.strftime("%Y-%m-%d %H:%M:%S ") + msg]
        if nm is not None:
            lines.append("  " + nm.diagnostics().replace("\n", "\n  "))
        old = f.read_text(errors="replace")[-48000:] if f.exists() else ""
        f.write_text(old + "\n".join(lines) + "\n")
    except OSError:
        pass


def read_boot_wifi(boot_dir: Path | None = None) -> tuple[str, str] | None:
    """A text file on the boot partition with the home Wi-Fi, for when the hotspot
    can't be used:

        ssid=My Home Wi-Fi
        password=secret123
    """
    f = (boot_dir or BOOT_DIR) / BOOT_WIFI
    try:
        text = f.read_text(errors="replace")
    except OSError:
        return None
    kv = {}
    for line in text.splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            kv[k.strip().lower()] = v.strip()
    ssid = kv.get("ssid", "")
    return (ssid, kv.get("password", "")) if ssid else None


# --------------------------------------------------------------------------- #
# nmcli wrapper (swapped for a fake in --dry-run)
# --------------------------------------------------------------------------- #
class NM:
    def run(self, *args: str, timeout: float = 60) -> subprocess.CompletedProcess:
        log.debug("nmcli %s", " ".join(a if "psk" not in a else "***" for a in args))
        return subprocess.run(["nmcli", *args], capture_output=True, text=True, timeout=timeout)

    def online(self) -> bool:
        r = self.run("-t", "-f", "TYPE,STATE", "dev")
        return any(line.split(":")[1] == "connected" for line in r.stdout.splitlines()
                   if line.split(":")[0] in ("wifi", "ethernet") and AP_CON not in line) and not self.ap_active()

    def ap_active(self) -> bool:
        r = self.run("-t", "-f", "NAME", "con", "show", "--active")
        return AP_CON in r.stdout.split()

    def prepare_radio(self) -> str:
        """Make sure the Wi-Fi radio can be used: unblocked, switched on in
        NetworkManager, a country set (needed for hotspot mode), and wlan0 ready.
        Returns "" when ready, otherwise what's wrong."""
        sh = lambda *a: subprocess.run(list(a), capture_output=True, text=True, timeout=20)
        try:
            sh("rfkill", "unblock", "wlan")
        except (OSError, subprocess.SubprocessError):
            pass
        self.run("radio", "wifi", "on")
        try:
            if "country 00" in sh("iw", "reg", "get").stdout:
                country = WIFI_COUNTRY_FILE.read_text().strip() if WIFI_COUNTRY_FILE.exists() else "US"
                sh("iw", "reg", "set", country or "US")
        except (OSError, subprocess.SubprocessError):
            pass
        state = ""
        for _ in range(15):                            # wlan0 can take a while on first boot
            r = self.run("-t", "-f", "DEVICE,STATE", "dev")
            state = next((l.split(":", 1)[1] for l in r.stdout.splitlines() if l.startswith(IFACE + ":")), "missing")
            if state not in ("missing", "unavailable", "unmanaged"):
                return ""
            if state == "unmanaged":
                self.run("dev", "set", IFACE, "managed", "yes")
            time.sleep(2)
        return f"{IFACE} is {state}"

    def diagnostics(self) -> str:
        out = []
        for cmd in (["nmcli", "general"], ["nmcli", "-t", "dev"], ["nmcli", "radio"], ["rfkill", "list"], ["iw", "reg", "get"]):
            try:
                r = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
                out.append("$ " + " ".join(cmd) + "\n" + (r.stdout + r.stderr).strip())
            except (OSError, subprocess.SubprocessError) as e:
                out.append("$ " + " ".join(cmd) + f"\n({e})")
        return "\n".join(out)

    def has_saved_wifi(self) -> bool:
        r = self.run("-t", "-f", "NAME,TYPE", "con", "show")
        return any(l.endswith(":802-11-wireless") and not l.startswith(AP_CON + ":") for l in r.stdout.splitlines())

    def scan(self) -> list[dict]:
        r = self.run("-t", "-f", "SSID,SIGNAL,SECURITY", "dev", "wifi", "list", "--rescan", "yes", timeout=30)
        nets: dict[str, dict] = {}
        for line in r.stdout.splitlines():
            parts = line.replace("\\:", "\x00").split(":")
            if len(parts) < 3 or not parts[0]:
                continue
            ssid = parts[0].replace("\x00", ":")
            sig = int(parts[1] or 0)
            if ssid not in nets or nets[ssid]["signal"] < sig:
                nets[ssid] = {"ssid": ssid, "signal": sig, "secure": parts[2] not in ("", "--")}
        return sorted(nets.values(), key=lambda n: -n["signal"])

    def start_ap(self, ssid: str, psk: str) -> None:
        self.run("con", "delete", AP_CON)
        # The Pi's Wi-Fi chip (brcmfmac) can't do protected management frames or
        # WPA3 in hotspot mode; NetworkManager's defaults can turn those on, and
        # then phones fail with "couldn't connect". Plain WPA2-AES on a fixed
        # 2.4 GHz channel works with iPhone and Android.
        self.run("con", "add", "type", "wifi", "ifname", IFACE, "con-name", AP_CON, "autoconnect", "no",
                 "ssid", ssid, "mode", "ap", "802-11-wireless.band", "bg", "802-11-wireless.channel", str(AP_CHANNEL),
                 "802-11-wireless.powersave", "2",
                 "ipv4.method", "shared", "ipv4.addresses", f"{AP_ADDR}/24", "ipv6.method", "disabled",
                 "wifi-sec.key-mgmt", "wpa-psk", "wifi-sec.proto", "rsn", "wifi-sec.pairwise", "ccmp",
                 "wifi-sec.group", "ccmp", "wifi-sec.pmf", "disable", "wifi-sec.psk", psk)
        r = self.run("con", "up", AP_CON)
        if r.returncode:
            raise RuntimeError(r.stderr.strip())

    def stop_ap(self) -> None:
        self.run("con", "down", AP_CON)

    def retry_saved(self) -> None:
        """Bring up the strongest saved Wi-Fi that is in range (NetworkManager picks)."""
        self.run("dev", "wifi", "rescan", "ifname", IFACE, timeout=30)
        self.run("dev", "connect", IFACE, timeout=60)

    def connect(self, ssid: str, password: str) -> tuple[bool, str]:
        args = ["dev", "wifi", "connect", ssid, "ifname", IFACE]
        if password:
            args += ["password", password]
        r = self.run(*args, timeout=60)
        if r.returncode == 0:
            return True, ""
        self.run("con", "delete", ssid)            # don't keep a profile with a wrong password
        return False, (r.stderr or r.stdout).strip()


class FakeNM(NM):
    """For --dry-run on a laptop: pretends to be NetworkManager."""
    def __init__(self):
        self.ap = False
        self.up = False

    def online(self): return self.up
    def ap_active(self): return self.ap
    def has_saved_wifi(self): return False
    def prepare_radio(self): return ""
    def diagnostics(self): return "(dry run)"
    def scan(self):
        return [{"ssid": "Hardy Home", "signal": 82, "secure": True}, {"ssid": "Neighbor 5G", "signal": 40, "secure": True},
                {"ssid": "Guest", "signal": 35, "secure": False}]
    def start_ap(self, ssid, psk): self.ap = True
    def stop_ap(self): self.ap = False
    def retry_saved(self): pass
    def connect(self, ssid, password):
        time.sleep(2)
        ok = not password.startswith("wrong")
        self.up = ok
        return ok, "" if ok else "Secrets were required, but not provided."


# --------------------------------------------------------------------------- #
# State shared with the LED service
# --------------------------------------------------------------------------- #
def write_state(state: str, ssid: str = "", psk: str = "", note: str = "") -> None:
    WIFI_STATE.parent.mkdir(parents=True, exist_ok=True)
    tmp = WIFI_STATE.with_suffix(".tmp")
    # "<STATE> <ssid> <psk> <note>" ; ssid has no spaces (we choose it)
    tmp.write_text(" ".join(x for x in (state, ssid, psk, note) if x) + "\n")
    tmp.chmod(0o644)
    os.replace(tmp, WIFI_STATE)


def board_identity() -> tuple[str, str]:
    """Stable hotspot name and password for this board."""
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    f = STATE_DIR / "hotspot.txt"
    if f.exists():
        ssid, psk = f.read_text().split()[:2]
        return ssid, psk
    serial = ""
    try:
        serial = next(l.split(":")[1].strip() for l in open("/proc/cpuinfo") if l.startswith("Serial"))
    except (OSError, StopIteration):
        pass
    num = int(serial[-4:], 16) % 10000 if serial else secrets.randbelow(10000)
    ssid = f"ScoreTime-{num:04d}"
    psk = "".join(secrets.choice("23456789") for _ in range(8))
    f.write_text(f"{ssid} {psk}\n")
    f.chmod(0o600)
    return ssid, psk


# --------------------------------------------------------------------------- #
# Captive portal
# --------------------------------------------------------------------------- #
PAGE = """<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Score Time setup</title>
<style>
body{{margin:0;background:#0d0f12;color:#eef1f5;font:16px/1.5 system-ui,-apple-system,sans-serif}}
main{{max-width:440px;margin:0 auto;padding:22px 18px;display:flex;flex-direction:column;gap:16px}}
h1{{font-size:22px;margin:0}} .card{{background:#161a20;border:1px solid #2a313b;border-radius:14px;padding:16px}}
label{{display:flex;flex-direction:column;gap:6px;color:#8b95a3;font-size:14px}}
select,input{{font:inherit;background:#1d222a;color:#eef1f5;border:1px solid #2a313b;border-radius:10px;padding:12px}}
button{{font:inherit;font-weight:650;background:#b8f23a;color:#14200a;border:0;border-radius:12px;padding:13px;width:100%}}
.muted{{color:#8b95a3;font-size:14px}} .err{{color:#ff8a8a}} form{{display:flex;flex-direction:column;gap:14px}}
</style></head><body><main>{body}</main></body></html>"""


def portal_form(nets: list[dict], error: str = "") -> str:
    opts = "".join(f'<option value="{html.escape(n["ssid"], True)}">{html.escape(n["ssid"])}'
                   f'{"" if n["secure"] else " (open)"}</option>' for n in nets)
    err = f'<p class="err" role="alert">{html.escape(error)}</p>' if error else ""
    return PAGE.format(body=f"""
<h1>Set up your Score Time board</h1>
<p class="muted">Step 1 of 2: connect the board to your home Wi-Fi.</p>{err}
<form class="card" method="post" action="/connect">
  <label>Wi-Fi network<select name="ssid">{opts}<option value="">Other (type it below)…</option></select></label>
  <label>Network name, if not listed<input name="other" autocomplete="off" autocapitalize="none"></label>
  <label>Wi-Fi password<input name="password" type="password" autocomplete="off"></label>
  <button type="submit">Connect</button>
</form>
<p class="muted">Step 2: when the board is online it shows a QR code. Scan it with your camera to sign in and pick your teams.</p>""")


def portal_connecting(ssid: str) -> str:
    return PAGE.format(body=f"""
<h1>Connecting to {html.escape(ssid)}…</h1>
<div class="card">This setup network will disappear and your phone will go back to your normal Wi-Fi.
<br><br><strong>Next:</strong> in about a minute the board shows a <strong>QR code</strong>.
Point your camera at it to sign in (or create an account) and link the board.</div>
<p class="muted">If the board shows the setup network again, the Wi-Fi password was wrong. Join it again and retry.</p>""")


class Portal:
    def __init__(self, nm: NM, port: int = 80, host: str = "0.0.0.0"):
        self.nm, self.port, self.host = nm, port, host
        self.nets: list[dict] = []
        self.error = ""
        self.httpd: ThreadingHTTPServer | None = None
        self.pending: tuple[str, str] | None = None
        self.last_seen = 0.0             # last time a phone loaded the setup page

    def start(self):
        portal = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, fmt, *a):
                log.debug(fmt, *a)

            def _send(self, body: str, code=200):
                b = body.encode()
                self.send_response(code)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(b)))
                self.end_headers()
                self.wfile.write(b)

            def do_GET(self):
                portal.last_seen = time.time()
                log.info("portal GET %s%s from %s", self.headers.get("Host", "?"), self.path, self.client_address[0])
                # Any URL (Apple /hotspot-detect.html, Android /generate_204, Windows
                # /connecttest.txt...) gets the portal, so phones pop it up automatically.
                if self.headers.get("Host", "").split(":")[0] not in (AP_ADDR, "localhost", "127.0.0.1") \
                        and self.path not in ("/hotspot-detect.html",):
                    self.send_response(302)
                    self.send_header("Location", f"http://{AP_ADDR}/")
                    self.end_headers()
                    return
                self._send(portal_form(portal.nets, portal.error))

            def do_POST(self):
                portal.last_seen = time.time()
                n = min(int(self.headers.get("Content-Length") or 0), 4096)
                form = urllib.parse.parse_qs(self.rfile.read(n).decode(errors="replace"))
                ssid = (form.get("other", [""])[0].strip() or form.get("ssid", [""])[0].strip())[:32]
                pw = form.get("password", [""])[0][:63]
                if not ssid:
                    return self._send(portal_form(portal.nets, "Pick a network or type its name."))
                if pw and len(pw) < 8:
                    return self._send(portal_form(portal.nets, "Wi-Fi passwords are at least 8 characters."))
                self._send(portal_connecting(ssid))
                portal.pending = (ssid, pw)

        self.httpd = ThreadingHTTPServer((self.host, self.port), H)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def stop(self):
        if self.httpd:
            self.httpd.shutdown()
            self.httpd.server_close()
            self.httpd = None


def dns_lookup(name: str, server: str, timeout: float = 3.0, port: int = 53) -> str | None:
    """Minimal DNS A query (stdlib only); returns the first IPv4 answer or None."""
    import socket
    import struct
    qid = int(time.time() * 1000) & 0xFFFF
    q = struct.pack(">HHHHHH", qid, 0x0100, 1, 0, 0, 0)
    q += b"".join(bytes([len(p)]) + p.encode() for p in name.split(".")) + b"\0" + struct.pack(">HH", 1, 1)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sk:
        sk.settimeout(timeout)
        try:
            sk.sendto(q, (server, port))
            data = sk.recv(512)
        except OSError:
            return None
    if len(data) < 12 or struct.unpack(">H", data[6:8])[0] == 0:
        return None
    i = len(q)                                   # answers follow the echoed question
    while i + 12 <= len(data):
        if data[i] & 0xC0 == 0xC0:
            i += 2
        else:
            while data[i]:
                i += data[i] + 1
            i += 1
        rtype, _, _, rdlen = struct.unpack(">HHIH", data[i:i + 10])
        i += 10
        if rtype == 1 and rdlen == 4:
            return ".".join(str(b) for b in data[i:i + 4])
        i += rdlen
    return None


def check_captive_dns() -> None:
    """Phones only pop up the setup page if every name resolves to the Pi."""
    time.sleep(2)                                 # give NetworkManager's dnsmasq a moment
    got = dns_lookup("connectivitycheck.gstatic.com", AP_ADDR)
    if got == AP_ADDR:
        log.info("captive DNS ok (any name -> %s)", AP_ADDR)
    else:
        log.warning("captive DNS NOT working: connectivitycheck.gstatic.com -> %s (want %s); "
                    "check /etc/NetworkManager/dnsmasq-shared.d/scoretime-captive.conf", got, AP_ADDR)


def run(nm: NM, port: int, host: str):
    ssid, psk = board_identity()
    if not isinstance(nm, FakeNM):
        problem = nm.prepare_radio()
        if problem:
            boot_log(f"Wi-Fi not ready at start: {problem}", nm)
        boot_wifi = read_boot_wifi()
        if boot_wifi:
            write_state("CONNECTING", boot_wifi[0].replace(" ", "_"))
            ok, err = nm.connect(*boot_wifi)
            boot_log(f"{BOOT_WIFI}: joined {boot_wifi[0]}" if ok else f"{BOOT_WIFI}: couldn't join {boot_wifi[0]}: {err}")
            try:
                (BOOT_DIR / BOOT_WIFI).rename(BOOT_DIR / (BOOT_WIFI + ".used"))   # don't keep the password around
            except OSError:
                pass
    offline_since = None if nm.has_saved_wifi() else 0.0   # never set up -> hotspot right away
    last_error = ""
    failures = 0
    while True:
        if nm.online():
            offline_since = None
            write_state("CONNECTED")
            time.sleep(15)
            continue
        now = time.time()
        offline_since = now if offline_since is None else offline_since
        if now - offline_since < SETUP_AFTER:
            write_state("CONNECTING")
            time.sleep(5)
            continue

        # ---- setup mode -------------------------------------------------- #
        portal = Portal(nm, port, host)
        portal.error = last_error
        portal.nets = nm.scan()                       # scan before the radio becomes an AP
        try:
            nm.start_ap(ssid, psk)
        except Exception as e:
            failures += 1
            # Show it on the LEDs instead of leaving the board on "can't reach server".
            write_state("WIFI_ERROR", "", "", str(failures))
            boot_log(f"hotspot failed (try {failures}): {e}", nm if failures <= 3 else None)
            nm.prepare_radio()
            time.sleep(15)
            continue
        failures = 0
        write_state("HOTSPOT", ssid, psk, "RETRY" if last_error else "")
        portal.start()
        log.info("setup hotspot %s up, portal on :%d", ssid, port)
        if not isinstance(nm, FakeNM):
            check_captive_dns()
        ap_since = time.time()
        while portal.pending is None:
            time.sleep(1)
            # A saved Wi-Fi that was only briefly down (router reboot, slow start)
            # shouldn't leave the board stuck in setup mode: while nobody is using
            # the setup page, drop the hotspot every few minutes and let
            # NetworkManager try the saved networks again.
            idle = time.time() - max(ap_since, portal.last_seen)
            if nm.has_saved_wifi() and idle > RETRY_HOME_AFTER:
                break
        if portal.pending is None:
            log.info("hotspot idle, trying saved Wi-Fi again")
            portal.stop()
            nm.stop_ap()
            nm.retry_saved()
            offline_since = time.time()          # another SETUP_AFTER seconds to reconnect
            continue
        want_ssid, pw = portal.pending
        time.sleep(3)                                 # let the "connecting" page reach the phone
        portal.stop()
        nm.stop_ap()
        write_state("CONNECTING", want_ssid.replace(" ", "_"))
        ok, err = nm.connect(want_ssid, pw)
        if ok:
            log.info("joined %s", want_ssid)
            offline_since, last_error = None, ""
            continue
        log.warning("could not join %s: %s", want_ssid, err)
        last_error = f"Couldn't join {want_ssid}. Check the password and try again."
        offline_since = 0.0                           # straight back to setup mode


def main(argv=None):
    p = argparse.ArgumentParser(description="Score Time Wi-Fi setup portal")
    p.add_argument("--dry-run", action="store_true", help="fake NetworkManager; portal on localhost:8080")
    p.add_argument("--port", type=int)
    args = p.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    global STATE_DIR, WIFI_STATE
    if args.dry_run:
        STATE_DIR = Path(os.path.expanduser("~/.scoretime"))
        WIFI_STATE = STATE_DIR / "wifi_state"
        print("Portal preview: http://localhost:%d  (a password starting with 'wrong' simulates a failure)" % (args.port or 8080))
        run(FakeNM(), args.port or 8080, "127.0.0.1")
    else:
        run(NM(), args.port or 80, "0.0.0.0")


if __name__ == "__main__":
    main()
