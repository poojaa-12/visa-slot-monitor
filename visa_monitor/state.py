"""State persistence and diff logic.

Tracks slot availability between pipeline runs and detects meaningful changes.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime
from pathlib import Path

from visa_monitor.models import (
    ChangeType,
    DateFilter,
    MonitorState,
    SlotAvailability,
    SlotDiff,
)

logger = logging.getLogger(__name__)


def load_state(path: str | Path) -> MonitorState:
    """Load previous state from JSON file. Returns empty state if not found."""
    path = Path(path)
    if not path.exists():
        logger.info("No previous state file found at %s, starting fresh", path)
        return MonitorState()
    try:
        data = json.loads(path.read_text())
        return MonitorState.model_validate(data)
    except Exception as e:
        logger.warning("Failed to load state from %s: %s. Starting fresh.", path, e)
        return MonitorState()


def save_state(state: MonitorState, path: str | Path) -> None:
    """Save current state to JSON file."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(state.model_dump_json(indent=2))
    logger.info("State saved to %s", path)


def filter_slots(
    slots: list[SlotAvailability],
    date_filter: DateFilter,
    visa_types: list[str] | None = None,
) -> list[SlotAvailability]:
    """Filter slots by date range and visa type.

    Slots outside the desired date window are silently dropped.
    """
    filtered = []
    for slot in slots:
        # Drop slots outside the date window
        if slot.earliest_date and not date_filter.includes(slot.earliest_date):
            logger.debug(
                "Filtered out slot: %s on %s (outside %s - %s)",
                slot.key,
                slot.earliest_date,
                date_filter.start_date,
                date_filter.end_date,
            )
            continue

        # Filter by visa type if specified
        if visa_types:
            if not any(vt.upper() in slot.visa_type.upper() for vt in visa_types):
                continue

        filtered.append(slot)

    logger.info(
        "Filtered %d -> %d slots (date: %s to %s, types: %s)",
        len(slots),
        len(filtered),
        date_filter.start_date,
        date_filter.end_date,
        visa_types,
    )
    return filtered


def compute_diffs(
    previous: MonitorState,
    current_slots: list[SlotAvailability],
) -> list[SlotDiff]:
    """Compare current scrape results against previous state to detect changes.

    Only returns "positive" changes that warrant notification:
    - NEW_SLOTS: Slots appeared where there were none before
    - EARLIER_DATE: An earlier appointment date became available
    - MORE_SLOTS: More slots became available
    - SLOTS_GONE: Previously available slots disappeared (informational)
    """
    diffs: list[SlotDiff] = []
    current_by_key: dict[str, SlotAvailability] = {}

    for slot in current_slots:
        key = slot.key
        # Keep the best (earliest date) for each key
        if key not in current_by_key or (
            slot.earliest_date
            and (
                current_by_key[key].earliest_date is None
                or slot.earliest_date < current_by_key[key].earliest_date
            )
        ):
            current_by_key[key] = slot

    # Check for new or improved slots
    for key, current in current_by_key.items():
        prev = previous.slots.get(key)

        if prev is None:
            # Brand new slot source/type combo
            if current.has_slots:
                diffs.append(
                    SlotDiff(
                        previous=None,
                        current=current,
                        change_type=ChangeType.NEW_SLOTS,
                    )
                )
        elif not prev.has_slots and current.has_slots:
            # Had no slots, now has slots
            diffs.append(
                SlotDiff(
                    previous=prev,
                    current=current,
                    change_type=ChangeType.NEW_SLOTS,
                )
            )
        elif prev.has_slots and current.has_slots:
            # Both had slots — check for improvements
            if (
                current.earliest_date
                and prev.earliest_date
                and current.earliest_date < prev.earliest_date
            ):
                diffs.append(
                    SlotDiff(
                        previous=prev,
                        current=current,
                        change_type=ChangeType.EARLIER_DATE,
                    )
                )
            elif current.slot_count > prev.slot_count:
                diffs.append(
                    SlotDiff(
                        previous=prev,
                        current=current,
                        change_type=ChangeType.MORE_SLOTS,
                    )
                )
        elif prev.has_slots and not current.has_slots:
            # Slots disappeared
            diffs.append(
                SlotDiff(
                    previous=prev,
                    current=current,
                    change_type=ChangeType.SLOTS_GONE,
                )
            )

    logger.info("Detected %d changes", len(diffs))
    return diffs


def build_new_state(current_slots: list[SlotAvailability]) -> MonitorState:
    """Build a new MonitorState from the current scrape results."""
    slots_dict: dict[str, SlotAvailability] = {}
    for slot in current_slots:
        key = slot.key
        if key not in slots_dict or (
            slot.earliest_date
            and (
                slots_dict[key].earliest_date is None
                or slot.earliest_date < slots_dict[key].earliest_date
            )
        ):
            slots_dict[key] = slot

    return MonitorState(slots=slots_dict, last_run=datetime.utcnow())
