# Running Course Sniper 24/7 in the cloud

On your own computer, Course Sniper stops when you close the window or the computer sleeps. A small cloud server keeps checking all the time.

## Option A — Fly.io (recommended, about $2.50/month)
Fly.io runs the app on one tiny server near the East Coast. At Fly's 2026 prices, the smallest always-on machine (shared-cpu-1x, 256 MB) is $2.19/month, and the 1 GB disk that stores your watch list is $0.15/month. Check fly.io/pricing for current prices.

**What you do (needs your account and payment):**
1. Create an account at **fly.io** and add a payment card under *Billing*.

**What gets run for you (or you can type it yourself):**
```bash
# 1. Install the Fly command-line tool
#    Mac:      curl -L https://fly.io/install.sh | sh
#    Windows:  powershell -Command "iwr https://fly.io/install.ps1 -useb | iex"
fly auth login                       # opens your browser; sign in there
# 2. From the Course Sniper folder:
fly launch --copy-config --no-deploy --name ru-sniper-<something-unique>
fly volumes create sniper_data --size 1 --region iad --yes
fly secrets set DASHBOARD_PASSWORD='choose-a-password'
#    plus whichever alerts you use, e.g.:
fly secrets set DISCORD_WEBHOOK_URL='https://discord.com/api/webhooks/...'
fly secrets set TELEGRAM_BOT_TOKEN='...' TELEGRAM_CHAT_ID='...'
fly deploy
fly open                             # opens https://ru-sniper-<something>.fly.dev
```
When the browser asks for a login, type any username and the `DASHBOARD_PASSWORD` you chose.

**Important:** `fly.toml` sets `auto_stop_machines = "off"` and `min_machines_running = 1`. Keep those settings. Without them, Fly puts the server to sleep and monitoring stops.

Useful commands:
- `fly logs`: watch what it's doing
- `fly status`: is it running?
- `fly deploy`: update after changes
- `fly scale count 0`: pause it and stop most billing
- `fly scale count 1`: turn it back on

## Option B — any Linux server with Docker
This works on DigitalOcean, Hetzner, Oracle Cloud's free tier, or a Raspberry Pi.
```bash
git clone <your copy> ru-sniper && cd ru-sniper     # or upload the folder
cp .env.example .env && nano .env                    # set DASHBOARD_PASSWORD + alerts, HOST=0.0.0.0
docker compose up -d --build
```
The dashboard runs on port **8080**. Put it behind HTTPS (for example with Caddy) if the server is public.

## Option C — leave a home computer on
Run it locally as described in the README, and turn off sleep:
- **Mac:** System Settings → Battery/Energy → *Prevent automatic sleeping when the display is off*.
- **Windows:** Settings → System → Power → *Sleep: Never*.

## Cloud notes
- Desktop pop-ups don't exist on servers. Use Discord, Telegram, email or SMS instead (browser pop-ups still work in an open tab).
- Your watch list on the cloud server is separate from the one on your computer.
- Always set `DASHBOARD_PASSWORD` on a cloud server so nobody else can change your watch list.
