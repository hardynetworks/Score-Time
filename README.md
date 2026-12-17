# Score Time

A DIY live sports scoreboard: a Raspberry Pi 4 drives three chained 64x32 P2.5 RGB LED panels (192x32 pixels) and scrolls the scores of the games you pick in a phone web app.

```
 phone web app  ──HTTPS──▶  cloud backend (FastAPI + SQLite)  ──▶  ESPN scoreboard JSON
                                  ▲   (caches each league ~20 s)
                                  │ polls every 15 s (60 s when nothing is live)
                       Raspberry Pi 4 + RGB matrix HAT + 3 × 64x32 panels
```

| Folder | What it is |
|---|---|
| `device/` | Pi display service (`python -m scoretime`), with a terminal simulator and GIF export for testing without hardware |
| `device/setup/` | Installer, Comitup Wi-Fi hotspot config, Wi-Fi reset script |
| `server/` | Cloud API, device pairing, and the phone web app (`server/static/index.html`) |
| `shared/` | ESPN client and normalizer, plus offline demo data, used by both sides |
| `deploy/` | Sample nginx and Caddy configs for running the server on a subdomain |
| `tests/` | `pytest -q` covers the normalizer, the game filter, rendering and pairing |

## Try it with no hardware

```bash
pip install pillow fastapi "uvicorn[standard]"

# 1. LED simulator in your terminal with sample games (needs a truecolor terminal at least 192 columns wide)
cd device && python -m scoretime --sim --source demo
#    or render an animated preview:  python -m scoretime --source demo --gif preview.gif

# 2. Backend and phone app with sample games
cd server && SCORETIME_DEMO=1 uvicorn app:app --port 8000
#    open http://localhost:8000 (on your phone, use your computer's LAN IP)

# 3. Simulated board talking to that backend: it shows a pair code; type it into the app
cd device && python -m scoretime --sim --source cloud --server http://localhost:8000
```

Leave out `SCORETIME_DEMO=1` (and use `--source espn` on the device) for real live scores.

## How setup works for an end user

1. **First boot, no Wi-Fi known.** [Comitup](https://davesteele.github.io/comitup/) brings up an open hotspot named `ScoreTime-1234`, and the LEDs scroll "WIFI SETUP: JOIN 'ScoreTime-1234'".
2. The user joins that network on their phone. A captive portal opens (or they go to `http://10.41.0.1`), where they pick their home Wi-Fi and enter its password. The Pi saves it with NetworkManager and reconnects. If it later can't reach any known network, the hotspot comes back on its own.
3. **Online.** The board registers with the server and shows a 6-character code, such as `K7QAP4`.
4. In the phone app, the user taps **Add a display** and types the code. The board is now linked to their account and starts showing the leagues, teams and pinned games they choose.

To start over, run `sudo scoretime-wifi-reset` to forget Wi-Fi, or **Settings > Remove this display** in the app to get a new pair code.

An alternative to Comitup is [balena WiFi Connect](https://github.com/balena-os/wifi-connect), which works the same way (NetworkManager plus a captive portal). Comitup was picked because it installs from apt on Raspberry Pi OS and has a state-change hook the LED service uses.

## Installing on the Pi

Flash **Raspberry Pi OS Lite (64-bit)**, enable SSH in Raspberry Pi Imager, then:

```bash
git clone https://github.com/hardynetworks/score-time.git
cd score-time
sudo ./device/setup/install.sh        # points at https://scores.hardynetworks.net
sudo reboot
```

The settings live in `/etc/scoretime/config.json` (see `device/config.example.json`).

### Hardware notes

- **Adapter board mapping.** `hardware_mapping: "regular"` fits most generic and Waveshare-style HATs. Use `adafruit-hat` for the Adafruit bonnet/HAT, or `adafruit-hat-pwm` if you did the GPIO4-to-18 jumper mod (less flicker).
- **Pi 4 speed.** Keep `gpio_slowdown` at 3 or 4. If you see garbage or ghosting, raise it.
- **P2.5 panels** sometimes use an FM6126A driver chip. If they stay dark or show noise, set `"panel_type": "FM6126A"`. If red and blue are swapped, set `"rgb_sequence": "RBG"` (or another order).
- **Chaining.** Run a ribbon from the HAT to the INPUT of panel 1, then from panel 1's OUTPUT to panel 2's INPUT, and the same from panel 2 to panel 3. The service treats them as one 192x32 display.
- **Power.** Each 64x32 P2.5 panel can draw about 3-4 A at full white. Use a **5 V supply rated 10 A or more** with its own leads to each panel, and power the Pi separately or from a proper 5 V rail. Don't power the panels through the Pi. Brightness around 60-70 % looks good indoors and runs much cooler.
- The installer turns off on-board audio (it shares hardware with the LED driver) and reserves CPU core 3 for the refresh thread.

## Sports data sources

| Source | Cost / key | Live scores | Notes |
|---|---|---|---|
| **ESPN site API** (`site.api.espn.com/apis/site/v2/sports/{sport}/{league}/scoreboard`) | Free, no key | Yes, near real time, all major US leagues plus college and soccer | **Unofficial and undocumented.** No SLA and no published terms for this use; it has changed without notice and sometimes returns 403 to aggressive pollers. Fine for personal use. **This is what the code uses**, with caching so the server makes one request per league per ~20 s. |
| **TheSportsDB** (`thesportsdb.com`) | Free key `123` (30 req/min); Premium about $9/month on Patreon | **Premium only** (v2 livescores) | Official, crowd-sourced. Good for team logos and metadata; slower live updates. |
| MLB Stats API (`statsapi.mlb.com`) | Free, no key | Yes, excellent | MLB only. Data is copyright MLB and licensed for individual, non-commercial use. |
| NHL API (`api-web.nhle.com`) | Free, no key | Yes | NHL only, unofficial. |
| SportsDataIO / Sportradar / API-Sports | Paid (free trials and tiers) | Yes, with an SLA | The route to take if this becomes a product you sell. |

All ESPN-specific parsing lives in `shared/espn.py` (`normalize_scoreboard`). Switching providers means writing one function that returns the same game dict.

**Before you sell boards:** ESPN's data is for personal use. A commercial product needs a licensed feed (SportsDataIO, Sportradar, and others), and you shouldn't use league or team logos and marks without permission. The LED renderer draws team colors and abbreviations only, no logos.

## Running the cloud backend

Production runs at **https://scores.hardynetworks.net** on a shared Docker host behind NetBird's reverse proxy, with DNS on Cloudflare. Step-by-step instructions are in [`deploy/NETBIRD.md`](deploy/NETBIRD.md). The Pi installer and the device config use that URL by default.

The backend is small (one Python process plus SQLite, roughly 60-100 MB of RAM), so it sits fine next to other services. `docker compose up -d --build` with `SCORETIME_BIND` / `SCORETIME_PORT` in `.env`. For other setups, `deploy/Caddyfile` and `deploy/nginx-scoretime.conf` are samples for a classic reverse proxy.

### Known gaps in this starter (next steps)

- **Accounts are a placeholder.** The app creates an anonymous account per browser. Add real sign-in (Supabase Auth, Clerk, Auth0, or email magic links) by replacing `current_user` in `server/app.py`.
- No team logos on the LEDs (colors and abbreviations only).
- No over-the-air updates for the Pi yet. `git pull` and re-running the installer works for now.
