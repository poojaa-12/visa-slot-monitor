"""Main pipeline runner: scrape -> filter -> diff -> notify."""

from __future__ import annotations

import asyncio
import logging
import sys

from visa_monitor.config import Settings
from visa_monitor.models import DateFilter
from visa_monitor.notifier import send_alert
from visa_monitor.scraper import scrape_all
from visa_monitor.state import (
    build_new_state,
    compute_diffs,
    filter_slots,
    load_state,
    save_state,
)

logger = logging.getLogger(__name__)


async def run_pipeline(settings: Settings) -> None:
    """Execute one full cycle of the monitoring pipeline.

    Steps:
        1. Load previous state from disk
        2. Scrape all sources for current slot availability
        3. Filter by date range and visa type
        4. Compute diffs against previous state
        5. Send email alert if positive changes detected
        6. Save new state to disk
    """
    logger.info("=" * 60)
    logger.info("Starting visa slot monitor pipeline")
    logger.info(
        "Config: locations=%s, visa_types=%s, dates=%s to %s",
        settings.location_list,
        settings.visa_type_list,
        settings.slot_date_start,
        settings.slot_date_end,
    )
    logger.info("=" * 60)

    # 1. Load previous state
    prev_state = load_state(settings.state_file)
    if prev_state.last_run:
        logger.info("Previous run: %s", prev_state.last_run)
    else:
        logger.info("First run — no previous state")

    # 2. Scrape all sources
    logger.info("Step 1/4: Scraping sources...")
    all_slots = await scrape_all(target_locations=settings.location_list)

    if not all_slots:
        logger.warning("No slots found from any source. Possible scraping issue.")
        # Still save state so we can track "slots gone" on next run
        save_state(build_new_state([]), settings.state_file)
        return

    # 3. Filter by date range and visa type
    logger.info("Step 2/4: Filtering slots...")
    date_filter = DateFilter(
        start_date=settings.slot_date_start,
        end_date=settings.slot_date_end,
    )
    filtered = filter_slots(all_slots, date_filter, settings.visa_type_list)

    # 4. Compute diffs
    logger.info("Step 3/4: Computing diffs...")
    diffs = compute_diffs(prev_state, filtered)

    if diffs:
        logger.info("Changes detected:")
        for diff in diffs:
            logger.info("  %s", diff.summary)
    else:
        logger.info("No changes detected since last run")

    # 5. Send notification if there are meaningful changes
    logger.info("Step 4/4: Sending notifications...")
    if diffs:
        sent = send_alert(
            diffs,
            api_key=settings.resend_api_key,
            from_email=settings.from_email,
            to_emails=settings.email_recipients,
            date_start=settings.slot_date_start,
            date_end=settings.slot_date_end,
            num_people=settings.num_people,
        )
        if sent:
            logger.info("Alert email sent to %s", settings.email_recipients)
        else:
            logger.warning("Alert email was NOT sent (check logs above)")
    else:
        logger.info("No alert needed — no changes")

    # 6. Save new state
    new_state = build_new_state(filtered)
    save_state(new_state, settings.state_file)

    logger.info("Pipeline complete")


def main() -> None:
    """Entry point for the pipeline."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    try:
        settings = Settings()
    except Exception as e:
        logger.error("Failed to load settings: %s", e)
        logger.error("Make sure you have a .env file or environment variables set.")
        logger.error("See .env.example for required variables.")
        sys.exit(1)

    if not settings.resend_api_key:
        logger.warning("RESEND_API_KEY not set — emails will be skipped")
    if not settings.notify_email:
        logger.warning("NOTIFY_EMAIL not set — emails will be skipped")

    asyncio.run(run_pipeline(settings))


if __name__ == "__main__":
    main()
