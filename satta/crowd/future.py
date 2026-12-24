"""Engine 6, days ahead: a list for every result day of the coming week.

Most of Engine 6's 290 patterns start from the number of the day before, which nobody knows yet
for a draw two or more days away. What is known is when every number last came, so a list for a
later day keeps Engine 6's weights and uses only those patterns (WHEN). It is weaker than the list
locked just before a result, but was better than random in every year since 2022 (TEST).

After each result of a market its lists for the days up to a week ahead are written once, with a
SHA-256 hash, to data/engine6/future.jsonl and never changed; the next result brings new ones.
Every list is scored by how many days before its draw it was made.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
from contextlib import contextmanager

import numpy as np

from .. import config
from ..holidays import is_closed
from ..pattern.engine import START
from ..pattern.service import _digits
from . import ENGINE6
from .engine import BLOCK, MARKETS, THEME_COLS, CrowdEngine, build, softmax

WEEK = 7                                          # days after a market's last result
WHEN = ("memory", "gap", "family")                # themes that only ask when a number came
COLS = np.concatenate([THEME_COLS[t] for t in WHEN])
KEEP_DAYS = 120                                   # results shown with the rank every list gave them


def _weigh(X: np.ndarray, w: np.ndarray) -> np.ndarray:
    X = X[:, COLS]
    return softmax((X - X.mean(0)) @ w[COLS])


# ---------------------------------------------------------------- the lists

def coming(last: dt.date, target: dt.date, closed: list[str]) -> list[dt.date]:
    """Result days after `target` (the next draw, which has its own list), up to a week after the last result."""
    days = (last + dt.timedelta(days=k) for k in range(2, WEEK + 1))
    return [d for d in days if d > target and not is_closed(d, closed)]


def fingerprint(lst: dict) -> str:
    core = {k: v for k, v in lst.items() if k != "hash"}
    return hashlib.sha256(json.dumps(core, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def verify(lst: dict) -> bool:
    return lst.get("hash") == fingerprint(lst)


def order(lst: dict) -> list[int]:
    """All 100 numbers of a list, best first."""
    return [int(lst["order"][i:i + 2]) for i in range(0, 200, 2)]


def make_list(ce: CrowdEngine, market: str, last: dt.date, date: dt.date, now: dt.datetime) -> dict:
    p = _weigh(ce._draw(market, date)[1], ce.learner.w)
    cube = p.reshape(10, 10)
    lst = {"market": market, "date": date.isoformat(), "ahead": (date - last).days, "last_result": last.isoformat(),
           "created_at": now.astimezone(config.IST).isoformat(timespec="seconds"), "engine": ENGINE6,
           "order": "".join(f"{v:02d}" for v in np.argsort(-p, kind="stable")),
           "andar": _digits(cube.sum(1)), "bahar": _digits(cube.sum(0))}
    lst["hash"] = fingerprint(lst)
    return lst


def _path():
    return config.DATA_DIR / "engine6" / "future.jsonl"


def load() -> list[dict]:
    path = _path()
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()] if path.exists() else []


def update(ce: CrowdEngine, table: dict, targets: dict[str, dt.date], closed: dict[str, list[str]],
           now: dt.datetime, lock_new: bool = True) -> dict:
    """Write the lists that are due; returns what the site shows: the week ahead, the test, the record."""
    lists = load()
    have = {(x["market"], x["date"], x["ahead"]): x for x in lists}
    week, new = {}, []
    for market, target in targets.items():
        last = max(table[market])
        week[market] = []
        for d in coming(last, target, closed[market]):
            key = (market, d.isoformat(), (d - last).days)
            if key not in have:
                have[key] = make_list(ce, market, last, d, now)
                new.append(have[key])
            x = have[key]
            week[market].append({"date": x["date"], "ahead": x["ahead"], "created_at": x["created_at"], "top25": order(x)[:25],
                                 "andar": x["andar"], "bahar": x["bahar"], "hash": x["hash"]})
    if new and lock_new:
        with _path().open("a", encoding="utf-8") as fh:
            fh.writelines(json.dumps(x, separators=(",", ":")) + "\n" for x in new)
    return {"patterns": len(COLS), "week": week, "test": TEST, "record": record(lists + new, table)}


def record(lists: list[dict], table: dict) -> dict:
    """How the lists did once their results came, by days ahead, and every result with the rank each list gave it."""
    by: dict[int, dict[str, int]] = {}
    days: dict[tuple[str, str], dict] = {}
    for x in lists:
        date = dt.date.fromisoformat(x["date"])
        actual = table[x["market"]].get(date)
        in_time = dt.datetime.fromisoformat(x["created_at"]) < config.result_datetime(x["market"], date)
        if actual is None or not in_time or not verify(x):
            continue
        rank = order(x).index(actual) + 1
        r = by.setdefault(x["ahead"], dict.fromkeys(("n", "top10", "top25", "andar5", "bahar5"), 0))
        for key, hit in (("n", True), ("top10", rank <= 10), ("top25", rank <= 25),
                         ("andar5", actual // 10 in x["andar"]), ("bahar5", actual % 10 in x["bahar"])):
            r[key] += hit
        days.setdefault((x["date"], x["market"]), {"date": x["date"], "market": x["market"], "actual": actual, "ranks": {}})[
            "ranks"][str(x["ahead"])] = rank
    done = sorted(days.values(), key=lambda r: (r["date"], config.MARKETS[r["market"]]["result_time"]), reverse=True)
    return {"since": min((x["created_at"] for x in lists), default=None), "lists": len(lists),
            "by_ahead": {str(k): by[k] for k in sorted(by)}, "days": done[:KEEP_DAYS]}


# ----------------------------------------------------------------- the test

@contextmanager
def _hidden(ch, vals: np.ndarray, pos: int, draw: int):
    """The chart as it was when only the first `pos` results existed, seen from the day of `draw`."""
    if pos == draw:
        yield
        return
    r0, r1 = int(ch.day[pos]), int(ch.day[draw])
    rows, gone = slice(r0 + 1, r1 + 1), slice(pos, draw)
    kept = ch.G[r0:r1 + 1].copy(), ch.count[rows].copy(), ch.last[rows].copy()
    count, last = ch.count[r0].copy(), ch.last[r0].copy()
    j = pos - 1
    while j >= 0 and ch.day[j] == r0:             # the results of that day that were already known
        count[ch.col[j], vals[j]] += 1
        last[ch.col[j], vals[j]] = r0
        j -= 1
    ch.G[ch.day[gone], ch.col[gone]] = -1
    ch.count[rows], ch.last[rows] = count, last
    try:
        yield
    finally:
        ch.G[r0:r1 + 1], ch.count[rows], ch.last[rows] = kept


def past_list(ce: CrowdEngine, draw: int, ahead: int) -> np.ndarray | None:
    """The 100 probabilities a list made `ahead` days before result number `draw` had: from the results up to
    the market's own one of that day, with the weights learned from them."""
    ch, st = ce.chart, ce.st
    m, day = int(ch.col[draw]), int(ch.day[draw])
    own = st.by_market[MARKETS[m]]
    k = int(np.searchsorted(ch.day[own], day - ahead, "right")) - 1
    if k < 0 or day - ch.day[own[k]] > ahead + 1:     # no result around that day
        return None
    pos = int(own[k]) + 1
    with _hidden(ch, st.vals, pos, draw):
        return _weigh(build(ch, day, m, pos)[0], ce._w[pos // BLOCK])


def _place(p: np.ndarray, v: int) -> int:
    """Rank of v exactly as in a published list (equal scores: the smaller number first)."""
    return int(np.flatnonzero(np.argsort(-p, kind="stable") == v)[0]) + 1


def measure(ce: CrowdEngine, ahead: int, start: int = START) -> np.ndarray:
    """Per result from `start` on: its position, and the rank its number / andar / bahar had in the list made `ahead` days before."""
    out = []
    for i in range(start, len(ce.st)):
        p = past_list(ce, i, ahead)
        if p is not None:
            v, cube = int(ce.st.vals[i]), p.reshape(10, 10)
            out.append((i, _place(p, v), _place(cube.sum(1), v // 10), _place(cube.sum(0), v % 10)))
    return np.array(out, dtype=int).reshape(-1, 4)


def _rates(r: np.ndarray, new: np.ndarray) -> dict:
    share = lambda col, k, rows=slice(None): round(float((r[rows, col] <= k).mean()), 4)
    return {"top10": share(1, 10), "top25": share(1, 25), "andar5": share(2, 5), "bahar5": share(3, 5),
            "new10": share(1, 10, new), "new25": share(1, 25, new)}


def run_test(ce: CrowdEngine) -> dict:
    """TEST again, from the results as they are now (about a minute)."""
    st, by = ce.st, {str(h): measure(ce, h) for h in range(2, WEEK + 1)}
    idx = by["2"][:, 0]
    new = np.array([st.dates[i] >= UNSEEN_FROM for i in idx])
    locked = np.array([(i, _place(ce.jodi.P[i], v), _place(ce.andar.P[i], v // 10), _place(ce.bahar.P[i], v % 10))
                       for i, v in zip(idx, st.vals[idx].tolist())])
    return {"draws": len(idx), "new_draws": int(new.sum()), "locked": _rates(locked, new),
            "by_ahead": {h: _rates(r, new) for h, r in by.items()}}


# What run_test gave on 24 Dec 2026 (python -m satta engine6 --future-test). "locked": the lists locked
# right before the same results. new10 / new25: only the results since UNSEEN_FROM. The same test on
# random numbers (18 sets) gives 10.0 % / 25.1 %, so it does not flatter the lists.
UNSEEN_FROM = dt.date(2026, 10, 6)                # Engine 6 was built without looking at results from here on
TEST = {
    "draws": 8048, "new_draws": 309,
    "locked": {"top10": .1513, "top25": .3529, "andar5": .5503, "bahar5": .5467, "new10": .1489, "new25": .3592},
    "by_ahead": {
        "2": {"top10": .1344, "top25": .3135, "andar5": .5203, "bahar5": .5285, "new10": .1133, "new25": .3074},
        "3": {"top10": .1333, "top25": .3118, "andar5": .5186, "bahar5": .5257, "new10": .1165, "new25": .2945},
        "4": {"top10": .1279, "top25": .3088, "andar5": .5190, "bahar5": .5176, "new10": .1100, "new25": .3010},
        "5": {"top10": .1271, "top25": .3101, "andar5": .5181, "bahar5": .5188, "new10": .1068, "new25": .2848},
        "6": {"top10": .1285, "top25": .3085, "andar5": .5250, "bahar5": .5191, "new10": .1068, "new25": .2783},
        "7": {"top10": .1277, "top25": .3057, "andar5": .5210, "bahar5": .5170, "new10": .1068, "new25": .2718},
    },
}
