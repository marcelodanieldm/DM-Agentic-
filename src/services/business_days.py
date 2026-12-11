"""Días hábiles nacionales (specs/13-latam-verification.spec.md, sección 3.2)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
import re
from functools import lru_cache

import holidays

SOURCE = f"python-holidays {holidays.__version__}"
_LANG = {"AR": "en_US", "BR": "en_US", "MX": "en_US", "CO": "en_US", "CN": "en_US", "IN": "en_US"}
_SUBSTITUTED = re.compile(r"substituted from (\d{2})/(\d{2})/(\d{4})")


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


@lru_cache(maxsize=64)
def _makeup_workdays(country: str, year: int) -> frozenset[date]:
    """China: fines de semana que se trabajan para compensar un feriado (调休)."""
    days = set()
    for name in _calendar(country, year).values():
        for match in _SUBSTITUTED.finditer(str(name)):
            month, dd, yyyy = (int(g) for g in match.groups())
            days.add(date(yyyy, month, dd))
    return frozenset(days)


def _holiday(country: str, day: date) -> str | None:
    name = _calendar(country, day.year).get(day)
    return str(name) if name else None


def _is_weekend(country: str, day: date) -> bool:
    return day.weekday() >= 5 and day not in _makeup_workdays(country, day.year)


def _is_business(country: str, day: date) -> bool:
    return not _is_weekend(country, day) and _holiday(country, day) is None


def check(country: str, day: date) -> BusinessDay:
    name = _holiday(country, day)
    weekend = _is_weekend(country, day)
    reason = "holiday" if name else "weekend" if weekend else None
    nxt = day + timedelta(days=1)
    while not _is_business(country, nxt):
        nxt += timedelta(days=1)
    return BusinessDay(country, day, reason is None, reason, name, nxt)
