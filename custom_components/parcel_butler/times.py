"""Reading the days and times that others write: carriers, shops and mails.

One that does not exist, such as February 30, counts as none: it must not stop what is done for the other parcels.
"""

from __future__ import annotations

from datetime import date, datetime

from homeassistant.util import dt as dt_util


def parse_time(value: str | None) -> datetime | None:
    """The time as it is written, with its zone if it has one."""
    try:
        return dt_util.parse_datetime(value) if value else None
    except ValueError:
        return None


def parse(value: str | None) -> datetime | None:
    """The moment in UTC of a time, or of the start of a day."""
    if parsed := parse_time(value):
        return dt_util.as_utc(parsed)
    if value and (day := dt_util.parse_date(value[:10])):
        return dt_util.as_utc(dt_util.start_of_local_day(day))
    return None


def day_of(value: str | None) -> date | None:
    """The local day of a date or datetime."""
    if not value:
        return None
    if len(value) > 10 and (moment := parse_time(value)):
        return dt_util.as_local(moment).date() if moment.tzinfo else moment.date()
    return dt_util.parse_date(value[:10])
