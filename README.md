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

Add `--test-alert` to the device command to play a score alert straight away. Add `--test-countdown 15` to count down to a pretend game 15 seconds away and play the kickoff animation.

On power on the board plays a 5 second boot animation that ends on the Score Time logo (see `boot-splash.gif`), and keeps the logo up while the first scores load. Add `--splash` to `--gif` to include it in a preview, or set `"splash": false` in `/etc/scoretime/config.json` to skip it. The board remembers the panel color order from the app, so the logo shows in the right colors on boot.

If the board is mounted upside down, turn on **Flip screen upside down** in the app's Settings tab (`settings.rotate = 180`). Everything on the panels, boot logo and setup screens included, turns around; the board remembers it across reboots. Boards that run without the cloud app can set `"rotate": 180` in `config.json`.

Leave out `SCORETIME_DEMO=1` (and use `--source espn` on the device) for real live scores.

## Features

- **Install as an app.** On a phone the site offers to install itself on the login and home screens: a one-tap Install on Android, the Share > Add to Home Screen steps on iPhone and iPad. "Not now" hides the offer for 30 days; the link at the bottom of the home screen stays. Needs HTTPS on Android.
- **Score alerts.** When a team scores in a game with one of your teams (or a pinned game), the board flashes the team color with GOAL, RUN SCORES and so on, shows the new score, then holds that game for a few seconds. "Alert for" in Settings picks every game on the board, games with your teams (default) or only your teams. NBA and college basketball don't alert, because they score too often (in game mode your team's 3-pointers play an animation). Big moments play pixel animations in the team's colors: touchdown, field goal and first down (football), home run or a run sliding home (baseball), hockey and soccer goals, and a FINAL / WIN celebration when a team you follow wins (any sport). You can switch alerts off per board in Settings. The virtual board has a **Test alert** button (each tap plays the next animation for that game's sport).
- **Stream delay.** Settings has a "Stream delay" slider and seconds box (0 to 240 seconds, default 15). The board and the virtual board hold scores, alerts, animations, last play, win probability and player stats back by that much, so they don't spoil a game on a TV or stream that runs behind ESPN. Settings and messages still apply right away.
- **Game day countdown.** On game day (12 hours before the start) a team you follow gets a full-screen countdown: both logos, KICKOFF IN (TIP-OFF, FIRST PITCH, PUCK DROP), the clock ticking in H:MM:SS, and the teams, start time and TV channel. It takes turns with the scores (10 seconds of every 40) and stays up for the last 5 minutes; the last 10 seconds count down huge. At zero the board plays a kickoff animation once: the logos charge in and clash, VS, then KICKOFF! with light rays and confetti in both team colors, ending on GAME ON. Switch it off in Settings ("Game day countdown"). The virtual board has a **Test countdown** button. Drawn in `device/scoretime/countdown.py`, mirrored in `server/static/led.js`.
- **Football animations.** Touchdowns play a pixel runner breaking into the end zone, a spike and fireworks; field goals show the kick sailing through the uprights ("IT'S GOOD!"). In game mode, your team's first downs play a first-down animation (yellow line, chain crew, ref signal). Drawn in `device/scoretime/anims.py`, mirrored in `server/static/led.js`.
- **Custom messages.** In the app's Messages tab, type up to 80 characters and pick a color. **Show now** scrolls it big across the whole board twice, even during a game (it waits up to 10 minutes for an offline board). **Keep on board** adds it to the regular scroll until you delete it (up to 10 per board).
- **Favorite players.** At the bottom of the Teams tab, pick up to 6 players from any team. The board adds a card with each player's stat line (passing/rushing/receiving, points/rebounds/assists, goals/assists/shots, hits/RBI or innings/strikeouts, saves). It updates live during their game, and otherwise shows their last game.
- **Market ticker.** In Settings, search for stocks, ETFs, indexes or coins (up to 12) and choose whether they show between games or always. Each shows its price and today's change in green or red. Crypto prices come from CoinGecko's free keyless API (attribution shown in the app); stock quotes come from Yahoo Finance's unofficial chart endpoint and may be delayed. Both are fetched once per 2 minutes on the server for every board.
- **Fantasy football (Sleeper).** At the bottom of the Teams tab, enter your Sleeper username, pick your league and your team. The board shows this week's matchup (or the whole league) with live points, your team in gold, and green for whoever is ahead. It uses Sleeper's free public API (no login); ESPN and Yahoo fantasy need a login, so they aren't supported.
- **Golf simulator mode.** While you play Infinite Tees or Muni Golf, the board shows the yards to the pin and how far you hit it. Each shot flies across the board with the yards counting up. Pick the simulator and the screen (split, hole map, or taking turns) in Settings under "Golf simulator", which also has the setup steps. See [Golf simulator helper](#golf-simulator-helper).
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

### Easiest: flash a ready-made image

There's a ready-to-flash image for each board, with Raspberry Pi OS Lite (64-bit) and Score Time already installed:

| Board | Image |
|---|---|
| Raspberry Pi 4 / 400 | `scoretime-pi4-YYYYMMDD.img.xz` |
| Raspberry Pi Zero 2 W | `scoretime-zero2-YYYYMMDD.img.xz` |

Get them from the [Releases page](https://github.com/hardynetworks/score-time/releases), or from the newest run of the **Pi images** workflow on the [Actions tab](https://github.com/hardynetworks/score-time/actions/workflows/pi-images.yml) (scroll to *Artifacts*; it downloads as a .zip holding the .img.xz).

1. Open **Raspberry Pi Imager**, choose your board, then **Operating System > Use custom** and pick the `.img.xz` file. Choose the SD card and write it.
2. Imager offers OS customisation. You can skip it; the image has working defaults. If you do use it, leave Wi-Fi empty so the board starts its own setup hotspot (or fill it in to skip the hotspot).
3. Put the card in the Pi and power it up. The first boot takes a minute or two longer while the card is expanded. Then the board shows the boot logo and its **ScoreTime-NNNN** setup hotspot with the password on the LEDs. Join it from your phone, pick your home Wi-Fi, then add the board in the app at score.hardynetworks.net with the 6-character code it shows.

If the board shows **WIFI SETUP PROBLEM**, put the SD card in a computer and open `scoretime-wifi-log.txt` on the boot partition for the details. You can also skip the hotspot: create `scoretime-wifi.txt` on the boot partition with two lines, `ssid=Your Wi-Fi` and `password=your password`. The board joins that network at startup, then renames the file to `scoretime-wifi.txt.used` so the password isn't left on the card.

Image defaults: hostname `scoretime`, user `scoretime` with password `scoretime` (you must pick a new one at the first login), SSH on, Wi-Fi country US. Build your own with `sudo image/build-image.sh pi4|zero2 raspios-lite-arm64.img out.img` (the workflow does exactly this; set `WIFI_COUNTRY` for another country). Pushing a tag like `v1.0` builds both images and attaches them to a release.

### Software updates

Boards update themselves from this repository's `main` branch. In the app, **Settings > Software updates** has:

- **Automatic updates** (on by default): the board checks GitHub once a night between 2 and 5 AM, never during a live game. A board that's been off at night checks after two days whenever no game is live.
- **Check for updates now**: the board checks within a few seconds and installs anything new.
- **The latest version, and which one is installed** on the board, on the server and in the golf helper, each marked **Latest** or **Update available** with what it's still missing. A version is a commit on `main`, shown as its date and title, so there is nothing to number by hand. The server asks GitHub at most every few minutes. The golf helper does have a number (`version` in `golf-helper/main.go`): raise it with every change to the helper, or the app can't tell that a PC has the old one.

An update downloads the new version, re-runs the installer (keeping `/etc/scoretime/config.json` and the compiled LED driver), and restarts the display, or reboots if boot settings changed. If the install fails, the board goes back to the version it had. On the board itself: `sudo scoretime-update` (or `--check`, `--force`); the log is `/var/log/scoretime-update.log`. To follow another fork or branch, edit `/etc/scoretime/update.conf`. Boards installed before updates were added need the installer run once more to get the updater.

### By hand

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
- **Screen flicker fix in the app** (Settings): pick Standard (config file as is), Steady (120 Hz lock, 10-bit color), Extra steady (90 Hz, 8-bit), Camera friendly (fastest refresh for phone cameras) or Custom sliders. No SSH or JSON editing needed. The board saves the choice to `/var/lib/scoretime/display_tuning.json` (on top of the config's `hardware` section), restarts the LED driver for a few seconds and shows a 20 second test pattern. **Show test pattern** shows it again without changing anything. To undo by hand, delete that file and restart the service.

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

## Golf simulator helper

`golf-helper/` is a small Windows program (Go, no dependencies) for the simulator PC. How it gets the numbers depends on the simulator picked in the app:

- **Infinite Tees:** it sits between the launch monitor's software and the simulator and passes everything on unchanged, both ways.

  ```
  launch monitor -> rela (or other GSPro Open Connect software) -> helper :9921 -> Infinite Tees :999
                                                                     `-> Score Time server -> your boards
  ```
- **Muni Golf:** it reads the numbers off the screen with Windows' built-in text recognition (`hud.go`, `screen.go`, `ocr_windows.go`), a few times a second. Muni keeps its own launch monitor connection. Pictures stay on the PC. Pressing Enter in its window saves `ScoreTimeScreen1.png` (one per monitor) next to the helper, for fixing problems. This gives yards to the pin, carry, total, club, hole, par and the score, so birdies and better get an animation. It looks for Muni's labels in the corners of each monitor, so a big change to Muni's screen layout would need an update here.

- `server/Dockerfile` builds it, and the app offers it at `/download/ScoreTimeGolf.exe`. It links to an account with a one-time code and gets a token that can only send golf data.
- **With Infinite Tees, yards to the pin** come from the simulator's replies (`Player.DistanceToTarget` in the Code 201 message), read as yards. The published Open Connect format doesn't include that field. Infinite Tees has been seen sending it. Without it the board shows the shots only.
- **Shot distance** is the launch monitor's carry when it sends one, otherwise a ball-flight estimate. Roll is always an estimate, so the total can differ from the simulator's by some yards.
  Hole number and par aren't in the protocol. The shot count starts over when the distance jumps to a new hole.
- `ScoreTimeGolf.exe -relink` links it to another account; `-listen` changes the port.
- Tests: `cd golf-helper && go test ./...`. `.github/workflows/golf-helper.yml` runs them on Windows with the real text recognition.

### Known gaps in this starter (next steps)

- **Password reset needs email.** Accounts use email and password (scrypt-hashed, HttpOnly session cookie, login throttling), but there's no "forgot password" flow yet, because it needs an email provider (Postmark, Resend, SES or similar).
- No team logos on the LEDs (colors and abbreviations only).
