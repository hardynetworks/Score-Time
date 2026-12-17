# ESPN says 403 Forbidden

ESPN's CDN (Akamai) blocks some hosting providers' IP addresses. You can check
from the server:

    curl -4 -s -o /dev/null -w '%{http_code}\n' https://site.api.espn.com/apis/site/v2/sports/football/nfl/scoreboard

`403` means this server is blocked. `200` means the problem is somewhere else.

## Fix: fetch through another machine

The server makes all score requests itself (once for every user), so it only
needs one machine that ESPN accepts, such as a Raspberry Pi or PC at home that
is already a NetBird peer. Run a small HTTP proxy there that only NetBird
can reach:

    # on the home machine (Debian / Ubuntu / Raspberry Pi OS)
    sudo apt install -y tinyproxy
    NB=$(ip -4 -o addr show dev wt0 | awk '{print $4}' | cut -d/ -f1)
    sudo sed -i "s/^#\?Listen .*/Listen $NB/; s/^Port .*/Port 8888/" /etc/tinyproxy/tinyproxy.conf
    echo "Allow 100.64.0.0/10" | sudo tee -a /etc/tinyproxy/tinyproxy.conf
    sudo systemctl restart tinyproxy
    echo "proxy: http://$NB:8888"

Make sure your NetBird access policy lets the Score Time server reach that peer.

Then on the Score Time server:

    echo 'SCORETIME_FETCH_PROXY=http://<home peer NetBird IP>:8888' | sudo tee -a /opt/scoretime-server/.env
    cd /opt/scoretime-server && sudo docker compose up -d

Test it from the server first:

    curl -x http://<home peer NetBird IP>:8888 -s -o /dev/null -w '%{http_code}\n' https://site.api.espn.com/apis/site/v2/sports/football/nfl/scoreboard

ESPN traffic is light: about one request per league every 20 seconds during
live games, shared by every user and board.
