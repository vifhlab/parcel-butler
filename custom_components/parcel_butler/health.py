"""Telling a source that broke from one that has a bad day: a site that changed looks like a site with no parcel.

Nothing here depends on Home Assistant.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from typing import Any

FAILURES = 4  # in a row
LASTING = timedelta(hours=24)  # most outages and maintenances are over by then
FORGOTTEN = timedelta(days=2)  # without being asked in between, an older failure says nothing of today
ONLINE = timedelta(hours=12)  # how recent an answer of another source must be, to blame this one and not the connection


@dataclass
class Health:
    """How a mailbox, an account or a carrier has answered lately."""

    worked: bool = False
    """At least once: only then can it break."""
    failures: int = 0
    since: str = ""
    last: str = ""
    reason: str = ""

    @classmethod
    def load(cls, data: dict[str, Any]) -> Health:
        return cls(**{k: v for k, v in data.items() if k in cls.__dataclass_fields__})

    def dump(self) -> dict[str, Any]:
        return asdict(self)

    def succeed(self) -> None:
        self.worked = True
        self.reset()

    def reset(self) -> None:
        self.failures, self.since, self.last, self.reason = 0, "", "", ""

    def fail(self, now: datetime, reason: str) -> None:
        if self.last and now - datetime.fromisoformat(self.last) > FORGOTTEN:
            self.reset()
        self.failures += 1
        self.since, self.last, self.reason = self.since or now.isoformat(), now.isoformat(), reason

    def broken(self, now: datetime) -> bool:
        return self.worked and self.failures >= FAILURES and now - datetime.fromisoformat(self.since) >= LASTING
