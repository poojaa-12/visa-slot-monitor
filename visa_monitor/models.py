"""Pydantic models for visa slot monitoring."""

from __future__ import annotations

from datetime import date, datetime
from enum import Enum

from pydantic import BaseModel, Field


class AppointmentType(str, Enum):
    BIOMETRICS = "biometrics"
    INTERVIEW = "interview"
    DROPBOX = "dropbox"
    UNKNOWN = "unknown"


class ChangeType(str, Enum):
    NEW_SLOTS = "new_slots"
    EARLIER_DATE = "earlier_date"
    MORE_SLOTS = "more_slots"
    SLOTS_GONE = "slots_gone"


class SlotAvailability(BaseModel):
    """A single slot availability observation from a crowdsourced source."""

    source: str  # e.g. "CheckVisaSlots", "VisaGrader"
    location: str  # e.g. "Hyderabad"
    visa_type: str  # e.g. "B1/B2"
    appointment_type: AppointmentType = AppointmentType.UNKNOWN
    earliest_date: date | None = None
    slot_count: int = 0
    scraped_at: datetime = Field(default_factory=datetime.utcnow)
    url: str = ""

    @property
    def key(self) -> str:
        """Unique key for deduplication and state comparison."""
        return f"{self.source}|{self.location}|{self.visa_type}|{self.appointment_type.value}"

    @property
    def has_slots(self) -> bool:
        return self.slot_count > 0 and self.earliest_date is not None


class SlotDiff(BaseModel):
    """Represents a change detected between two scrape cycles."""

    previous: SlotAvailability | None
    current: SlotAvailability
    change_type: ChangeType

    @property
    def summary(self) -> str:
        match self.change_type:
            case ChangeType.NEW_SLOTS:
                return (
                    f"NEW: {self.current.slot_count} slot(s) available "
                    f"from {self.current.earliest_date} "
                    f"({self.current.source} - {self.current.appointment_type.value})"
                )
            case ChangeType.EARLIER_DATE:
                assert self.previous is not None
                return (
                    f"EARLIER DATE: {self.previous.earliest_date} -> {self.current.earliest_date} "
                    f"({self.current.source} - {self.current.appointment_type.value})"
                )
            case ChangeType.MORE_SLOTS:
                assert self.previous is not None
                return (
                    f"MORE SLOTS: {self.previous.slot_count} -> {self.current.slot_count} "
                    f"({self.current.source} - {self.current.appointment_type.value})"
                )
            case ChangeType.SLOTS_GONE:
                return (
                    f"GONE: slots no longer available "
                    f"({self.current.source} - {self.current.appointment_type.value})"
                )


class DateFilter(BaseModel):
    """Filter to only alert for slots within a desired date window."""

    start_date: date = date(2026, 2, 1)
    end_date: date = date(2026, 8, 31)

    def includes(self, slot_date: date | None) -> bool:
        if slot_date is None:
            return False
        return self.start_date <= slot_date <= self.end_date


class MonitorState(BaseModel):
    """Persisted state between pipeline runs."""

    slots: dict[str, SlotAvailability] = Field(default_factory=dict)
    last_run: datetime | None = None
