"""Scrapers for crowdsourced visa slot availability sites.

Both CheckVisaSlots and VisaGrader render data client-side with JavaScript,
so we use Playwright (headless Chromium) to load pages and extract slot data.
"""

from __future__ import annotations

import logging
import re
from datetime import date, datetime

from bs4 import BeautifulSoup
from playwright.async_api import async_playwright, Page, TimeoutError as PlaywrightTimeout

from visa_monitor.models import AppointmentType, SlotAvailability

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------

_DATE_PATTERNS = [
    r"\d{4}-\d{2}-\d{2}",           # 2026-04-15
    r"\d{4}\s+\w{3}\s+\d{2}",       # 2026 Apr 15
    r"\d{2}-\w{3}-\d{4}",           # 15-Apr-2026
    r"\w{3}\s+\d{1,2},?\s+\d{4}",   # Apr 15, 2026
    r"\d{1,2}/\d{1,2}/\d{4}",       # 4/15/2026
]

_DATE_FORMATS = [
    "%Y-%m-%d",
    "%Y %b %d",
    "%d-%b-%Y",
    "%b %d, %Y",
    "%b %d %Y",
    "%m/%d/%Y",
]


def _parse_date(text: str) -> date | None:
    """Try multiple date formats to parse a date string."""
    text = text.strip()
    if not text or text.upper() in ("N/A", "NA", "NONE", "-", ""):
        return None
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    # Try to extract a date from a longer string
    for pattern in _DATE_PATTERNS:
        match = re.search(pattern, text)
        if match:
            return _parse_date(match.group())
    logger.warning("Could not parse date: %r", text)
    return None


def _parse_int(text: str) -> int:
    """Extract integer from text like '41 slots' or just '41'."""
    text = text.strip()
    if not text or text.upper() in ("N/A", "NA", "NONE", "-", ""):
        return 0
    match = re.search(r"\d+", text.replace(",", ""))
    return int(match.group()) if match else 0


def _normalize_location(text: str) -> str:
    """Normalize location names for consistent matching."""
    text = text.upper().strip()
    # Map common variations
    if "HYDERABAD" in text:
        return "Hyderabad"
    if "MUMBAI" in text:
        return "Mumbai"
    if "DELHI" in text:
        return "New Delhi"
    if "CHENNAI" in text:
        return "Chennai"
    if "KOLKATA" in text:
        return "Kolkata"
    return text.title()


def _detect_appointment_type(text: str) -> AppointmentType:
    """Detect appointment type from text context."""
    text = text.upper()
    if "BIOMETRIC" in text or "VAC" in text or "OFC" in text:
        return AppointmentType.BIOMETRICS
    if "INTERVIEW" in text or "CONSULAR" in text:
        return AppointmentType.INTERVIEW
    if "DROPBOX" in text or "DROP" in text:
        return AppointmentType.DROPBOX
    return AppointmentType.UNKNOWN


# ---------------------------------------------------------------------------
# CheckVisaSlots.com scraper
# ---------------------------------------------------------------------------

CHECKVISASLOTS_URL = "https://checkvisaslots.com/latest-us-visa-availability"


async def _scrape_checkvisaslots_page(page: Page, target_locations: list[str]) -> list[SlotAvailability]:
    """Scrape the CheckVisaSlots live availability page."""
    results: list[SlotAvailability] = []

    try:
        await page.goto(CHECKVISASLOTS_URL, wait_until="networkidle", timeout=30_000)
        # Wait for tables to render (they load via JavaScript)
        await page.wait_for_selector("table", timeout=15_000)
    except PlaywrightTimeout:
        logger.warning("CheckVisaSlots page timed out, trying to parse whatever loaded")
    except Exception as e:
        logger.error("Failed to load CheckVisaSlots: %s", e)
        return results

    html = await page.content()
    soup = BeautifulSoup(html, "html.parser")

    # The page organizes data in tables. Each table has rows with:
    # Location | Visa Type | Updated | Earliest Date | Slots
    for table in soup.find_all("table"):
        rows = table.find_all("tr")
        if not rows:
            continue

        # Try to detect header row to understand column positions
        header = rows[0]
        header_cells = [th.get_text(strip=True).lower() for th in header.find_all(["th", "td"])]

        # Find column indices
        loc_idx = next((i for i, h in enumerate(header_cells) if "location" in h or "city" in h), 0)
        visa_idx = next((i for i, h in enumerate(header_cells) if "visa" in h or "type" in h), 1)
        date_idx = next((i for i, h in enumerate(header_cells) if "earliest" in h or "date" in h), -2)
        slots_idx = next((i for i, h in enumerate(header_cells) if "slot" in h or "count" in h), -1)

        for row in rows[1:]:
            cells = row.find_all(["td", "th"])
            if len(cells) < 3:
                continue

            cell_texts = [c.get_text(strip=True) for c in cells]
            location_text = cell_texts[loc_idx] if loc_idx < len(cell_texts) else ""
            location = _normalize_location(location_text)

            # Filter to target locations
            if not any(tl.lower() in location.lower() for tl in target_locations):
                continue

            visa_type = cell_texts[visa_idx] if visa_idx < len(cell_texts) else ""
            earliest_text = cell_texts[date_idx] if abs(date_idx) <= len(cell_texts) else ""
            slots_text = cell_texts[slots_idx] if abs(slots_idx) <= len(cell_texts) else "0"

            appointment_type = _detect_appointment_type(location_text)

            results.append(
                SlotAvailability(
                    source="CheckVisaSlots",
                    location=location,
                    visa_type=visa_type.upper() if visa_type else "B1/B2",
                    appointment_type=appointment_type,
                    earliest_date=_parse_date(earliest_text),
                    slot_count=_parse_int(slots_text),
                    url=CHECKVISASLOTS_URL,
                )
            )

    logger.info("CheckVisaSlots: found %d matching slots", len(results))
    return results


# ---------------------------------------------------------------------------
# VisaGrader.com scraper
# ---------------------------------------------------------------------------

VISAGRADER_URL_TEMPLATE = (
    "https://visagrader.com/us-visa-time-slots-availability"
    "/india-ind/hyderabad-P85/b1b2-visa-B1"
)


async def _scrape_visagrader_page(page: Page, target_locations: list[str]) -> list[SlotAvailability]:
    """Scrape the VisaGrader B1/B2 Hyderabad slot availability page."""
    results: list[SlotAvailability] = []
    url = VISAGRADER_URL_TEMPLATE

    try:
        await page.goto(url, wait_until="networkidle", timeout=30_000)
        # Wait for dynamic content
        await page.wait_for_selector("table, .slot-data, .appointment-data", timeout=15_000)
    except PlaywrightTimeout:
        logger.warning("VisaGrader page timed out, trying to parse whatever loaded")
    except Exception as e:
        logger.error("Failed to load VisaGrader: %s", e)
        return results

    html = await page.content()
    soup = BeautifulSoup(html, "html.parser")

    # VisaGrader organizes data in sections: Dropbox, Interview, Biometrics
    # Each section may have a table or card with date and slot info
    # Look for sections/headings that indicate appointment type
    current_appt_type = AppointmentType.UNKNOWN

    for element in soup.find_all(["h2", "h3", "h4", "table", "div"]):
        tag_name = element.name

        # Track which section we're in based on headings
        if tag_name in ("h2", "h3", "h4"):
            heading_text = element.get_text(strip=True)
            current_appt_type = _detect_appointment_type(heading_text)
            continue

        # Parse tables for slot data
        if tag_name == "table":
            for row in element.find_all("tr")[1:]:  # Skip header row
                cells = row.find_all(["td", "th"])
                if len(cells) < 2:
                    continue

                cell_texts = [c.get_text(strip=True) for c in cells]

                # Try to find date and count in the cells
                slot_date = None
                slot_count = 0
                location = "Hyderabad"

                for text in cell_texts:
                    if not slot_date:
                        parsed = _parse_date(text)
                        if parsed:
                            slot_date = parsed
                            continue
                    loc = _normalize_location(text)
                    if any(tl.lower() in loc.lower() for tl in target_locations):
                        location = loc
                    if re.match(r"^\d+$", text.strip()):
                        slot_count = int(text.strip())

                if slot_date or slot_count > 0:
                    results.append(
                        SlotAvailability(
                            source="VisaGrader",
                            location=location,
                            visa_type="B1/B2",
                            appointment_type=current_appt_type,
                            earliest_date=slot_date,
                            slot_count=max(slot_count, 1) if slot_date else slot_count,
                            url=url,
                        )
                    )

        # Also check for card/div based layouts
        if tag_name == "div" and element.get("class"):
            classes = " ".join(element.get("class", []))
            if "slot" in classes or "appointment" in classes or "availability" in classes:
                text = element.get_text(" ", strip=True)
                slot_date = _parse_date(text)
                slot_count = _parse_int(text) if re.search(r"\d+\s*(slot|available)", text, re.I) else 0

                if slot_date or slot_count > 0:
                    results.append(
                        SlotAvailability(
                            source="VisaGrader",
                            location="Hyderabad",
                            visa_type="B1/B2",
                            appointment_type=current_appt_type,
                            earliest_date=slot_date,
                            slot_count=max(slot_count, 1) if slot_date else slot_count,
                            url=url,
                        )
                    )

    logger.info("VisaGrader: found %d matching slots", len(results))
    return results


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


async def scrape_all(target_locations: list[str] | None = None) -> list[SlotAvailability]:
    """Run all scrapers and return combined results.

    Args:
        target_locations: List of city names to filter for (default: ["Hyderabad"])

    Returns:
        Combined list of SlotAvailability from all sources.
    """
    if target_locations is None:
        target_locations = ["Hyderabad"]

    all_slots: list[SlotAvailability] = []

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        context = await browser.new_context(
            user_agent=(
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/122.0.0.0 Safari/537.36"
            )
        )

        try:
            # Run scrapers sequentially to be polite to the servers
            page = await context.new_page()

            logger.info("Scraping CheckVisaSlots...")
            try:
                cvs_slots = await _scrape_checkvisaslots_page(page, target_locations)
                all_slots.extend(cvs_slots)
            except Exception as e:
                logger.error("CheckVisaSlots scraper failed: %s", e)

            logger.info("Scraping VisaGrader...")
            try:
                vg_slots = await _scrape_visagrader_page(page, target_locations)
                all_slots.extend(vg_slots)
            except Exception as e:
                logger.error("VisaGrader scraper failed: %s", e)

        finally:
            await browser.close()

    logger.info("Total slots found across all sources: %d", len(all_slots))
    return all_slots
