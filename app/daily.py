"""Journées civiles. Les bornes SQLite sont inclusives à la microseconde."""
import re
from dataclasses import dataclass
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app.presentation import PARIS

DAILY = {"today": ("Aujourd’hui", None), "yesterday": ("Hier", None)}


@dataclass(frozen=True)
class Day:
    key: str
    zone: ZoneInfo
    start: datetime
    end: datetime
    next_midnight: datetime

    @property
    def label(self):
        return DAILY[self.key][0]

    @property
    def window(self):
        return self.start, self.end

    @property
    def date(self):
        return self.start.astimezone(self.zone).strftime("%d/%m/%Y")

    def stamp(self, at):
        # Les références précédant minuit gardent leur vraie date, même l’année précédente.
        local = at.astimezone(self.zone)
        return local.strftime("%H:%M %Z" if self.start <= at <= self.end else "%d/%m/%Y à %H:%M %Z")


def calendar_day(period, tz="", now=None):
    if period not in DAILY:
        return None
    zone = PARIS
    if tz and len(tz) <= 80 and re.fullmatch(r"[A-Za-z0-9_+-]+(?:/[A-Za-z0-9_+-]+)*", tz):
        try:
            zone = ZoneInfo(tz)
        except (ValueError, ZoneInfoNotFoundError, OSError):
            pass
    now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    today = now.astimezone(zone).date()
    date = today if period == "today" else today - timedelta(days=1)
    start = datetime.combine(date, time.min, zone).astimezone(timezone.utc)
    midnight = datetime.combine(today, time.min, zone).astimezone(timezone.utc)
    next_midnight = datetime.combine(today + timedelta(days=1), time.min, zone).astimezone(timezone.utc)
    return Day(period, zone, start, now if period == "today" else midnight - timedelta(microseconds=1),
               next_midnight)


def request_day(request, period):
    return calendar_day(period, request.query_params.get("tz", ""))
