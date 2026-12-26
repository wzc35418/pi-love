"""Small date/time helpers for the v1 engine bridge.

v1 uses naive local timestamps (``YYYY-MM-DDTHH:MM:SS``) and logical dates
(``YYYY-MM-DD``). These helpers accept dates/datetimes or ISO strings and
normalize to naive values so callers (DB rows, JSON payloads) are easy to bind.
"""
from __future__ import annotations

from datetime import date, datetime, time
from typing import Any, Optional, Union

DateLike = Union[date, datetime, str]


def coerce_date(value: Any) -> date:
    """Return a ``date`` from date/datetime/ISO string; raise ValueError otherwise."""
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        text = value.strip()
        if not text:
            raise ValueError("empty date")
        try:
            return date.fromisoformat(text[:10])
        except ValueError:
            pass
        return coerce_datetime(text).date()
    raise ValueError("invalid date: %r" % (value,))


def coerce_datetime(value: Any) -> datetime:
    """Return a naive ``datetime`` from datetime/date/ISO string.

    ISO strings with a trailing ``Z`` or explicit offset are accepted; the
    offset is dropped (v1 has no timezone conversion, matching the contract).
    """
    if isinstance(value, datetime):
        dt = value
    elif isinstance(value, date):
        dt = datetime.combine(value, time.min)
    elif isinstance(value, str):
        text = value.strip()
        if not text:
            raise ValueError("empty datetime")
        if text.endswith("Z") or text.endswith("z"):
            text = text[:-1] + "+00:00"
        dt = datetime.fromisoformat(text)
    else:
        raise ValueError("invalid datetime: %r" % (value,))
    if dt.tzinfo is not None:
        dt = dt.replace(tzinfo=None)
    return dt


def coerce_optional_datetime(value: Any) -> Optional[datetime]:
    if value is None:
        return None
    if isinstance(value, str) and not value.strip():
        return None
    return coerce_datetime(value)


def coerce_optional_date(value: Any) -> Optional[date]:
    if value is None:
        return None
    if isinstance(value, str) and not value.strip():
        return None
    return coerce_date(value)


def iso_date(value: Any) -> Optional[str]:
    if value is None:
        return None
    return coerce_date(value).isoformat()


def iso_datetime(value: Any, *, timespec: str = "seconds") -> Optional[str]:
    """Serialize a naive datetime in v1's ``YYYY-MM-DDTHH:MM:SS`` form."""
    dt = coerce_optional_datetime(value)
    if dt is None:
        return None
    return dt.isoformat(timespec=timespec)


__all__ = [
    "coerce_date",
    "coerce_datetime",
    "coerce_optional_date",
    "coerce_optional_datetime",
    "iso_date",
    "iso_datetime",
]
