"""Data classes shared by the pipeline and the command line."""

from __future__ import annotations

import time
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path


@dataclass(frozen=True)
class Contact:
    """Test contact details. Example.com addresses and 555-01XX numbers are reserved for testing."""

    first_name: str = "Test"
    last_name: str = "Lead"
    email: str = "test.lead@example.com"
    phone: str = "(312) 555-0199"
    zip_code: str = "60601"
    city: str = "Chicago"
    state: str = "IL"
    address: str = "100 Test Street"
    message: str = (
        "Please send me more information about this vehicle. This is an automated test inquiry "
        "with no purchase intent; please disregard."
    )
    generic: str = "Test"

    @property
    def full_name(self) -> str:
        return f"{self.first_name} {self.last_name}".strip()


@dataclass
class Settings:
    out_dir: Path = Path("runs")
    dry_run: bool = False
    accept_marketing_consent: bool = False
    headless: bool = True
    budget_seconds: int = 240
    page_timeout_ms: int = 25_000
    confirm_seconds: int = 15
    contact: Contact = field(default_factory=Contact)


@dataclass
class Stage:
    name: str
    ok: bool
    url: str = ""
    detail: str = ""


@dataclass
class Report:
    homepage: str
    dry_run: bool = False
    outcome: str = "not_run"
    inventory_url: str = ""
    vehicle_url: str = ""
    form_location: str = ""
    submit_text: str = ""
    confirmation: str = ""
    error_text: str = ""
    error: str = ""
    stages: list[Stage] = field(default_factory=list)
    fields: list[dict] = field(default_factory=list)
    screenshots: list[str] = field(default_factory=list)
    run_dir: str = ""
    started_at: str = field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))
    seconds: float = 0.0
    _t0: float = field(default_factory=time.monotonic, repr=False)

    def stage(self, name: str, ok: bool, url: str = "", detail: str = "") -> None:
        self.stages.append(Stage(name=name, ok=ok, url=url, detail=detail))

    def field_action(self, kind: str, label: str, action: str) -> None:
        self.fields.append({"kind": kind, "label": label, "action": action})

    def finish(self) -> None:
        self.seconds = round(time.monotonic() - self._t0, 2)

    def to_dict(self) -> dict:
        data = asdict(self)
        data.pop("_t0", None)
        return data
