#!/usr/bin/env bash
# PaidDrive deploy helper for the shared Tencent CVM. Run it from the checkout:
#
#   scripts/deploy.sh check     read-only pre-flight
#   scripts/deploy.sh install   first install: folders, build, tests, start (loopback only)
#   scripts/deploy.sh https     nginx site + certificate + renewal hook; opens the site
#   scripts/deploy.sh update    backup, pull main, build, test, restart; auto-rollback on failure
#                               (already current: restarts anyway, so .env edits apply)
#   scripts/deploy.sh backup    consistent SQLite + content archive (no videos)
#   scripts/deploy.sh backup-videos   the converted videos, as one archive
#   scripts/deploy.sh status    container, health, recent logs and orders
#
# A server installed before this script existed updates once with:
#   cd /opt/paiddrive && git fetch origin main
#   PD_ROOT="$PWD" bash <(git show FETCH_HEAD:scripts/deploy.sh) update
#
# Shared-box rules it keeps: it only ever writes PaidDrive's own paths
# (/opt/paiddrive, /var/lib/paiddrive, /etc/nginx/conf.d/paiddrive.conf, its ACME
# webroot and its certbot lineage/hook), runs `nginx -t` before every reload and
# restores the previous file on failure, never restarts nginx or Docker, and never
# serves demo mode publicly. See docs/DEPLOY.md.
set -euo pipefail

ROOT="${PD_ROOT:-$(cd "$(dirname "$0")/.." && pwd)}"
DATA="${PD_DATA:-/var/lib/paiddrive}"
SUDO="${SUDO-sudo}"
NGINX_CONF="${PD_NGINX_CONF:-/etc/nginx/conf.d/paiddrive.conf}"
ACME_ROOT="/var/www/paiddrive-acme"
STATE="${PD_STATE:-/var/backups/paiddrive}"
IMAGE="paiddrive:local"
cd "$ROOT"

say() { printf '\n==> %s\n' "$*"; }
die() { printf '\nSTOP: %s\n' "$*" >&2; exit 1; }

# .env is read as plain KEY=VALUE text, never sourced: secrets may contain '$'.
env_get() {
  [ -f .env ] || return 0
  sed -n "s/^$1=//p" .env | tail -n 1 | sed -e "s/^['\"]//" -e "s/['\"]\$//"
}
env_set() {
  if grep -q "^$1=" .env; then sed -i.bak "s#^$1=.*#$1=$2#" .env && rm -f .env.bak
  else printf '%s=%s\n' "$1" "$2" >> .env; fi
}
port() { local p; p="$(env_get PAIDDRIVE_PORT)"; echo "${p:-8091}"; }
domain() { local u; u="$(env_get APP_URL)"; u="${u#*://}"; u="${u%%/*}"; echo "${u%%:*}"; }
compose() { $SUDO docker compose "$@"; }
health() {
  local i
  for i in $(seq 60); do
    curl -fsS "http://127.0.0.1:$(port)/health" 2>/dev/null && { echo; return 0; }
    sleep 2
  done
  return 1
}
# Tests run in a throwaway container with no production mounts. They use several processes, and
# the low CPU share (the site has 1024) makes them give way whenever the live site needs the CPU.
run_tests() {
  $SUDO docker run --rm --cpu-shares 128 --network none --read-only --tmpfs /tmp:mode=1777 --entrypoint python \
    -v "$ROOT/tests:/app/tests:ro,Z" -v "$ROOT/deploy:/app/deploy:ro,Z" -v "$ROOT/.agents:/app/.agents:ro,Z" \
    "$IMAGE" tests/run_parallel.py
}
# Ownership for the container's UID 10001. Docker Desktop (a Mac rehearsal) maps it itself.
own() { $SUDO chown "$@" 2>/dev/null || [ "$(uname)" = Darwin ] || die "chown $* failed"; }

need_env() {
  [ -f .env ] || die "no .env yet: cp .env.example .env, fill it in (docs/DEPLOY.md step 2), then rerun."
  chmod 600 .env
}

cmd_check() {
  need_env
  local mode p d
  mode="$(env_get APP_MODE)"; p="$(port)"; d="$(domain)"
  say "Mode $mode, domain $d, loopback port $p"
  [ "$mode" = live ] || echo "note: APP_MODE=$mode. Only 'live' may be opened with 'https'."
  if command -v ss >/dev/null; then
    if $SUDO ss -lntH "sport = :$p" | grep -q . && [ -z "$(compose ps -q paid-drive 2>/dev/null)" ]; then
      die "port $p is used by something else. Pick a free PAIDDRIVE_PORT in .env."
    fi
  fi
  if command -v nginx >/dev/null; then $SUDO nginx -t || die "nginx -t fails BEFORE any PaidDrive change. Fix that first."; fi
  compose version
  compose config --quiet
  command -v getenforce >/dev/null && echo "SELinux: $(getenforce)"
  echo "DNS: $d -> $(python3 -c 'import socket,sys; print(socket.gethostbyname(sys.argv[1]))' "$d" 2>/dev/null || echo 'not resolving yet')"
  [ -z "$(git status --porcelain --untracked-files=no)" ] || echo "note: the checkout has local edits (git status)."
  say "Pre-flight OK"
}

cmd_install() {
  need_env
  [ ! -e "$DATA" ] || die "$DATA already exists: this server is installed. Use 'update'."
  check_settings
  say "Creating $DATA (data is private to the container's UID 10001)"
  $SUDO install -d -m 0750 -o "$(id -un)" -g "$(id -gn)" "$DATA"
  $SUDO install -d -m 0700 "$DATA/data" "$DATA/data/tmp"
  own -R 10001:10001 "$DATA/data"
  cp -R content "$DATA/content"
  own -R ":10001" "$DATA/content"
  find "$DATA/content" -type d -exec chmod 0750 {} +
  find "$DATA/content" -type f -exec chmod 0640 {} +
  if [ ! -e compose.override.yaml ]; then
    cat > compose.override.yaml <<YAML
services:
  paid-drive:
    image: $IMAGE
    environment:
      TMPDIR: /data/tmp
    volumes:
      - $DATA/data:/data:Z
      - $DATA/content:/app/content:ro,Z
YAML
    chmod 600 compose.override.yaml
  fi
  grep -qx '/compose.override.yaml' .git/info/exclude 2>/dev/null || printf '/compose.override.yaml\n' >> .git/info/exclude
  compose config --quiet
  say "Building and testing"
  compose build paid-drive
  run_tests
  say "Starting (loopback 127.0.0.1:$(port) only)"
  compose up -d --wait --wait-timeout 180 paid-drive
  health || { compose logs --tail=60 paid-drive; die "not healthy; see the log above."; }
  # nginx reaches the container through Docker's bridge gateway: trust exactly that.
  if [ "$(env_get FORWARDED_ALLOW_IPS)" = "127.0.0.1" ] || [ -z "$(env_get FORWARDED_ALLOW_IPS)" ]; then
    local gw
    gw="$($SUDO docker network inspect paid-drive_default --format '{{range .IPAM.Config}}{{.Gateway}}{{end}}' 2>/dev/null || true)"
    if [ -n "$gw" ]; then
      env_set FORWARDED_ALLOW_IPS "127.0.0.1,$gw"
      say "FORWARDED_ALLOW_IPS=127.0.0.1,$gw (Docker bridge gateway); restarting"
      compose up -d --force-recreate --wait --wait-timeout 180 paid-drive
      health || die "not healthy after setting FORWARDED_ALLOW_IPS"
    fi
  fi
  say "Installed. Next: scripts/deploy.sh https"
}

nginx_install() { # nginx_install <rendered file>: swap in, validate, reload; restore on failure
  local new="$1" saved=""
  $SUDO install -d -m 0700 "$STATE"
  if [ -e "$NGINX_CONF" ]; then
    grep -q "server_name $(domain);" "$NGINX_CONF" || die "$NGINX_CONF exists and is not PaidDrive's. Not touching it."
    saved="$STATE/paiddrive.conf.$(date -u +%Y%m%dT%H%M%SZ)"
    $SUDO cp -a "$NGINX_CONF" "$saved"
  fi
  $SUDO install -m 0644 "$new" "$NGINX_CONF"
  if ! $SUDO nginx -t; then
    if [ -n "$saved" ]; then $SUDO cp -a "$saved" "$NGINX_CONF"; else $SUDO rm -f "$NGINX_CONF"; fi
    die "nginx -t failed; PaidDrive's previous nginx file is restored and nothing was reloaded."
  fi
  $SUDO systemctl reload nginx
}
render() { # render <http|https> -> path of a new rendered file
  local dir; dir="$(mktemp -d)"
  python3 scripts/render_deploy_config.py --domain "$(domain)" --phase "$1" --port "$(port)" --output "$dir/paiddrive.conf" >/dev/null
  echo "$dir/paiddrive.conf"
}

cmd_https() {
  need_env
  [ "$(env_get APP_MODE)" = live ] || die "APP_MODE must be live. Demo mode can unlock anything and is never served publicly."
  case "$(env_get APP_URL)" in https://*) ;; *) die "APP_URL must start with https://";; esac
  health >/dev/null || die "the app is not healthy on 127.0.0.1:$(port). Run 'install' (or 'status')."
  local d cert
  d="$(domain)"; cert="/etc/letsencrypt/live/$d/fullchain.pem"
  if ! $SUDO test -f "$cert"; then
    say "Serving the ACME challenge on http://$d (everything else: 503 holding page)"
    $SUDO install -d -m 0755 "$ACME_ROOT/.well-known/acme-challenge"
    command -v restorecon >/dev/null && $SUDO restorecon -RF "$ACME_ROOT"
    nginx_install "$(render http)"
    say "Requesting the certificate (certbot asks for an email the first time)"
    $SUDO certbot certonly --webroot --webroot-path "$ACME_ROOT" --cert-name "$d" -d "$d"
  fi
  say "Switching $d to HTTPS"
  nginx_install "$(render https)"
  local hook=/etc/letsencrypt/renewal-hooks/deploy/paiddrive-reload-nginx.sh
  if ! $SUDO test -e "$hook"; then
    say "Adding a renewal hook that reloads nginx after this certificate renews"
    $SUDO install -d -m 0755 "$(dirname "$hook")"
    printf '#!/bin/sh\nset -eu\n[ "${RENEWED_LINEAGE:-}" = "/etc/letsencrypt/live/%s" ] || exit 0\n%s -t\n%s reload nginx\n' \
      "$d" "$(command -v nginx)" "$(command -v systemctl)" | $SUDO tee "$hook" >/dev/null
    $SUDO chmod 0750 "$hook"
  fi
  $SUDO certbot renew --cert-name "$d" --dry-run
  say "Checking from outside"
  curl -fsS "https://$d/health" && echo
  say "Live at https://$d. Now do the test payment in docs/DEPLOY.md step 5."
}

cmd_backup() {
  local stamp name
  stamp="$(date -u +%Y%m%dT%H%M%SZ)"; name="paiddrive-$stamp.tar.gz"
  compose exec -T paid-drive python scripts/backup.py --output "/data/backups/$name"
  echo "Backup: $DATA/data/backups/$name  (source $(git rev-parse --short HEAD))"
}

# Videos never change once converted, so they stay out of the archive made before every update.
cmd_backup_videos() {
  local name
  $SUDO test -d "$DATA/data/videos" || die "no videos uploaded yet."
  name="paiddrive-videos-$(date -u +%Y%m%dT%H%M%SZ).tar"
  $SUDO tar --exclude='*.part' --exclude='*.source' -cf "$DATA/data/backups/$name" -C "$DATA/data" videos
  $SUDO chmod 600 "$DATA/data/backups/$name"
  echo "Videos: $DATA/data/backups/$name  (copy it off the server, then delete it here: it takes as much disk as the videos)"
}

# Settings a release needs, checked before anything changes on the server.
check_settings() {
  local pay; pay="$(env_get ZPAY_PAY_TYPE)"
  if [ "$(env_get APP_MODE)" = live ] && [ -n "$pay" ] && [ "$pay" != alipay ]; then
    die "ZPAY_PAY_TYPE=$pay in .env: this release supports alipay only. Set ZPAY_PAY_TYPE=alipay (or delete the line) and rerun."
  fi
  if [ -n "$(env_get ADMIN_USERNAME)" ] && [ -z "$(env_get ADMIN_PATH)" ]; then
    die "ADMIN_USERNAME is set without ADMIN_PATH in .env."
  fi
  [ -n "$(env_get ADMIN_PATH)" ] || echo "note: no ADMIN_PATH in .env, so the page editor stays off (docs/DEPLOY.md step 2)."
}

# The container reads content from $DATA, not from the checkout: bring over committed
# starting pages. Collections and their images are never touched; nothing is deleted.
sync_pages() {
  [ -d content/pages ] || return 0
  mkdir -p "$DATA/content/pages"
  cp -R content/pages/. "$DATA/content/pages/"
  own -R ":10001" "$DATA/content/pages"
  find "$DATA/content/pages" -type d -exec chmod 0750 {} +
  find "$DATA/content/pages" -type f -exec chmod 0640 {} +
}

cmd_update() {
  need_env
  [ -e "$DATA" ] || die "not installed yet. Run 'install'."
  check_settings
  [ -z "$(git status --porcelain --untracked-files=no)" ] || die "the checkout has local edits; resolve them (git status), never discard blindly."
  # Edits hidden with skip-worktree / assume-unchanged pass the check above, then block the checkout.
  local hidden; hidden="$(git ls-files -v | sed -n 's/^[a-zS] //p')"
  [ -z "$hidden" ] || die "git was told to ignore local edits in: $hidden
See them:  git show HEAD:<file> | diff - <file>
Undo:      git update-index --no-skip-worktree --no-assume-unchanged <file> && git checkout -- <file>"
  say "Backup first"
  cmd_backup
  local old_sha old_image
  old_sha="$(git rev-parse HEAD)"
  old_image="$($SUDO docker inspect --format '{{.Image}}' "$(compose ps -q paid-drive)")"
  $SUDO docker image tag "$old_image" paiddrive:rollback
  git fetch --quiet origin main
  if [ "$(git rev-parse FETCH_HEAD)" = "$old_sha" ]; then
    # The container reads .env only when created: recreate it so edits (APP_MODE, admin) apply.
    say "Already at origin/main ($(git rev-parse --short HEAD)). Restarting to apply .env"
    compose up -d --no-build --force-recreate --wait --wait-timeout 180 paid-drive || die "restart failed; see: scripts/deploy.sh status"
    health || die "not healthy after restart; see: scripts/deploy.sh status"
    say "Running with .env (mode $(env_get APP_MODE))"
    return
  fi
  say "Updating $(git rev-parse --short HEAD) -> $(git rev-parse --short FETCH_HEAD)"
  git log --oneline "HEAD..FETCH_HEAD"
  git checkout --quiet --detach FETCH_HEAD
  rollback() {
    git checkout --quiet --detach "$old_sha"
    $SUDO docker image tag paiddrive:rollback "$IMAGE"
    compose up -d --no-build --force-recreate --wait --wait-timeout 180 paid-drive || true
    die "update failed at: $1. Rolled back to $(git rev-parse --short HEAD). The database was not touched."
  }
  compose build paid-drive || rollback "build"
  run_tests || rollback "tests"
  sync_pages
  compose up -d --no-build --force-recreate --wait --wait-timeout 180 paid-drive || rollback "start"
  health || rollback "health check"
  say "Updated to $(git rev-parse --short HEAD)"
}

cmd_status() {
  compose ps
  health || echo "NOT healthy"
  compose logs --tail=30 paid-drive
  compose exec -T paid-drive python -m app.admin list-orders --limit 5 || true
}

case "${1:-}" in
  check) cmd_check ;;
  install) cmd_install ;;
  https) cmd_https ;;
  update) cmd_update ;;
  backup) cmd_backup ;;
  backup-videos) cmd_backup_videos ;;
  status) cmd_status ;;
  *) sed -n '2,15p' "$0"; exit 2 ;;
esac
