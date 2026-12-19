# CCNY Shuttle beta — VPS deployment and port isolation

## Verified deployment (November 9, 2026)

- Public URL: **https://shuttle.syndrid.com/**
- DNS: proxied through Cloudflare to the existing Oracle ARM64 VPS
- Nginx: dedicated `server_name shuttle.syndrid.com` (shares only public ports 80/443)
- Static web root: `/var/www/shuttle.syndrid.com`
- TLS: dedicated Let's Encrypt certificate for `shuttle.syndrid.com`; automatic renewal should be checked periodically
- Local-only GPS status service: **`127.0.0.1:8766`**, systemd `ccny-shuttle-status.service`, dedicated unprivileged `ccnyshuttle` user
- Local GPS prototype database: `/var/lib/ccny-shuttle/gps.sqlite3`
- OmniRoute: **`127.0.0.1:23128`**, remains separate under `api.syndrid.com`

No real GPS feed is running. The read-only status API should return `sourceState: no_data` and `transportState: never_connected` until a permitted CCNY shuttle GPS source is configured and verified.

## Request paths

- `/`: web interface, no separate frontend backend port
- `/alpha-v3.css`: current versioned stylesheet
- `/app.js`: browser app
- `/api/v1/vehicles`: Nginx proxy to `http://127.0.0.1:8766/v1/vehicles`
- `/api/health`: Nginx proxy to `http://127.0.0.1:8766/health`
- All other `/api/` routes are 404.

**Never route shuttle traffic to port 23128.** Public HTTPS port 443 is shared by Nginx virtual hosts and is not a collision between the app backends.

## Health checks

```sh
sudo nginx -t
systemctl is-active ccny-shuttle-status.service
ss -ltnp | grep -E ':(8766|23128) '
curl -fsS https://shuttle.syndrid.com/api/health
curl -fsS https://shuttle.syndrid.com/api/v1/vehicles
curl -fsS -o /dev/null -w '%{http_code}\n' https://shuttle.syndrid.com/
curl -fsS -o /dev/null -w '%{http_code}\n' https://api.syndrid.com/
```

The correct GPS API must report the *source observation time*, not just the latest successful HTTP poll. The absence of source data is not a functioning GPS feed.

## Change management

1. Run `node --test apps/web/tests/*.test.mjs` and `python3 -m unittest discover -s services/gps-collector/tests -v`.
2. Review the PR; never add credentials to GitHub.
3. Backup site files before modifying `/var/www/shuttle.syndrid.com`.
4. Deploy only the shuttle web root or dedicated shuttle service. Do not restart unrelated sites.
5. Nginx static-only updates need no reload; routing changes need `sudo nginx -t` **before** `sudo systemctl reload nginx`.
6. Cloudflare caches static assets; publish future CSS/JS changes under **new versioned URLs** (and update HTML and service-worker cache version), or users can keep an old cached stylesheet for hours.
7. Validate HTTPS, GPS `no_data` state, JS/CSS loading, and that OmniRoute still responds independently.
8. If a deployment fails, restore only the previous shuttle web files or dedicated Nginx shuttle config. Do not change the existing OmniRoute vhost.

## Notes

- `/api/v1/vehicles` intentionally uses GET, not HEAD, because the prototype Python HTTP handler exposes only GET.
- The backend is **read-only and loopback-only**. Collection is not configured, and no data is scraped from student websites.
- Stop pins are *approximate geographic references* and not confirmed boarding coordinates.
- Live ETA and station optimization remain disabled until data access and prediction accuracy are established.

## Compact one-page web release

The public homepage now loads `/compact-v1.css` and `/compact-v1.js`, which imports `/compact-core.mjs`. The service worker cache is `ccny-smart-shuttle-compact-v1`. This supersedes the prior `alpha-v3.css`/legacy `app.js` frontend, which can remain on disk temporarily for rollback but is no longer referenced by the homepage.

The release has **no change** to Nginx, public TLS, the GPS API path `/api/v1/vehicles`, the local shuttle backend port `8766`, or OmniRoute's separate port `23128`. Revert just `/var/www/shuttle.syndrid.com/index.html` and the prior service worker if rollback is necessary.

The absence of live Samsara GPS data is intentional and displayed as unavailable, not converted into fabricated arrival times.

## Backups and restore

Run these Bash commands from the reviewed checkout on the VPS. Derive the existing service account from the data directory and transfer ownership of the private manual snapshots too. The timer runs at 04:30 New York time and catches up after downtime. Each database is consistent independently. The newest 14 UTC stamps per file type remain in `/var/backups/ccny-shuttle`.

```bash
b=/var/backups/ccny-shuttle
owner=$(stat -c '%U:%G' /var/lib/ccny-shuttle)
sudo install -d -m 0700 "$b"
sudo chown -R "$owner" "$b"
sudo find "$b" -type f -exec chmod 0600 {} +
sudo install -D -m 0644 infra/backup/snapshot.py /opt/ccny-shuttle/backup/snapshot.py
sudo install -m 0644 infra/systemd/ccny-shuttle-backup.{service,timer} /etc/systemd/system/
sudo systemd-analyze verify /etc/systemd/system/ccny-shuttle-backup.{service,timer}
sudo systemctl daemon-reload
sudo systemctl start ccny-shuttle-backup.service
sudo systemctl enable --now ccny-shuttle-backup.timer
systemctl list-timers ccny-shuttle-backup.timer
```

On the Mac, use an existing SSH account with a previously verified host key. If the SSH account differs from the service account and has passwordless sudo, set `REMOTE_SUDO=1`. Otherwise the account needs direct read access to the private snapshots. Keep the directory private. If that access is unavailable, arrange it before enabling the job. Fill in the placeholders in the editor. The first pull must succeed before loading launchd. It checks server SHA-256 hashes, keeps 30 stamps under `~/CCNY Shuttle Backups/<STAMP>/`, and logs to `pull.log` there in the parent directory. The job runs at 06:30 Mac local time or on wake.

```bash
mkdir -p "$HOME/.config" "$HOME/Library/LaunchAgents"
cfg="$HOME/.config/ccny-shuttle-backup.env"
install -m 600 infra/backup/ccny-shuttle-backup.env.example "$cfg"
vi "$cfg"
install -m 700 infra/backup/pull_backups.sh "$HOME/.config/pull_backups.sh"
bash "$HOME/.config/pull_backups.sh" && tail "$HOME/CCNY Shuttle Backups/pull.log"
plist="$HOME/Library/LaunchAgents/com.ccnyshuttle.backup-pull.plist"
sed "s|__HOME__|$HOME|g" infra/backup/com.ccnyshuttle.backup-pull.plist.example > "$plist"
plutil -lint "$plist" && launchctl bootstrap "gui/$(id -u)" "$plist"
```

To restore, choose a UTC stamp such as `YYYYMMDDTHHMMZ`. For an off-site copy, transfer it privately to the VPS and compare Mac `shasum -a 256` with VPS `sha256sum` first. In a privileged Bash shell run the following for `gps` or `eta-shadow`. Record which services were active and restart only those. Keep the old database and its matching WAL together for rollback. On failure leave writers stopped until the database is verified or rolled back.

```bash
set -euo pipefail
read -rp 'UTC stamp? ' stamp
name=gps
cd /var/lib/ccny-shuttle
db="$name.sqlite3"
archive="/var/backups/ccny-shuttle/$name-$stamp.sqlite3.gz"
stage=$(mktemp -d .restore.XXXXXXXX)
gzip -dc "$archive" > "$stage/new"
test "$(sqlite3 "$stage/new" 'PRAGMA integrity_check')" = ok
chown --reference="$db" "$stage/new"
chmod 0600 "$stage/new"
active=()
for unit in ccny-shuttle-{collector,public-relay,eta-shadow,status}.service ccny-shuttle-backup.timer; do
    if systemctl is-active --quiet "$unit"; then active+=("$unit"); fi
done
systemctl stop ccny-shuttle-backup.timer ccny-shuttle-backup.service
systemctl stop ccny-shuttle-{collector,public-relay,eta-shadow,status}.service
for file in "$db" "$db-wal" "$db-shm" "$db-journal"; do
    if test -e "$file"; then mv "$file" "$stage/"; fi
done
mv "$stage/new" "$db"
if (( ${#active[@]} )); then systemctl start "${active[@]}"; fi
```

If needed, restore `eta-evaluation-<STAMP>.json` as `eta-evaluation.json` with the same service ownership and mode 0600 while the shadow worker is stopped.
