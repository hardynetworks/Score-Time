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
| `device/setup/` | Pi installers (`install.sh` picks Pi 4 or Zero 2 W) and Wi-Fi reset script (the setup portal itself is `device/scoretime/setup_portal.py`) |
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

Add `--test-alert` to the device command to play a score alert straight away.

On power on the board plays a 5 second boot animation that ends on the Score Time logo (see `boot-splash.gif`), and keeps the logo up while the first scores load. Add `--splash` to `--gif` to include it in a preview, or set `"splash": false` in `/etc/scoretime/config.json` to skip it. The board remembers the panel color order from the app, so the logo shows in the right colors on boot.

Leave out `SCORETIME_DEMO=1` (and use `--source espn` on the device) for real live scores.

## Features

- **Score alerts.** When a team you follow (or either team in a pinned game) scores, the board flashes the team color with TOUCHDOWN, FIELD GOAL, GOAL, RUN SCORES and so on, shows the new score, then holds that game for a few seconds. NBA and college basketball don't alert, because they score too often. You can switch alerts off per board in Settings. The virtual board has a **Test alert** button.
- **Custom messages.** In the app's Messages tab, type up to 80 characters and pick a color. **Show now** scrolls it big across the whole board twice, even during a game (it waits up to 10 minutes for an offline board). **Keep on board** adds it to the regular scroll until you delete it (up to 10 per board).
- **Favorite players.** At the bottom of the Teams tab, pick up to 6 players from any team. The board adds a card with each player's stat line (passing/rushing/receiving, points/rebounds/assists, goals/assists/shots, hits/RBI or innings/strikeouts, saves). It updates live during their game, and otherwise shows their last game.
- **Market ticker.** In Settings, search for stocks, ETFs, indexes or coins (up to 12) and choose whether they show between games or always. Each shows its price and today's change in green or red. Crypto prices come from CoinGecko's free keyless API (attribution shown in the app); stock quotes come from Yahoo Finance's unofficial chart endpoint and may be delayed. Both are fetched once per 2 minutes on the server for every board.
- **Fantasy football (Sleeper).** At the bottom of the Teams tab, enter your Sleeper username, pick your league and your team. The board shows this week's matchup (or the whole league) with live points, your team in gold, and green for whoever is ahead. It uses Sleeper's free public API (no login); ESPN and Yahoo fantasy need a login, so they aren't supported.
- **Night schedule.** Pick a time window in Settings to dim the board or turn the screen off. Windows can cross midnight and use the board's time zone.

## How setup works for an end user

1. **First boot, no Wi-Fi known.** The board starts a password-protected hotspot and shows `JOIN WIFI: SCORETIME-1234` and `PASSWORD: 48213907` on the LEDs. The password is unique to the board and only appears there.
2. The user joins that network on their phone. A setup page opens automatically (or they go to `http://10.42.0.1`), where they pick their home Wi-Fi and type its password. If the password is wrong, the board says so and the hotspot comes back.
3. **Online.** The board shows a **QR code** next to a 6-character code.
4. Scanning the QR opens `score.hardynetworks.net/L/<token>`. The user creates an account or logs in, and the board links to it automatically. They can also type the code under **Add a display**.

The Pi never sees the user's account password: the QR carries a one-time token, and the server only stores its SHA-256.

If the board later loses Wi-Fi for 90 seconds, the setup hotspot returns. To start over, run `sudo scoretime-wifi-reset` to forget Wi-Fi, or use **Settings > Remove this display** in the app, after which the board shows a new QR code.

Preview the setup page on any computer with `cd device && python -m scoretime.setup_portal --dry-run`, then open http://localhost:8080. Any password starting with `wrong` simulates a failed join.

## Installing on the Pi

Flash **Raspberry Pi OS Lite (64-bit)**, enable SSH in Raspberry Pi Imager, then:

```bash
git clone https://github.com/hardynetworks/score-time.git
cd score-time
sudo ./device/setup/install.sh        # points at https://score.hardynetworks.net
sudo reboot
```

`install.sh` reads the board model from `/proc/device-tree/model` and runs the matching installer:

| Board | Installer | Config template |
|---|---|---|
| Raspberry Pi 4 / 400 / CM4 | `device/setup/install-pi4.sh` | `device/config.example.json` |
| Raspberry Pi Zero 2 W | `device/setup/install-zero2.sh` | `device/config.zero2.example.json` |
| Anything else | Pi 4 installer, with a warning | |

To force one, run `sudo SCORETIME_BOARD=zero2 ./device/setup/install.sh` (or `pi4`).

The settings live in `/etc/scoretime/config.json`. A re-run of the installer keeps an existing config file.

### Pi Zero 2 W

The Zero 2 W works but has a quarter of the RAM and a slower CPU, so its installer is tuned for that:

- The install takes about 20-40 minutes because the LED driver compiles on the Pi. A temporary 1 GB swap file is added during the compile so it doesn't run out of memory, and removed when it's done.
- Config defaults: `gpio_slowdown: 2` (the Zero's GPIO is slower than the Pi 4's) and `pwm_bits: 10` (a little less color depth in exchange for a higher refresh rate on three chained panels). If you see flicker or garbage, try `gpio_slowdown` 1 or 3.
- The service (`scoretime-zero2.service`, installed as `scoretime.service`) caps Python's memory arenas and protects the display from the out-of-memory killer.
- Frees memory and CPU: GPU memory set to 16 MB (no monitor is used), Bluetooth and the keyboard-hotkey daemon turned off.
- Flicker: the refresh rate is held steady at 120 Hz (`limit_refresh_rate_hz`), CPU core 3 is kept free of interrupts and timer ticks, Wi-Fi power saving is off and the apt/man-db background timers are disabled. If you still see a short flicker, try `limit_refresh_rate_hz` 100 or 90; set 0 to turn the limit off.

### Hardware notes

- **Adapter board mapping.** `hardware_mapping: "regular"` fits most generic and Waveshare-style HATs. Use `adafruit-hat` for the Adafruit bonnet/HAT, or `adafruit-hat-pwm` if you did the GPIO4-to-18 jumper mod (less flicker).
- **GPIO speed.** On a Pi 4 keep `gpio_slowdown` at 3 or 4; on a Zero 2 W start at 2. If you see garbage or ghosting, raise it.
- **P2.5 panels** sometimes use an FM6126A driver chip. If they stay dark or show noise, set `"panel_type": "FM6126A"`. If colors are swapped (for example blue shows as green), pick another **Panel color order** in the app under Settings. The board shows a color test for 20 seconds after each change. (`"rgb_sequence"` in the config does the same thing in the driver; use one or the other, not both.)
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

Production runs at **https://score.hardynetworks.net** on a shared Docker host behind NetBird's reverse proxy, with DNS on Cloudflare. Step-by-step instructions are in [`deploy/NETBIRD.md`](deploy/NETBIRD.md). The Pi installer and the device config use that URL by default.

The backend is small (one Python process plus SQLite, roughly 60-100 MB of RAM), so it sits fine next to other services. Install or update it with one command. It asks for the port, the listen address (it detects your NetBird IP) and the public URL:

```bash
curl -fsSL https://raw.githubusercontent.com/hardynetworks/Score-Time/main/deploy/install-server.sh | sudo bash
```

Run it again to update, or add `--reconfigure` (`... | sudo bash -s -- --reconfigure`) to change the port. To test a branch before it's merged, put `SCORETIME_BRANCH=<branch>` after `sudo` and use that branch in the URL. A virtual LED board for testing without a Pi is at `/demo`. For other setups, `deploy/Caddyfile` and `deploy/nginx-scoretime.conf` are samples for a classic reverse proxy.

### Known gaps in this starter (next steps)

- **Password reset needs email.** Accounts use email and password (scrypt-hashed, HttpOnly session cookie, login throttling), but there's no "forgot password" flow yet, because it needs an email provider (Postmark, Resend, SES or similar).
- No team logos on the LEDs (colors and abbreviations only).
- No over-the-air updates for the Pi yet. `git pull` and re-running the installer works for now.
