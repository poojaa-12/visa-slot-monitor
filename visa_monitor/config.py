"""Configuration loaded from environment variables."""

from __future__ import annotations

from datetime import date

from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """All settings loaded from env vars or .env file."""

    # Required
    resend_api_key: str = ""
    notify_email: str = ""  # comma-separated for multiple recipients

    # Sender email (must be verified in Resend, or use their default)
    from_email: str = "onboarding@resend.dev"

    # Date range filter
    slot_date_start: date = date(2026, 2, 1)
    slot_date_end: date = date(2026, 8, 31)

    # What to monitor
    visa_types: str = "B1/B2"  # comma-separated
    locations: str = "Hyderabad"  # comma-separated

    # Display in alerts
    num_people: int = 2

    # State file path
    state_file: str = "state.json"

    # Scraper settings
    scrape_timeout_ms: int = 30_000  # 30 seconds per page

    model_config = {"env_file": ".env", "env_file_encoding": "utf-8"}

    @property
    def email_recipients(self) -> list[str]:
        return [e.strip() for e in self.notify_email.split(",") if e.strip()]

    @property
    def visa_type_list(self) -> list[str]:
        return [v.strip() for v in self.visa_types.split(",") if v.strip()]

    @property
    def location_list(self) -> list[str]:
        return [loc.strip() for loc in self.locations.split(",") if loc.strip()]
