"""Calendar dates written explicitly in the extracted PDF text."""
import calendar
import re
from datetime import date

MONTHS = {name.lower(): number for names in (calendar.month_name, calendar.month_abbr)
          for number, name in enumerate(names) if name}
MONTH = "(?:" + "|".join(MONTHS) + ")"
PATTERN = re.compile(rf"\b(?:\d{{4}}-\d{{2}}-\d{{2}}|\d{{1,2}}[/-]\d{{1,2}}[/-]\d{{4}}|"
                     rf"\d{{1,2}}\s+{MONTH}\s+\d{{4}}|{MONTH}\s+\d{{1,2}},?\s+\d{{4}})\b", re.I)


def calendar_day(raw):
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw):
        return date.fromisoformat(raw)
    first, second, year = re.split(r"[,\s/-]+", raw.lower())
    if first in MONTHS:
        return date(int(year), MONTHS[first], int(second))
    if second in MONTHS:
        return date(int(year), MONTHS[second], int(first))
    a, b = int(first), int(second)
    if 1 <= a <= 12 and 1 <= b <= 12 and a != b:
        return None
    month, day = (b, a) if a > 12 else (a, b)
    return date(int(year), month, day)


def scan_dates(pages):
    events = []
    for page in pages:
        for sentence in re.split(r"(?<=[.!?])\s+|\n\s*\n", page["text"]):
            for match in PATTERN.finditer(sentence):
                try:
                    day = calendar_day(match[0])
                except ValueError:
                    continue
                start = max(0, match.start() - 120)
                end = min(len(sentence), match.end() + 180)
                excerpt = ("…" if start else "") + sentence[start:end].strip() + ("…" if end < len(sentence) else "")
                events.append({"text": match[0], "date": day.isoformat() if day else None,
                               "page": page["page"], "excerpt": excerpt})
    return {"pages": len(pages), "events": sorted(events, key=lambda event: event["date"] or "99999")}
