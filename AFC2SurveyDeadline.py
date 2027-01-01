"""Convert the operator's local end to a single absolute instant at handover."""
from datetime import date, datetime
import re


def deadline(text: str, opened: date, now: float) -> float | None:
    if text == "":
        return None  # Existing optional field. Invalid input never means unlimited.
    match = re.fullmatch(r"(?:([0-9]{2})\.([0-9]{2})\.([0-9]{4}) +)?([0-9]{1,2}):([0-9]{2})", text.strip())
    if not match:
        raise ValueError("Ende als TT.MM.JJJJ HH:MM oder nur als HH:MM eingeben.")
    day, month, year, hour, minute = match.groups()
    try:
        # A dialog left open overnight cannot silently extend the permission.
        end_day = date(int(year), int(month), int(day)) if year else opened
        local = datetime(end_day.year, end_day.month, end_day.day, int(hour), int(minute))
        first = local.timestamp()
        second = local.replace(fold=1).timestamp()
        if first != second or datetime.fromtimestamp(first) != local:
            raise ValueError
    except (ValueError, OverflowError, OSError):
        raise ValueError("Datum und Uhrzeit müssen gültig und in Ortszeit eindeutig sein.") from None
    if first <= now:
        raise ValueError("Das Ende ist bereits erreicht. Für den Folgetag das Datum mit angeben.")
    return first
