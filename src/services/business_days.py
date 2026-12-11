"""Días hábiles nacionales (specs/13-latam-verification.spec.md, sección 3.2)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from functools import lru_cache

import holidays

SOURCE = f"python-holidays {holidays.__version__}"
_LANG = {"AR": "en_US", "BR": "en_US", "MX": "en_US", "CO": "en_US"}


@dataclass(frozen=True)
class BusinessDay:
    country: str
    date: date
    business_day: bool
    reason: str | None
    holiday_name: str | None
    next_business_day: date


@lru_cache(maxsize=64)
def _calendar(country: str, year: int) -> holidays.HolidayBase:
    try:
        return holidays.country_holidays(country, years=[year, year + 1], language=_LANG[country])
    except (NotImplementedError, KeyError):
        return holidays.country_holidays(country, years=[year, year + 1])


def _holiday(country: str, day: date) -> str | None:
    name = _calendar(country, day.year).get(day)
    return str(name) if name else None


def _is_business(country: str, day: date) -> bool:
    return day.weekday() < 5 and _holiday(country, day) is None


def check(country: str, day: date) -> BusinessDay:
    name = _holiday(country, day)
    weekend = day.weekday() >= 5
    reason = "holiday" if name else "weekend" if weekend else None
    nxt = day + timedelta(days=1)
    while not _is_business(country, nxt):
        nxt += timedelta(days=1)
    return BusinessDay(country, day, reason is None, reason, name, nxt)
