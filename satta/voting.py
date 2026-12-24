"""Which number is the real result when the websites disagree or show it too early?

Every site has one vote per result; sites that copy from one place ("group" in the source
list) share a vote. The most votes win, ties go to the higher priority. A site that did not
load this time still stands by what it said before, so one odd site can no longer overwrite
a number the others had confirmed (Faridabad 19 Oct 2026 went 72 -> 57 -> 72 six times: 57 was
sattacom's cell from last year). A site with "fills_late" only confirms, it never brings a number.

New results are also checked before the engines use them, because sites sometimes show a wrong
number first while a result is late:
  * yesterday's number (Gali 3 Oct 2026: 01 for 90 minutes, the result was 68),
  * another market's number of that day (Gali 11 Oct: Ghaziabad's 46, the result was 40),
  * a number on a day the market is closed (Faridabad 30 Sep and 30 Nov: the day before's number).
Until a new number passes, it is kept in `pending` (the site shows it as "not confirmed yet").
"""

from __future__ import annotations

import datetime as dt
from collections import Counter, defaultdict
from typing import NamedTuple

from . import config
from .holidays import closed_kinds, is_closed

SETTLE = dt.timedelta(minutes=30)        # a number only one vote stands for must stay this long
SETTLE_COPY = dt.timedelta(minutes=150)  # ... and one that repeats a number already on the chart, this long
SEEN_TWICE = dt.timedelta(minutes=5)     # "the next fetch showed it again" (fetches are 10 min apart)
RUSH = dt.timedelta(minutes=90)          # the next market locks this soon: seeing it twice is enough
MIN_ARRIVALS = 20                        # results needed to know a market's usual arrival time


class Source(NamedTuple):
    priority: int
    group: str
    fills_late: bool = False


class Sources(dict):
    """source id -> Source; an id that is not in the list (any more) gets the lowest priority."""

    def __init__(self):
        super().__init__({"import": Source(0, "import")})
        for src in config.load_sources():
            self[src["id"]] = Source(src.get("priority", 9), src.get("group") or src["id"], bool(src.get("fills_late")))

    def __missing__(self, sid):
        return Source(9, sid)


def vote_groups(market: str) -> int:
    """How many independent votes a market can get."""
    return len({src.get("group") or src["id"] for src in config.load_sources()
                if not src.get("fills_late") and market in (src.get("markets") or ([src["market"]] if src.get("market") else config.MARKET_KEYS))})


class Checks:
    """What the stored results say about a new number: is it early, a copy, or on a closed day?"""

    def __init__(self, rows: list[dict]):
        self.table: dict[str, dict[dt.date, int]] = {m: {} for m in config.MARKET_KEYS}
        delays = defaultdict(list)
        for r in rows:
            d = dt.date.fromisoformat(r["date"])
            self.table[r["market"]][d] = int(r["value"])
            try:
                seen = dt.datetime.fromisoformat(r.get("fetched_at") or "")
                late = (seen - config.result_datetime(r["market"], d)).total_seconds() / 60
            except (TypeError, ValueError):   # no time, or a time without a zone
                continue
            if 0 <= late <= 600:
                delays[r["market"]].append(late)
        self.closed = {m: closed_kinds(sorted(t)) for m, t in self.table.items()}
        # minutes after the official time by which 5 % of this market's results have shown up
        self.usual = {m: sorted(v)[len(v) // 20] if len(v) >= MIN_ARRIVALS else 0 for m, v in delays.items()}
        self.groups = {m: vote_groups(m) for m in config.MARKET_KEYS}

    def copy(self, market: str, date: dt.date, value: int) -> bool:
        """The market's previous number, or a number an earlier market had the same day?"""
        own = self.table[market]
        before = next((own[d] for d in (date - dt.timedelta(days=k) for k in range(1, 4)) if d in own), None)
        slot = config.MARKETS[market]["result_time"]
        return value == before or any(self.table[m].get(date) == value for m in config.MARKET_KEYS
                                      if m != market and config.MARKETS[m]["result_time"] < slot)

    def phantom(self, market: str, date: dt.date, value: int, votes: int) -> bool:
        """A number on a day this market never has one, without two sites or as a copy."""
        return is_closed(date, self.closed[market]) and (
            votes < min(2, self.groups[market]) or self.copy(market, date, value))

    def usable(self, market: str, date: dt.date, value: int, votes: int, first_seen: dt.datetime,
               now: dt.datetime, correction: bool) -> bool:
        """May the engines use this number now? `first_seen`: since when the sites show it."""
        usual = config.result_datetime(market, date) + dt.timedelta(minutes=self.usual.get(market, 0))
        early = first_seen < usual - SEEN_TWICE         # nobody has the real result this early
        copy = self.copy(market, date, value)
        left = next_lock(market, date) - first_seen
        if copy and (early or votes < 2):
            wait = SETTLE_COPY
        elif votes >= 2:
            wait = SETTLE if copy else dt.timedelta(0)
        elif correction or dt.timedelta(0) < left < RUSH:
            wait = SEEN_TWICE
        else:
            wait = SETTLE
        return now >= max(first_seen + wait, usual + SETTLE if early else first_seen)


def next_lock(market: str, date: dt.date) -> dt.datetime:
    """When the market after this one must lock its prediction."""
    order = sorted(config.MARKET_KEYS, key=lambda m: config.MARKETS[m]["result_time"])
    i = order.index(market) + 1
    day = date + dt.timedelta(days=i // len(order))
    return config.result_datetime(order[i % len(order)], day) - config.LOCK_MARGIN


def merge(existing: list[dict], triples: list[tuple], fetched_at: str, pending: dict | None = None,
          recent_from: dt.date | None = None, checks: Checks | None = None,
          memory: bool = True) -> tuple[list[dict], list[dict], int]:
    """One vote per site (group) and result. Returns (rows, conflicts, changed values).

    With `pending`, a new or changed value dated on/after `recent_from` is held back until
    `checks` finds it usable (without `checks`: until two votes agree or the next fetch shows
    it again). `pending` is updated in place. memory=False ignores what sites said before.
    """
    sources = Sources()
    rows = {(r["market"], r["date"]): dict(r) for r in existing}

    def last_year(mk, d):
        row = rows.get((mk, f"{d.year - 1}{d.isoformat()[4:]}"))
        return row and int(row["value"])
    shown: dict[tuple[str, str], dict[str, tuple[int, int]]] = defaultdict(dict)
    for sid, prio, mk, d, v in triples:
        if not (sources[sid].fills_late and v == last_year(mk, d)):
            shown[(mk, d.isoformat())].setdefault(sid, (v, prio))
    conflicts, changed = [], 0
    for key, fresh in shown.items():
        old, pkey = rows.get(key), "|".join(key)
        votes = dict(fresh)
        if old is not None and memory:
            for sid in filter(None, str(old.get("source") or "").split("+")):
                votes.setdefault(sid, (int(old["value"]), sources[sid].priority))
        ballot: dict[str, tuple[int, int]] = {}     # one vote per group: a page read now speaks before a remembered one
        for sid, (v, prio) in sorted(votes.items(), key=lambda x: (x[0] not in fresh, x[1][1], x[0])):
            ballot.setdefault(sources[sid].group, (v, prio))
        count = Counter(v for v, _ in ballot.values())
        most = max(count.values())
        winner = min((prio, v) for v, prio in ballot.values() if count[v] == most)[1]
        backers = sorted(sid for sid, (v, _) in votes.items() if v == winner)
        support = "+".join(backers)
        if len({v for v, _ in fresh.values()} | {winner}) > 1:
            conflicts.append({"market": key[0], "date": key[1], "values": {sid: v for sid, (v, _) in fresh.items()},
                              "chosen": winner})
        if old is None or int(old["value"]) != winner:
            if all(sources[sid].fills_late for sid in backers):
                continue
            first = fetched_at
            if pending is not None and recent_from is not None and key[1] >= recent_from.isoformat():
                seen = pending.get(pkey) or {}
                again = seen.get("value") == winner
                first = seen["first_seen"] if again else fetched_at
                date = dt.date.fromisoformat(key[1])
                if checks is None:
                    ok = again or most >= 2
                elif checks.phantom(key[0], date, winner, most):
                    pending.pop(pkey, None)
                    continue
                else:
                    ok = checks.usable(key[0], date, winner, most, dt.datetime.fromisoformat(first),
                                       dt.datetime.fromisoformat(fetched_at), old is not None)
                if not ok:
                    if not again:
                        pending[pkey] = {"value": winner, "source": support, "first_seen": fetched_at}
                    continue
            changed += 1
            rows[key] = {"market": key[0], "date": key[1], "value": winner, "source": support, "fetched_at": first}
        elif support != old.get("source"):
            old["source"] = support                  # more sites confirm it now: remember them too
        if pending is not None:
            pending.pop(pkey, None)
    return list(rows.values()), conflicts, changed


def drop_phantoms(rows: list[dict]) -> tuple[list[dict], list[dict]]:
    """(kept, dropped): stored numbers on closed days that only one vote stands for, or that are copies."""
    sources, checks = Sources(), Checks(rows)

    def fake(r):
        sids = [s for s in str(r.get("source") or "").split("+") if s]
        votes = len({sources[s].group for s in sids})
        return "import" not in sids and checks.phantom(r["market"], dt.date.fromisoformat(r["date"]), int(r["value"]), votes)
    kept, dropped = [], []
    for r in rows:
        (dropped if fake(r) else kept).append(r)
    return kept, dropped
