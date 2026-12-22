# Hosting on score.hardynetworks.net (Docker + NetBird reverse proxy + Cloudflare DNS)

The flow: phone / Pi -> `https://score.hardynetworks.net` -> NetBird reverse proxy (TLS) -> NetBird tunnel -> this server's Score Time container.

## 1. Run the container

Easiest: `curl -fsSL https://raw.githubusercontent.com/hardynetworks/Score-Time/main/deploy/install-server.sh | sudo bash` does all of the steps below, asks for the port, and offers to set the Docker/NetBird boot order. Manual steps:

```bash
git clone https://github.com/hardynetworks/score-time.git && cd score-time
netbird status | grep "NetBird IP"          # e.g. 100.92.14.7/16
cp deploy/.env.example .env
nano .env                                   # SCORETIME_BIND=<that IP without /16>, SCORETIME_PORT=8000
docker compose up -d --build
curl http://$(grep BIND .env | cut -d= -f2):8000/healthz   # -> {"ok":true,"demo":false}
```

Why bind to the NetBird IP: Docker's published ports skip `ufw`/iptables INPUT rules, so a `0.0.0.0` bind would put the app straight onto the server's public IP. Binding to the NetBird IP means only peers on your NetBird network (the proxy included) can reach it, while the default `127.0.0.1` bind can't be reached by the proxy at all.

If the container fails to start after a reboot with "cannot assign requested address", Docker started before NetBird brought up its interface. Run `docker compose up -d` again. To make it permanent, add a systemd drop-in for docker with `After=netbird.service`.

### If this VPS is your NetBird server

When the NetBird management/proxy containers run on this same VPS, the VPS usually isn't a NetBird **peer**, so it has no `wt0` interface and no NetBird IP. NetBird's reverse proxy reaches services through peers, and NetBird's troubleshooting page says a non-peer target, or an app listening only on 127.0.0.1, returns 502. Make the server a peer of its own network:

```bash
curl -fsSL https://pkgs.netbird.io/install.sh | sh
netbird up --management-url https://<your NetBird domain> --setup-key <setup key from the dashboard>
ip -4 addr show wt0                       # now has a 100.x address
sudo bash /opt/scoretime-server/deploy/install-server.sh --reconfigure   # pick that address
```

Then use **Target type: Peer**, select this VPS, and enter your Score Time port.

## 2. Add the service in NetBird

Dashboard > **Networking > Reverse Proxy > Services > Add Service**
- Mode: **HTTP**
- Domain: `score.hardynetworks.net` (add it under custom domains first if NetBird asks)
- Target: **Peer** = this server, protocol **HTTP**, port **8000** (your `SCORETIME_PORT`)
- **Authentication: leave every method off (public).** The LED boards call `/api/device/*` with no browser, so they can't do SSO, a PIN or a password. If you want SSO in front of the phone app, add path targets: `/api/device` and `/healthz` set to **bypass auth**, and everything else with SSO on. Keep "Preserve Full Path" ON for every path target, because the app expects the full `/api/...` path.
- Optional: in Access Control, block countries you'll never use it from.

## 3. Cloudflare DNS

NetBird says to point a custom domain at the proxy with a **CNAME** to your proxy cluster address. If your self-hosted proxy runs on this server, the A record to its IP that you already have works the same way.
- Set the record to **DNS only (grey cloud)**. NetBird gets its own Let's Encrypt certificate and terminates TLS itself. With Cloudflare's orange-cloud proxy on, certificate issuance and TLS passthrough tend to break.
- If you later want the orange cloud, set Cloudflare SSL/TLS mode to **Full (strict)** only after NetBird shows the service as `active` with a valid certificate.

## 4. Check

```bash
curl https://score.hardynetworks.net/healthz        # {"ok":true,"demo":false}
```
Open `https://score.hardynetworks.net` on your phone. The site offers to install itself as an app (on iPhone it shows the Share > Add to Home Screen steps).

## Backups

All state is in the `scoretime-data` Docker volume (`/data/scoretime.db`):
```bash
docker compose exec scoretime python -c "import sqlite3; sqlite3.connect('/data/scoretime.db').backup(sqlite3.connect('/data/backup.db'))"
docker compose cp scoretime:/data/backup.db ./scoretime-backup.db
```
