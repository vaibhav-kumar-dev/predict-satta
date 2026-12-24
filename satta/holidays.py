"""Days on which a market has no result, learned from its own history."""

from __future__ import annotations

import datetime as dt

DAY_KINDS = {
    "month_end": lambda d: (d + dt.timedelta(days=1)).day == 1,
    "month_start": lambda d: d.day == 1,
}


def closed_kinds(dates: list[dt.date]) -> list[str]:
    """Day kinds on which this market (almost) never has a result.

    e.g. Faridabad/Ghaziabad/Gali close on the last day of the month and
    Disawar's chart skips the 1st.
    """
    if len(dates) < 30:
        return []
    have = set(dates)
    first, last = min(have), max(have)
    days = [first + dt.timedelta(days=k) for k in range((last - first).days + 1)]
    out = []
    for kind, test in DAY_KINDS.items():
        cands = [d for d in days if test(d)]
        missing = sum(1 for d in cands if d not in have)
        if len(cands) >= 3 and missing >= 0.8 * len(cands):
            out.append(kind)
    return out


def is_closed(date: dt.date, kinds: list[str]) -> bool:
    return any(DAY_KINDS[k](date) for k in kinds)
