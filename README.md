# Visa Slot Monitor

Automated pipeline that monitors US visa B1/B2 appointment slot availability in Hyderabad from crowdsourced websites and sends you email alerts when slots open up.

**Sources monitored:**
- [CheckVisaSlots.com](https://checkvisaslots.com) — live crowdsourced data, updated every 2 minutes
- [VisaGrader.com](https://visagrader.com) — tracks biometrics, interview, and dropbox slots by location

**How it works:**

```
Every 10 min (GitHub Actions cron)
  → Scrape crowdsourced sites (Playwright headless browser)
  → Filter by date range (e.g., Feb-Aug 2026 only)
  → Compare against last known state
  → Email alert if new/better slots found (Resend API)
  → Save state for next run
```

## Quick Start

### 1. Fork this repo

Click "Fork" on GitHub to create your own copy.

### 2. Get a free Resend API key

1. Go to [resend.com](https://resend.com) and sign up (free)
2. Create an API key from the dashboard
3. Note: Free tier gives you 100 emails/day — more than enough

### 3. Configure GitHub Secrets

Go to your forked repo → **Settings** → **Secrets and variables** → **Actions**

Add these **secrets** (required):

| Secret | Description |
|--------|-------------|
| `RESEND_API_KEY` | Your Resend API key (starts with `re_`) |
| `NOTIFY_EMAIL` | Your email address (comma-separated for multiple) |

Add these **variables** (optional, have sensible defaults):

| Variable | Default | Description |
|----------|---------|-------------|
| `SLOT_DATE_START` | `2026-02-01` | Only alert for slots after this date |
| `SLOT_DATE_END` | `2026-08-31` | Only alert for slots before this date |
| `VISA_TYPES` | `B1/B2` | Visa types to monitor |
| `LOCATIONS` | `Hyderabad` | Cities to monitor |
| `NUM_PEOPLE` | `2` | Shown in alert emails as a reminder |

### 4. Enable the workflow

Go to **Actions** tab → click "I understand my workflows, go ahead and enable them"

The pipeline will now run every 10 minutes automatically. You can also trigger it manually from the Actions tab.

## Run Locally

```bash
# Clone and install
git clone https://github.com/YOUR_USERNAME/visa-slot-monitor.git
cd visa-slot-monitor
pip install .
playwright install chromium

# Configure
cp .env.example .env
# Edit .env with your Resend API key and email

# Run once
python -m visa_monitor
```

## How the Date Filter Works

You told us you already know about October slots. The date filter prevents alerts for slots outside your window:

- `SLOT_DATE_START=2026-02-01` and `SLOT_DATE_END=2026-08-31`
- If a scraper finds a slot for October 2026 → silently ignored
- If a scraper finds a slot for March 2026 → you get an email alert

Change the window anytime by updating the GitHub Actions variables. No code changes needed.

## Architecture

```
visa_monitor/
├── __init__.py
├── __main__.py       # python -m visa_monitor entry point
├── config.py         # Settings from env vars / .env file
├── models.py         # Pydantic models (SlotAvailability, SlotDiff, etc.)
├── scraper.py        # Playwright scrapers for CheckVisaSlots + VisaGrader
├── state.py          # JSON state persistence + diff engine
├── notifier.py       # Resend email alerts with HTML template
└── runner.py         # Pipeline orchestrator
```

## Cost

**$0.** Everything runs on free tiers:
- GitHub Actions: free for public repos (2000 min/month for private)
- Resend: 100 emails/day free
- No servers, no databases, no paid APIs

## Limitations

- GitHub Actions cron can be delayed 5-15 minutes, so effective check interval is 10-25 minutes
- Data is crowdsourced — may lag behind the official portal by a few minutes
- Scrapers depend on the HTML structure of third-party sites, which may change
- This does NOT scrape the official US visa portal (no ToS risk)

## Troubleshooting

**No emails received?**
- Check Actions tab for pipeline logs
- Verify `RESEND_API_KEY` and `NOTIFY_EMAIL` secrets are set correctly
- Check spam/junk folder
- Resend's default sender (`onboarding@resend.dev`) may be filtered — add a custom domain in Resend for better deliverability

**Pipeline failing?**
- Check if the source websites changed their HTML structure
- Open an issue with the error logs

## License

MIT
