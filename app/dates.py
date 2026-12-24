from datetime import date, datetime, timedelta, timezone
from typing import Optional

IST = timezone(timedelta(hours=5, minutes=30))

_WEEKDAYS_EN = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
_MONTHS_EN = ["", "Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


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

    Returns (iso_date, error_code) where error_code is None | 'SUNDAY' | 'OUT_OF_WINDOW' | 'INVALID'.
    """
    start = base_date or today_ist()
    target: Optional[date] = None

    if explicit_date:
        try:
            target = date.fromisoformat(str(explicit_date).strip())
        except ValueError:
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
