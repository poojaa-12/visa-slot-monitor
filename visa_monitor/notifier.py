"""Email notification via Resend API."""

from __future__ import annotations

import logging
from datetime import date

import resend

from visa_monitor.models import ChangeType, SlotDiff

logger = logging.getLogger(__name__)

# US visa scheduling portal link
BOOKING_URL = "https://www.usvisascheduling.com"


def _build_html_body(
    diffs: list[SlotDiff],
    date_start: date,
    date_end: date,
    num_people: int,
) -> str:
    """Build a formatted HTML email body from the slot diffs."""

    # Separate positive changes from informational
    positive = [d for d in diffs if d.change_type != ChangeType.SLOTS_GONE]
    gone = [d for d in diffs if d.change_type == ChangeType.SLOTS_GONE]

    rows = ""
    for diff in positive:
        slot = diff.current
        badge_color = {
            ChangeType.NEW_SLOTS: "#22c55e",
            ChangeType.EARLIER_DATE: "#3b82f6",
            ChangeType.MORE_SLOTS: "#f59e0b",
        }.get(diff.change_type, "#6b7280")

        badge_label = {
            ChangeType.NEW_SLOTS: "NEW",
            ChangeType.EARLIER_DATE: "EARLIER",
            ChangeType.MORE_SLOTS: "MORE",
        }.get(diff.change_type, "CHANGE")

        prev_info = ""
        if diff.previous and diff.previous.has_slots:
            prev_info = f"(was: {diff.previous.earliest_date}, {diff.previous.slot_count} slots)"

        rows += f"""
        <tr>
            <td style="padding: 12px; border-bottom: 1px solid #e5e7eb;">
                <span style="background: {badge_color}; color: white; padding: 2px 8px;
                       border-radius: 4px; font-size: 12px; font-weight: bold;">{badge_label}</span>
            </td>
            <td style="padding: 12px; border-bottom: 1px solid #e5e7eb;">{slot.source}</td>
            <td style="padding: 12px; border-bottom: 1px solid #e5e7eb;">{slot.location}</td>
            <td style="padding: 12px; border-bottom: 1px solid #e5e7eb;">{slot.appointment_type.value.title()}</td>
            <td style="padding: 12px; border-bottom: 1px solid #e5e7eb;">
                <strong>{slot.earliest_date}</strong>
            </td>
            <td style="padding: 12px; border-bottom: 1px solid #e5e7eb;">
                <strong>{slot.slot_count}</strong> {prev_info}
            </td>
        </tr>
        """

    gone_section = ""
    if gone:
        gone_items = "".join(
            f"<li>{d.current.source} - {d.current.appointment_type.value.title()}</li>"
            for d in gone
        )
        gone_section = f"""
        <div style="margin-top: 20px; padding: 12px; background: #fef2f2; border-radius: 8px;">
            <strong style="color: #991b1b;">Slots no longer available:</strong>
            <ul style="margin: 8px 0 0 0;">{gone_items}</ul>
        </div>
        """

    return f"""
    <div style="font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
                max-width: 700px; margin: 0 auto;">

        <div style="background: #1e40af; color: white; padding: 20px; border-radius: 8px 8px 0 0;">
            <h1 style="margin: 0; font-size: 20px;">US Visa Slot Alert - Hyderabad</h1>
            <p style="margin: 4px 0 0 0; opacity: 0.9;">
                B1/B2 Biometric Appointments | Monitoring: {date_start} to {date_end}
            </p>
        </div>

        <div style="padding: 20px; background: white; border: 1px solid #e5e7eb;">

            <div style="background: #eff6ff; padding: 12px; border-radius: 8px; margin-bottom: 16px;">
                <strong>Booking for {num_people} people</strong> —
                Act fast, slots disappear within minutes!
            </div>

            <table style="width: 100%; border-collapse: collapse; font-size: 14px;">
                <thead>
                    <tr style="background: #f9fafb;">
                        <th style="padding: 10px; text-align: left;">Status</th>
                        <th style="padding: 10px; text-align: left;">Source</th>
                        <th style="padding: 10px; text-align: left;">Location</th>
                        <th style="padding: 10px; text-align: left;">Type</th>
                        <th style="padding: 10px; text-align: left;">Earliest Date</th>
                        <th style="padding: 10px; text-align: left;">Slots</th>
                    </tr>
                </thead>
                <tbody>
                    {rows}
                </tbody>
            </table>

            {gone_section}

            <div style="margin-top: 24px; text-align: center;">
                <a href="{BOOKING_URL}"
                   style="display: inline-block; background: #1e40af; color: white;
                          padding: 12px 32px; border-radius: 8px; text-decoration: none;
                          font-weight: bold; font-size: 16px;">
                    Book Now on USVisaScheduling.com
                </a>
            </div>

            <p style="margin-top: 16px; font-size: 12px; color: #6b7280; text-align: center;">
                Data is crowdsourced and may lag by a few minutes.
                Always verify on the official portal before booking.
            </p>
        </div>

        <div style="padding: 12px; text-align: center; font-size: 11px; color: #9ca3af;">
            Sent by <a href="https://github.com/your-username/visa-slot-monitor">visa-slot-monitor</a>
        </div>
    </div>
    """


def send_alert(
    diffs: list[SlotDiff],
    *,
    api_key: str,
    from_email: str,
    to_emails: list[str],
    date_start: date,
    date_end: date,
    num_people: int = 2,
) -> bool:
    """Send an email alert about slot changes.

    Returns True if email was sent successfully.
    """
    if not diffs:
        logger.info("No changes to notify about")
        return False

    if not api_key:
        logger.error("No Resend API key configured — skipping email")
        return False

    if not to_emails:
        logger.error("No recipient emails configured — skipping email")
        return False

    # Count positive changes for subject line
    positive = [d for d in diffs if d.change_type != ChangeType.SLOTS_GONE]
    total_new_slots = sum(d.current.slot_count for d in positive)

    if not positive:
        # Only "slots gone" changes — still send but with different subject
        subject = "US Visa Slot Update: Hyderabad B1/B2 — Slots no longer available"
    else:
        subject = f"US Visa Slot Alert: Hyderabad B1/B2 — {total_new_slots} slot(s) found!"

    html = _build_html_body(diffs, date_start, date_end, num_people)

    try:
        resend.api_key = api_key
        result = resend.Emails.send(
            {
                "from": from_email,
                "to": to_emails,
                "subject": subject,
                "html": html,
            }
        )
        logger.info("Email sent successfully: %s", result)
        return True
    except Exception as e:
        logger.error("Failed to send email: %s", e)
        return False
