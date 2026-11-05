"""Site-visit slots — pure functions, no I/O.

The slot model: visits can be offered at fixed times (IST) inside a daily
window, on working days, with some notice, and only where the site head isn't
already booked. The agent offers a few of these; the lead picks one.
"""
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def generate_slots(
    now: datetime,
    taken: list[datetime],
    *,
    days_ahead: int,
    start_hour: int,
    end_hour: int,
    duration_min: int,
    capacity: int,
    min_notice_hours: int,
    days_off: set[int],
) -> list[datetime]:
    """Every free slot (UTC, aware) from `now`, earliest first."""
    now = _aware(now)
    earliest = now + timedelta(hours=min_notice_hours)
    taken = [_aware(t) for t in taken]
    step = timedelta(minutes=duration_min)
    today = now.astimezone(IST).date()
    out: list[datetime] = []
    for offset in range(days_ahead + 1):
        day = today + timedelta(days=offset)
        if day.weekday() in days_off:
            continue
        start = datetime.combine(day, time(start_hour), IST)
        end = datetime.combine(day, time(end_hour), IST)
        t = start
        while t + step <= end:
            utc = t.astimezone(timezone.utc)
            clashes = sum(1 for x in taken if abs((x - utc).total_seconds()) < step.total_seconds())
            if utc >= earliest and clashes < capacity:
                out.append(utc)
            t += step
    return out


def pick_slots(slots: list[datetime], n: int = 3) -> list[datetime]:
    """A varied handful: one mid-morning slot on each of the next days, then
    afternoons, then whatever is earliest — so the lead has real choice."""
    if not slots:
        return []
    by_day: dict = {}
    for s in slots:
        by_day.setdefault(s.astimezone(IST).date(), []).append(s)

    def nearest(candidates: list[datetime], hour: int) -> datetime:
        return min(candidates, key=lambda s: abs(s.astimezone(IST).hour - hour))

    days = sorted(by_day)
    picks: list[datetime] = [nearest(by_day[d], 11) for d in days[:n]]
    for d in days:
        if len(picks) >= n:
            break
        afternoon = nearest(by_day[d], 16)
        if afternoon not in picks:
            picks.append(afternoon)
    for s in slots:
        if len(picks) >= n:
            break
        if s not in picks:
            picks.append(s)
    return sorted(picks[:n])


def label(dt: datetime) -> str:
    """e.g. 'Tue 14 Oct, 11:00 AM IST'."""
    return _aware(dt).astimezone(IST).strftime("%a %d %b, %I:%M %p IST")


def nearest_free_slot(slots: list[datetime], wanted: datetime, *, tolerance: timedelta = timedelta(minutes=90)) -> tuple[datetime | None, bool]:
    """The free slot closest to `wanted`, and whether it is close enough to count as what they asked for.

    (None, False) when there are no free slots. Ties go to the earlier slot."""
    if not slots:
        return None, False
    wanted = _aware(wanted)
    best = min(slots, key=lambda s: (abs((_aware(s) - wanted).total_seconds()), _aware(s)))
    return best, abs(_aware(best) - wanted) <= tolerance
