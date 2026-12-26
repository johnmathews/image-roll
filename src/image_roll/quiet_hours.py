"""The hours in which nothing works on the dataset by itself, so that its disks can sleep.

The one place that knows them: whatever starts work without a person asks here
(``docs/architecture.md`` §4). What a person starts by hand is not held back. The hours are those
of the clock on the wall in the owner's time zone, so on the two nights of the year that the clock
changes they last an hour more or less.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import UTC, datetime, time
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

DEFAULT_HOURS = "00:00-09:00"
DEFAULT_ZONE = "Europe/Amsterdam"
#: What the setting says when no hour is quiet.
NO_HOURS = "none"

_HOURS = re.compile(r"([01][0-9]|2[0-3]):([0-5][0-9])-([01][0-9]|2[0-3]):([0-5][0-9])")


@dataclass(frozen=True, slots=True)
class QuietHours:
    """From ``start`` until ``end``, the end not included. With the two the same, no hour is."""

    start: time
    end: time
    zone: ZoneInfo

    @classmethod
    def read(cls, hours: str = DEFAULT_HOURS, zone: str = DEFAULT_ZONE) -> QuietHours:
        """The hours as the settings have them: ``00:00-09:00``, or ``none``. Raises
        ``ValueError`` with what is wrong with them."""
        try:
            place = ZoneInfo(zone)
        except (ZoneInfoNotFoundError, ValueError, OSError) as error:
            raise ValueError(f"there is no time zone {zone!r}") from error
        if hours == NO_HOURS:
            return cls(time(), time(), place)
        found = _HOURS.fullmatch(hours)
        if found is None:
            raise ValueError(f"{hours!r} is not two times of day")
        start_hour, start_minute, end_hour, end_minute = map(int, found.groups())
        return cls(time(start_hour, start_minute), time(end_hour, end_minute), place)

    def until(self, now: datetime | None = None) -> datetime | None:
        """When the quiet hours that ``now`` lies in end, in the owner's zone. ``None`` outside
        them. Without ``now`` it is the present."""
        local = (now or datetime.now(UTC)).astimezone(self.zone)
        at = local.time()
        if self.start <= self.end:
            quiet = self.start <= at < self.end
        else:  # over midnight
            quiet = at >= self.start or at < self.end
        if not quiet:
            return None
        day = local.date()
        if at >= self.end:
            day = day.fromordinal(day.toordinal() + 1)
        end = datetime.combine(day, self.end, self.zone)
        # An end that the clock shows twice, on the night it is set back, and the first is past.
        return end if end.astimezone(UTC) > local.astimezone(UTC) else end.replace(fold=1)
