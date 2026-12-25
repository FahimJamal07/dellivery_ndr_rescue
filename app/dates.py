import re
from datetime import date, datetime, timedelta, timezone
from typing import Optional

IST = timezone(timedelta(hours=5, minutes=30))

_WEEKDAYS_EN = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
_MONTHS_EN = ["", "Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
_MONTH_MAP = {
    "jan": 1, "january": 1, "feb": 2, "february": 2, "mar": 3, "march": 3,
    "apr": 4, "april": 4, "may": 5, "jun": 6, "june": 6,
    "jul": 7, "july": 7, "aug": 8, "august": 8, "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10, "nov": 11, "november": 11, "dec": 12, "december": 12,
}
_DM_RE = re.compile(
    r"^\s*(\d{1,2})\s*(?:st|nd|rd|th)?\s+([a-zA-Z]+)(?:\s+(\d{4}))?\s*$"
)
_MD_RE = re.compile(
    r"^\s*([a-zA-Z]+)\s+(\d{1,2})(?:st|nd|rd|th)?(?:\s*,?\s*(\d{4}))?\s*$"
)
_DAY_ONLY_RE = re.compile(r"^\s*(\d{1,2})(?:st|nd|rd|th)?\s*$")


def _parse_flexible_date(raw: str, start: date) -> Optional[date]:
    s = raw.strip()
    try:
        return date.fromisoformat(s)
    except ValueError:
        pass

    m = _DM_RE.match(s)
    if m and m.group(2).lower() in _MONTH_MAP:
        day, mon, yr = int(m.group(1)), _MONTH_MAP[m.group(2).lower()], int(m.group(3) or start.year)
        try:
            cand = date(yr, mon, day)
            if not m.group(3) and (cand - start).days < -180:
                cand = date(yr + 1, mon, day)
            return cand
        except ValueError:
            return None

    m = _MD_RE.match(s)
    if m and m.group(1).lower() in _MONTH_MAP:
        mon, day, yr = _MONTH_MAP[m.group(1).lower()], int(m.group(2)), int(m.group(3) or start.year)
        try:
            cand = date(yr, mon, day)
            if not m.group(3) and (cand - start).days < -180:
                cand = date(yr + 1, mon, day)
            return cand
        except ValueError:
            return None

    # Bare day-of-month like "28" or "28th" -> match within next 0..3 days window (or current/next month)
    m = _DAY_ONLY_RE.match(s)
    if m:
        day = int(m.group(1))
        if 1 <= day <= 31:
            for offset in range(0, 32):
                cand = start + timedelta(days=offset)
                if cand.day == day:
                    return cand
    return None


def today_ist(now: Optional[datetime] = None) -> date:
    dt = now or datetime.now(IST)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(IST).date()


def valid_reattempt_dates(base_date: Optional[date] = None) -> list[date]:
    """Allowed TMS window: today to today+3 (IST), excluding Sundays."""
    start = base_date or today_ist()
    return [start + timedelta(days=i) for i in range(4) if (start + timedelta(days=i)).weekday() != 6]


def resolve_reattempt_date(
    *,
    day_offset: Optional[int] = None,
    explicit_date: Optional[str] = None,
    base_date: Optional[date] = None,
) -> tuple[Optional[str], Optional[str]]:
    """Validate and resolve a requested re-attempt date into YYYY-MM-DD (IST).

    Accepts ISO 'YYYY-MM-DD', '28 Dec', 'Dec 28', '28th', or bare day-of-month '28'.
    Returns (iso_date, error_code) where error_code is None | 'SUNDAY' | 'OUT_OF_WINDOW' | 'INVALID'.
    """
    start = base_date or today_ist()
    target: Optional[date] = None

    if explicit_date:
        target = _parse_flexible_date(str(explicit_date), start)
        if target is None:
            return None, "INVALID"
    elif day_offset is not None:
        target = start + timedelta(days=int(day_offset))
    else:
        return None, "INVALID"

    delta = (target - start).days
    if delta < 0 or delta > 3:
        return target.isoformat(), "OUT_OF_WINDOW"
    if target.weekday() == 6:
        return target.isoformat(), "SUNDAY"
    return target.isoformat(), None


def format_date_human(iso_date: str) -> str:
    d = date.fromisoformat(iso_date)
    return f"{d.day} {_MONTHS_EN[d.month]} ({_WEEKDAYS_EN[d.weekday()]})"


def format_valid_dates_hint(base_date: Optional[date] = None) -> str:
    return ", ".join(format_date_human(d.isoformat()) for d in valid_reattempt_dates(base_date))


def slot_label(slot: str, language: str) -> str:
    labels = {
        "morning": {"en": "morning", "hinglish": "subah", "hi": "सुबह", "ta": "காலை"},
        "afternoon": {"en": "afternoon", "hinglish": "dopahar", "hi": "दोपहर", "ta": "மதியம்"},
        "evening": {"en": "evening", "hinglish": "shaam", "hi": "शाम", "ta": "மாலை"},
    }
    return labels.get(slot, {}).get(language, slot)
