# Deploy PaidDrive to the Tencent CVM

Every server command is `scripts/deploy.sh <command>`, run from `/opt/paiddrive`
over SSH. The script only touches PaidDrive's own paths, validates nginx before
every reload, and never restarts nginx or Docker, so the other sites on this box
(`dolphincoder.cn`, `132855.cn`, `soccer.dolphincoder.cn`) keep running throughout.

The long runbook, [`TENCENT_CVM_DEPLOYMENT.md`](TENCENT_CVM_DEPLOYMENT.md), explains
the reasoning behind each step and covers restore, troubleshooting and manual
rollback. You don't need it for a normal deploy.

| What | Value |
|------|-------|
| Server | `119.45.126.188` (TencentOS 3, nginx + certbot + Docker already installed) |
| Site | `https://drive.dolphincoder.cn` |
| App port | `127.0.0.1:8091`, loopback only; no Security Group change |
| Code | `/opt/paiddrive` (this repo) |
| Data | `/var/lib/paiddrive` (SQLite database, uploaded images, collection files) |

**Which section?** `https://drive.dolphincoder.cn` is already live, set up with the
long runbook, so follow **A**. Section **B** is only for building a new server
from nothing.

## A. Update the live server

About 15 minutes. The site stays up; buyers and orders are kept.

### A1. Add the new settings to `.env`

```bash
ssh YOUR_USER@119.45.126.188
cd /opt/paiddrive && vi .env
```

Add `ADMIN_PATH`, `ADMIN_USERNAME` and `ADMIN_PASSWORD` (see the table in B2).
If `ZPAY_PAY_TYPE` is anything other than `alipay`, change it to `alipay`.
`update` checks both before changing anything and stops with the reason.

### A2. Update the app

The first time, the script comes straight from git, because the checkout on the
server is older than the script:

```bash
git fetch origin main
PD_ROOT="$PWD" bash <(git show FETCH_HEAD:scripts/deploy.sh) update
```

It backs up, checks out the new `main`, builds, runs the tests, copies the
committed starting page into `/var/lib/paiddrive/content/pages`, and restarts.
If anything fails, it rolls back to the running version by itself. Orders and
the database are kept. From then on it's just `scripts/deploy.sh update`.

> **Visitors now see the starting page**, with "（占位符）" placeholder numbers
> and a placeholder WeChat contact. Do A4 straight after this step.

### A3. Install the new nginx file

The editor uploads images of up to 5 MB; the nginx file from the long runbook
rejects anything over 64 KB. Replace it:

```bash
scripts/deploy.sh https
```

The certificate already exists, so this only swaps
`/etc/nginx/conf.d/paiddrive.conf`, runs `nginx -t`, reloads, does a renewal dry
run and fetches `https://drive.dolphincoder.cn/health`. If `nginx -t` fails, the
previous file is put back and nothing is reloaded. Then check the other sites:

```bash
curl -I https://dolphincoder.cn/ https://132855.cn/ https://soccer.dolphincoder.cn/matches
```

It is also needed once after the release that **compresses** scripts and the list of
posts: without it everything works, only slower.

The same command is needed once after the release that adds **videos**: it raises
the upload limit to 200 MB on the video path only, and holds each playing video
to 1.3 Mbps so that two viewers fit in the server's 3 Mbps.

### A4. Replace the placeholders

Open `https://drive.dolphincoder.cn/<ADMIN_PATH>` and log in. Replace the
"（占位符）" numbers, enter the real price, WeChat ID and QR code, upload an
image to confirm uploads work, and 保存 (save).

### A5. Prove payment still works

The payment channel is now Alipay only, so check it end to end: follow
[step 5](#5-prove-payment-end-to-end) below.

> **The site is public:** while the price is `0.01`, anyone can buy at that price.
> Keep the window to a few minutes, then run `list-orders` and revoke any other
> `0.01` order the same way.

## B. Build a new server from nothing

Six steps (0–5), about 20 minutes.

### 0. Before you start (once)

1. **DNS** — Tencent DNSPod → zone `dolphincoder.cn` → add `drive` · `A` ·
   `119.45.126.188`. Keep every existing record.
2. **ZPay key** — the current key sits in plain text in soccer-match-analyzer's
   `zpay.txt`. Reset it in the ZPay dashboard, and update soccer's server config
   at the same time so soccer keeps working.

### 1. Get the code onto the server

```bash
ssh YOUR_USER@119.45.126.188
sudo install -d -m 0755 -o "$(id -un)" -g "$(id -gn)" /opt/paiddrive
git clone https://github.com/mjmonster/paid-drive.git /opt/paiddrive
cd /opt/paiddrive
```

### 2. Fill in `.env`

```bash
cp .env.example .env && chmod 600 .env && vi .env
```

Set these. Leave everything else as it is.

| Setting | Value |
|---------|-------|
| `APP_MODE` | `live` |
| `APP_URL` | `https://drive.dolphincoder.cn` |
| `ZPAY_BASE_URL` | `https://zpayz.cn` |
| `ZPAY_PID`, `ZPAY_KEY` | merchant ID and the **new** key (note the name `ZPAY_KEY`) |
| `MAIL_MODE` | `disabled` (buyers who switch devices recover through WeChat support) |
| `ADMIN_PATH`, `ADMIN_USERNAME`, `ADMIN_PASSWORD` | your editor login, created at startup; the path is 8–64 letters/digits/`-`/`_`, the password 12+ characters |

`ZPAY_PAY_TYPE` defaults to `alipay`. `FORWARDED_ALLOW_IPS` is filled in by
`install`. This file is the only place these secrets live: never commit it.

### 3. Install and start (still private)

```bash
scripts/deploy.sh check      # read-only: port, nginx -t, Docker, SELinux, DNS
scripts/deploy.sh install    # settings, folders, build, tests, start on 127.0.0.1:8091
```

The site isn't public yet. The page you committed in `content/pages/` is loaded
on this first start.

### 4. Go public over HTTPS

```bash
scripts/deploy.sh https
```

This adds one file, `/etc/nginx/conf.d/paiddrive.conf`, gets the Let's Encrypt
certificate (certbot asks for an email the first time), switches it to HTTPS,
adds a renewal hook and does a renewal dry run. It ends by fetching
`https://drive.dolphincoder.cn/health`. If `nginx -t` fails at any point, the
previous file is put back and nothing is reloaded.

Check the other sites still answer:

```bash
curl -I https://dolphincoder.cn/ https://132855.cn/ https://soccer.dolphincoder.cn/matches
```

### 5. Prove payment end to end

1. Open `https://drive.dolphincoder.cn/<ADMIN_PATH>`, log in, click the price and
   set it to `0.01`, then 保存 (save).
2. On the server, watch: `sudo docker compose logs -f paid-drive | grep -E "zpay/notify|refresh"`
3. On your phone, open `https://drive.dolphincoder.cn/c/slow-days`, tap 付门槛 and
   pay with Alipay.
4. All four must hold:
   - The log shows `GET /api/payments/zpay/notify?...` with **200**. This proves
     ZPay can reach the server; the page may unlock earlier via the status check.
   - `sudo docker compose exec paid-drive python -m app.admin list-orders --limit 5`
     shows the order as `paid`.
   - The ZPay dashboard shows the same order number and `0.01`.
   - The locked post and the contact card unlock, the ZIP downloads, and a
     different browser still gets 403 on the paid images.
5. Clean up: refund the 0.01 in the ZPay dashboard **first**, then
   `sudo docker compose exec paid-drive python -m app.admin revoke --reference <order number>`.
   Set the price back, replace the "（占位符）" placeholder numbers, and enter
   the real WeChat ID and QR in the editor.

If the payment succeeds but no notify line appears, check the ZPay dashboard for
an IP allowlist or a single fixed callback address. The notify URL is
`https://drive.dolphincoder.cn/api/payments/zpay/notify`.

## Day to day

```bash
scripts/deploy.sh update    # backup → pull main → build → test → restart; rolls back by itself on failure.
                            # Already current? It still restarts, so .env edits take effect.
scripts/deploy.sh backup    # archive in /var/lib/paiddrive/data/backups/; copy it off the server
scripts/deploy.sh backup-videos  # uploaded videos, kept out of the archives above; same folder
scripts/deploy.sh status    # container, health, recent log lines, latest orders
```

`update` never touches the database or the page the admin edited.

**A buyer paid but the page is stuck on 正在等待付款确认?** Ask for the order
number, then read its payment trail. It keeps every ZPay callback and status check
for that order, with the reason each one was rejected, and survives log rotation:

```bash
sudo docker compose exec paid-drive python -m app.admin payment-log --reference <order number>
sudo docker compose logs paid-drive | grep "payments .*<order number>"   # the same lines, live
```

| Line | Meaning |
|---|---|
| no `notify` lines at all | ZPay never reached the server: check the ZPay dashboard's callback status |
| `notify rejected reason=amount_mismatch paid=… expected=…` | the buyer paid a different amount from the order, e.g. the price changed mid-checkout |
| `notify rejected reason=bad_signature` | `ZPAY_KEY` in `.env` does not match the ZPay dashboard, or the callback is forged |
| `notify rejected reason=trade_conflict` | that ZPay trade number already paid for another order |
| `check failed reason=unreachable` / `gateway_error` | the 刷新状态 button could not ask ZPay: network, or ZPay returned an error |
| `check pending reason=unpaid` | ZPay itself says the order is not paid yet |
| `check rejected reason=other_merchant` | `ZPAY_PID` does not match the merchant that took the payment |
| `notify accepted` / `check accepted` | settled; the buyer's page unlocks on its next refresh |

Callbacks that name no real order (forged or mistyped) appear only in `docker compose logs`, never in the database.

**Videos** live in `/var/lib/paiddrive/data/videos` (about 4 MB per 30 seconds).
To restore, unpack a `backup-videos` archive in `/var/lib/paiddrive/data/` and
`chown -R 10001:10001` the folder, together with a database backup at least as new.
A tile that says 转换失败 has a 重试 button; the reason is in
`sudo docker compose logs paid-drive | grep "could not be converted"`.
If viewers report buffering, the line is full: raise the bandwidth in the Tencent
console, or move the videos to object storage (only `app/videos.py` and the
`/video/` routes know where they are).

**Changed `.env`** (`APP_MODE`, the admin password, ZPay settings)? Run
`scripts/deploy.sh update`. The app reads `.env` only when it starts, and `update`
always restarts it, then confirm the mode: `curl -s http://127.0.0.1:8091/health`.
