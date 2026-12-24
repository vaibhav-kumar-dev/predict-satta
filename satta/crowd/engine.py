"""Engine 6: predict which numbers the crowd is NOT looking at.

Five years of results show one consistent habit: the result avoids the numbers people read
off the chart. For yesterday's number X of a market (rates against 1.00 = random):

  * the number that followed X in the last 30 days, in any market, comes 0.24x as often, in
    this market in the last six months 0.44x (it fades over about four years); the one just
    above X in another market's column, last 30 days, 0.5x;
  * numbers that popular formulas make from X (100-X, X+1, cut, double bahar, total ...)
    come 0.84x, and the more formulas point at a number, the rarer it is;
  * numbers that came often lately ("hot") and numbers missing for long ("due") both come
    less, as do their palti/cut families.

Every number gets a value for each of these patterns ("features", from earlier results
only). A conditional logit P(v) ~ exp(w . x(v)) weighs them. The weights are learned in one
forward pass: predict a block of results with the current weights, then make one Newton
(Kalman-style) step with those results and never look back. The walk-forward test is
therefore exactly what the live engine does. Andar and Bahar are the digit sums of the
same 100 probabilities (that tested better than separate digit models).
"""

from __future__ import annotations

import datetime as dt
from types import SimpleNamespace

import numpy as np

from .. import config
from ..pattern.engine import Stream

BLOCK = 50                    # results between two learning steps in the walk-forward test
FAR = 10 ** 6                 # "never seen" in days

V = np.arange(100)
A, B = V // 10, V % 10


def palti(x):
    return x % 10 * 10 + x // 10


def cut(x):
    return (x // 10 + 5) % 10 * 10 + (x % 10 + 5) % 10


# the other members of a jodi's family (rashi): palti, cut of both / one digit, their paltis
FAMILY = np.stack([palti(V), cut(V), cut(palti(V)), (A + 5) % 10 * 10 + B, A * 10 + (B + 5) % 10,
                   (B + 5) % 10 * 10 + A, B * 10 + (A + 5) % 10], 1)
FAMILY_NAMES = ["palti", "cut", "palti ka cut", "andar cut", "bahar cut", "palti andar cut", "palti bahar cut"]

# formulas people apply to one number of the chart ...
ONE = {
    "X": lambda x: x, "palti": palti, "cut": cut, "palti ka cut": lambda x: cut(palti(x)),
    "andar cut": lambda x: (x // 10 + 5) % 10 * 10 + x % 10, "bahar cut": lambda x: x // 10 * 10 + (x % 10 + 5) % 10,
    "palti andar cut": lambda x: (x % 10 + 5) % 10 * 10 + x // 10,
    "palti bahar cut": lambda x: x % 10 * 10 + (x // 10 + 5) % 10,
    **{f"X{c:+d}": (lambda x, c=c: x + c)
       for c in (1, -1, 2, -2, 3, -3, 5, -5, 9, -9, 10, -10, 11, -11, 20, -20, 22, 25, -25, 50)},
    **{f"{c}-X": (lambda x, c=c: c - x) for c in (99, 100, 101, 110, 90)},
    "2X": lambda x: 2 * x, "X/2": lambda x: x // 2, "3X": lambda x: 3 * x,
    "double andar": lambda x: x // 10 * 11, "double bahar": lambda x: x % 10 * 11,
    "total": lambda x: x // 10 + x % 10, "andar+total": lambda x: x // 10 * 10 + (x // 10 + x % 10) % 10,
    "bahar+total": lambda x: x % 10 * 10 + (x // 10 + x % 10) % 10,
    "total+andar": lambda x: (x // 10 + x % 10) % 10 * 10 + x // 10,
    "total+bahar": lambda x: (x // 10 + x % 10) % 10 * 10 + x % 10,
    "palti+1": lambda x: palti(x) + 1, "palti-1": lambda x: palti(x) - 1, "palti+11": lambda x: palti(x) + 11,
    "100-palti": lambda x: 100 - palti(x),
}
# ... and to two of them
TWO = {
    "X+Y": lambda x, y: x + y, "X-Y": lambda x, y: x - y, "Y-X": lambda x, y: y - x,
    "2X-Y": lambda x, y: 2 * x - y, "2Y-X": lambda x, y: 2 * y - x, "X+Y+1": lambda x, y: x + y + 1,
    "100-(X+Y)": lambda x, y: 100 - (x + y),
    "andar X, andar Y": lambda x, y: x // 10 * 10 + y // 10, "andar Y, andar X": lambda x, y: y // 10 * 10 + x // 10,
    "bahar X, bahar Y": lambda x, y: x % 10 * 10 + y % 10, "bahar Y, bahar X": lambda x, y: y % 10 * 10 + x % 10,
    "andar X, bahar Y": lambda x, y: x // 10 * 10 + y % 10, "andar Y, bahar X": lambda x, y: y // 10 * 10 + x % 10,
    "bahar X, andar Y": lambda x, y: x % 10 * 10 + y // 10, "bahar Y, andar X": lambda x, y: y % 10 * 10 + x // 10,
    "(X+Y)/2": lambda x, y: (x + y) // 2, "|X-Y|": lambda x, y: np.abs(x - y),
    "palti X + Y": lambda x, y: palti(x) + y, "X + palti Y": lambda x, y: x + palti(y),
    "digit jod": lambda x, y: (x // 10 + y // 10) % 10 * 10 + (x % 10 + y % 10) % 10,
    "digit X-Y": lambda x, y: (x // 10 - y // 10) % 10 * 10 + (x % 10 - y % 10) % 10,
    "digit Y-X": lambda x, y: (y // 10 - x // 10) % 10 * 10 + (y % 10 - x % 10) % 10,
}
T1 = np.stack([f(V) % 100 for f in ONE.values()], 1)                                   # (100, formulas)
T2 = np.stack([f(V[:, None], V[None, :]) % 100 for f in TWO.values()], 2)              # (100, 100, formulas)

# U1 / U2: this market yesterday / the day before; L1..L3: the last results of any market
KEY_LABEL = {"U1": "kal isi market", "U2": "parso isi market", "L1": "aakhri result", "L2": "usse pehla result",
             "L3": "teesra pichla result"}
HEAT_ONE = ["U1", "L1", "L3"]
HEAT_TWO = [("U1", "L1"), ("U1", "U2"), ("L1", "L2"), ("U1", "L2"), ("U1", "L3")]
SHARE_ONE = {"U1": 1.0, "L1": 0.6, "L2": 0.4}
SHARE_TWO = {("U1", "L1"): 1.0, ("U1", "U2"): 1.0, ("L1", "L2"): 0.6, ("U1", "L3"): 0.6, ("U1", "L2"): 0.5,
             ("L1", "L3"): 0.5}

# age bins in days (upper edge excluded)
SAME = np.array([1, 2, 3, 5, 8, 15, 31, 61, 121, 181, 366, 731, 1461])
OTHER = np.array([1, 2, 3, 5, 8, 15, 31, 61, 121, 181, 366, 731, 1461])                # plus "today" in front
KIN = np.array([1, 2, 8, 31, 121, 366])
FOLLOW = np.array([1, 31, 61, 181, 366, 731, 1461])
NEAR = np.array([1, 31, 91, 366])
GAP_ANY = np.array([0, 2, 5, 10, 17, 25, 40, 60, 90, 130, 401])
GAP_SAME = np.array([0, 10, 25, 45, 70, 100, 140, 200, 280, 400, 801])
CAP_ANY, CAP_SAME = 400, 800

DIGIT_REL = ["andar = X ka andar", "bahar = X ka bahar", "andar = X ka bahar", "bahar = X ka andar", "same total",
             "same andar-bahar farq", "andar = andar+5", "bahar = bahar+5", "andar = X ka total", "bahar = X ka total"]


def _age(edges):
    return [f"{a}-{b - 1} din" if b - a > 1 else f"{a} din" for a, b in zip(edges, edges[1:])]


def _layout():
    """(group, ridge, feature names) in the order build() writes them. Ridge = prior precision of a
    weight: small where one appearance can matter a lot (followers), large for tiny steady effects."""
    mk = [config.MARKETS[m]["name"] for m in MARKETS]
    return [
        ("mem_same", 150, [f"isi market me aaya {a} pehle" for a in _age(SAME)]),
        ("mem_other", 300, ["aaj doosre market me aaya"] + [f"doosre market me aaya {a} pehle" for a in _age(OTHER)]),
        ("gap", 10, ["gap (kahin bhi)", "gap (isi market)"]),
        ("fol_own", 8, [f"X ke baad isi market me aaya, {a} pehle" for a in _age(FOLLOW)]),
        ("fol_oth", 8, [f"X ke baad doosre market me aaya, {a} pehle" for a in _age(FOLLOW)]),
        ("pre_own", 15, [f"X se ek din pehle isi market me aaya, {a} pehle" for a in _age(NEAR)]),
        ("pre_oth", 15, [f"X se ek din pehle doosre market me aaya, {a} pehle" for a in _age(NEAR)]),
        ("side", 15, [f"bagal wale number ke daayein aaya, {a} pehle" for a in _age(NEAR)]
         + [f"bagal wale number ke baayein aaya, {a} pehle" for a in _age(NEAR)]),
        ("family", 100, [f"parivar isi market me, {a} pehle" for a in _age(KIN)]
         + ["parivar doosre market me, aaj-kal"] + [f"parivar doosre market me, {a} pehle" for a in _age(KIN)[1:]]),
        ("gap_shape", 100, [f"gap {a} (kahin bhi)" for a in _age(GAP_ANY)] + [f"gap {a} (isi market)" for a in _age(GAP_SAME)]),
        ("fol_last", 15, [f"aakhri result ke baad isi market me aaya, {a} pehle" for a in _age(NEAR)]
         + [f"aakhri result ke baad doosre market me aaya, {a} pehle" for a in _age(NEAR)]),
        ("heat", 50, [f"formule: {KEY_LABEL[k]}" for k in HEAT_ONE]
         + [f"formule: {KEY_LABEL[a]} + {KEY_LABEL[b]}" for a, b in HEAT_TWO]),
        ("mk_heat", 200, [f"formule: {q} ({m})" for m in mk for q in (KEY_LABEL["U1"], KEY_LABEL["L1"], "dono milakar")]),
        ("mk_fol", 30, [f"X ke baad {q} ({m})" for m in mk for q in (
            "isi market me aaya, 1 saal ke andar", "isi market me aaya, 1 saal se pehle",
            "doosre market me aaya, 30 din ke andar", "doosre market me aaya, 30 din se pehle")]),
        ("mk_mem", 60, [f"{q} ({m})" for m in mk for q in (
            "kal isi market me aaya", "parso isi market me aaya", "3-4 din pehle isi market me aaya", "aaj doosre market me aaya",
            "kal doosre market me aaya", "parso doosre market me aaya", "gap (kahin bhi)", "gap (isi market)")]),
        ("digit", 150, [f"{d} ({KEY_LABEL[k]})" for k in ("U1", "L1", "U2", "L2") for d in DIGIT_REL]),
        ("formula1", 60, [f"formula {f}" for f in ONE]),
        ("formula2", 60, [f"formula {f}" for f in TWO]),
        ("family_gap", 15, [f"{f} ka gap (kahin bhi)" for f in FAMILY_NAMES] + [f"{f} ka gap (isi market)" for f in FAMILY_NAMES]
         + ["parivar ka gap (kahin bhi)", "parivar ka gap (isi market)"]),
        ("palti_mem", 60, [f"palti isi market me, {a} pehle" for a in _age(KIN)] + ["palti doosre market me, aaj-kal"]
         + [f"palti doosre market me, {a} pehle" for a in _age(KIN)[1:]]),
    ]


MARKETS = sorted(config.MARKET_KEYS, key=lambda m: config.MARKETS[m]["result_time"])     # chart column order
LAYOUT = _layout()
NAMES = [n for _, _, ns in LAYOUT for n in ns]
RIDGE = np.concatenate([np.full(len(ns), float(r)) for _, r, ns in LAYOUT])
SLICE, _k = {}, 0
for _g, _, _ns in LAYOUT:
    SLICE[_g] = slice(_k, _k + len(_ns))
    _k += len(_ns)
SIZE = _k

# log-gap columns: their value is a size, not a count of appearances
LOG_COLS = {*range(*SLICE["gap"].indices(SIZE)), *range(*SLICE["family_gap"].indices(SIZE)),
            *(SLICE["mk_mem"].start + 8 * m + q for m in range(4) for q in (6, 7))}

# what a person would call these groups (used in every explanation)
THEMES = {
    "follow": ("X ke baad pehle aa chuka number", ("fol_own", "fol_oth", "fol_last", "mk_fol")),
    "near": ("chart me X ke upar / bagal wala number", ("pre_own", "pre_oth", "side")),
    "crowd": ("log-formulon ki bheed", ("heat", "mk_heat", "formula1", "formula2")),
    "digit": ("X ke digit se rishta", ("digit",)),
    "memory": ("haal me kitni baar aaya", ("mem_same", "mem_other")),
    "gap": ("kitne din se nahi aaya", ("gap", "gap_shape", "mk_mem")),
    "family": ("palti / cut parivar", ("family", "palti_mem", "family_gap")),
}
THEME_COLS = {t: np.concatenate([np.arange(SLICE[g].start, SLICE[g].stop) for g in gs]) for t, (_, gs) in THEMES.items()}

_KIN = np.zeros((100, 100), np.float32)
for _q in range(FAMILY.shape[1]):
    np.add.at(_KIN, (V, FAMILY[:, _q]), 1)


class Chart:
    """The results the way people look at them: one row per day, one column per market."""

    def __init__(self, st: Stream):
        self.st = st
        self.first = int(st.ord[0]) if len(st) else 0
        self.day = (st.ord - self.first).astype(int)
        self.col = np.array([MARKETS.index(m) for m in st.markets], dtype=int)
        self.rows = int(self.day[-1]) + 1 if len(st) else 0
        self.G = np.full((self.rows, 4), -1)
        self.G[self.day, self.col] = st.vals
        seen = np.zeros((self.rows, 4, 100), np.int32)
        seen[self.day, self.col, st.vals] = 1
        zero = np.zeros((1, 4, 100), np.int32)
        self.count = np.concatenate([zero, np.cumsum(seen, 0)])                      # [d] = results on days before d
        when = np.where(seen > 0, np.arange(self.rows)[:, None, None], -FAR)
        self.last = np.concatenate([zero - FAR, np.maximum.accumulate(when, 0)]) if self.rows else zero - FAR
        order = np.argsort(self.G.ravel(), kind="stable")
        flat = self.G.ravel()[order]
        self.where = {x: np.divmod(order[np.searchsorted(flat, x):np.searchsorted(flat, x, "right")], 4) for x in range(100)}

    def cell(self, r, c):
        """Value(s) of chart cells; -1 outside the chart or without a result."""
        r, c = np.asarray(r), np.asarray(c)
        ok = (r >= 0) & (r < self.rows) & (c >= 0) & (c < 4)
        return np.where(ok, self.G[np.clip(r, 0, max(self.rows - 1, 0)), np.clip(c, 0, 3)], -1) if self.rows else np.full(ok.shape, -1)

    def before(self, day):
        return np.clip(day, 0, self.rows)


def _bin_counts(out, values, ages, edges):
    """out[number, bin] += 1 for every (value, age in days) inside the bins."""
    b = np.searchsorted(edges, ages, "right") - 1
    ok = (values >= 0) & (b >= 0) & (b < len(edges) - 1)
    if ok.any():
        n = out.shape[1]
        out += np.bincount(values[ok] * n + b[ok], minlength=100 * n).reshape(100, n)


def _suggest(idx):
    """idx (draws, formulas) with -1 = no suggestion -> how many formulas point at each number (draws, 100)."""
    n = len(idx)
    ok = idx >= 0
    flat = (np.arange(n)[:, None] * 100 + idx)[ok]
    return np.bincount(flat, minlength=n * 100).reshape(n, 100).astype(np.float32)


def draw_keys(ch: Chart, day, col, pos):
    """The numbers people start from, per draw: U1, U2 (own column), L1, L2, L3 (last results), own last result."""
    st = ch.st
    vals = np.concatenate([st.vals, [-1]])
    last = lambda k: np.where(pos >= k, vals[np.where(pos >= k, pos - k, len(vals) - 1)], -1)
    return {"U1": ch.cell(day - 1, col), "U2": ch.cell(day - 2, col), "L1": last(1), "L2": last(2), "L3": last(3)}


def build(ch: Chart, day, col, pos) -> np.ndarray:
    """Raw feature values (draws, 100, SIZE) for draws of column `col` on chart row `day`, when `pos`
    results were already known. Uses only rows above and, on the same row, the markets declared earlier."""
    day, col, pos = (np.atleast_1d(np.asarray(x, dtype=int)) for x in (day, col, pos))
    n = len(day)
    X = np.zeros((n, 100, SIZE), np.float32)
    ix = np.arange(n)

    def put(group, arr):
        X[:, :, SLICE[group]] = arr

    # how often each number came, by age: own column, the other columns, today's earlier markets
    def span(edges, own):
        c = ch.count[ch.before(day[:, None] - edges[None] + 1)]                       # (n, edges, 4, 100)
        mine = c[ix[:, None], np.arange(len(edges))[None], col[:, None]]
        c = mine if own else c.sum(2) - mine
        return (c[:, :-1] - c[:, 1:]).transpose(0, 2, 1).astype(np.float32)
    today = np.zeros((n, 100), np.float32)
    for c in range(3):
        v = np.where(c < col, ch.cell(day, np.full(n, c)), -1)
        ok = v >= 0
        today[ix[ok], v[ok]] += 1
    same, other = span(SAME, True), np.concatenate([today[:, :, None], span(OTHER, False)], 2)
    put("mem_same", same)
    put("mem_other", other)
    kin_own, kin_oth = span(KIN, True), span(KIN, False)
    kin_oth[:, :, 0] += today
    kin = np.concatenate([kin_own, kin_oth], 2)
    put("family", np.einsum("nxb,xv->nvb", kin, _KIN))
    put("palti_mem", kin[:, palti(V)])

    # days since each number last came (anywhere / in this market), and the same for its family
    last = ch.last[ch.before(day)]
    ga = day[:, None] - np.where(today > 0, day[:, None], last.max(1))
    gs = day[:, None] - last[ix, col]
    ga, gs = np.minimum(ga, CAP_ANY), np.minimum(gs, CAP_SAME)
    log_a, log_s = np.log1p(ga), np.log1p(gs)
    put("gap", np.stack([log_a, log_s], 2))
    put("gap_shape", np.concatenate([(ga[:, :, None] >= GAP_ANY[:-1]) & (ga[:, :, None] < GAP_ANY[1:]),
                                     (gs[:, :, None] >= GAP_SAME[:-1]) & (gs[:, :, None] < GAP_SAME[1:])], 2))
    put("family_gap", np.concatenate([log_a[:, FAMILY], log_s[:, FAMILY], log_a[:, FAMILY].min(2, keepdims=True),
                                      log_s[:, FAMILY].min(2, keepdims=True)], 2))

    # chart neighbours of earlier appearances of X (own last result), of the left neighbour, of the last result
    fo, fx = np.zeros((n, 100, 6)), np.zeros((n, 100, 6))
    po, px, right, left, lo, lx = (np.zeros((n, 100, 3)) for _ in range(6))
    st = ch.st
    for q in range(n):
        t, m = day[q], col[q]
        own = st.by_market[MARKETS[m]]
        own = own[:np.searchsorted(own, pos[q])]
        if len(own):
            x, kd = int(st.vals[own[-1]]), ch.day[own[-1]]
            r, c = ch.where[x]
            keep = r < kd
            r, c = r[keep], c[keep]
            mine = c == m
            down, up = ch.cell(r + 1, c), ch.cell(r - 1, c)
            _bin_counts(fo[q], down[mine], t - r[mine] - 1, FOLLOW)
            _bin_counts(fx[q], down[~mine], t - r[~mine] - 1, FOLLOW)
            _bin_counts(po[q], up[mine], t - r[mine] + 1, NEAR)
            _bin_counts(px[q], up[~mine], t - r[~mine] + 1, NEAR)
        beside = int(ch.cell(t, m - 1)) if m else -1
        if beside >= 0:
            r, c = ch.where[beside]
            keep = r < t
            r, c = r[keep], c[keep]
            _bin_counts(right[q], ch.cell(r, c + 1), t - r, NEAR)
            _bin_counts(left[q], ch.cell(r, c - 1), t - r, NEAR)
        if pos[q]:
            r, c = ch.where[int(st.vals[pos[q] - 1])]
            keep = r < t - 1
            r, c = r[keep], c[keep]
            mine, down = c == m, ch.cell(r + 1, c)
            _bin_counts(lo[q], down[mine], t - r[mine] - 1, NEAR)
            _bin_counts(lx[q], down[~mine], t - r[~mine] - 1, NEAR)
    put("fol_own", fo)
    put("fol_oth", fx)
    put("pre_own", po)
    put("pre_oth", px)
    put("side", np.concatenate([right, left], 2))
    put("fol_last", np.concatenate([lo, lx], 2))

    # the crowd's formulas: how many point at each number, and which ones
    keys = draw_keys(ch, day, col, pos)
    one = {k: np.where((keys[k] >= 0)[:, None], T1[keys[k]], -1) for k in ("U1", "L1", "L2", "L3")}
    two = {(a, b): np.where(((keys[a] >= 0) & (keys[b] >= 0))[:, None], T2[keys[a], keys[b]], -1)
           for a, b in {**dict.fromkeys(HEAT_TWO), **SHARE_TWO}}
    heat = np.stack([_suggest(one[k]) for k in HEAT_ONE] + [_suggest(two[p]) for p in HEAT_TWO], 2)
    put("heat", heat)
    for group, share, table in (("formula1", SHARE_ONE, one), ("formula2", SHARE_TWO, two)):
        s0 = SLICE[group].start
        for k, weight in share.items():
            r, f = np.nonzero(table[k] >= 0)
            np.add.at(X, (r, table[k][r, f], s0 + f), weight)

    # digit relations to those numbers
    rel = []
    for k in ("U1", "L1", "U2", "L2"):
        x = keys[k][:, None]
        a, b, ok = x // 10, x % 10, x >= 0
        rel += [ok & z for z in (A == a, B == b, A == b, B == a, (A + B) % 10 == (a + b) % 10, np.abs(A - B) == np.abs(a - b),
                                 A == (a + 5) % 10, B == (b + 5) % 10, A == (a + b) % 10, B == (a + b) % 10)]
    put("digit", np.stack(rel, 2))

    # the same effects may be stronger in one market than in another
    h = X[:, :, SLICE["heat"]]
    per_market = {
        "mk_heat": np.stack([h[:, :, 0], h[:, :, 1], h[:, :, 3]], 2),
        "mk_fol": np.stack([fo[:, :, :4].sum(2), fo[:, :, 4:].sum(2), fx[:, :, 0], fx[:, :, 1:].sum(2)], 2),
        "mk_mem": np.concatenate([same[:, :, :3], other[:, :, :3], log_a[:, :, None], log_s[:, :, None]], 2),
    }
    for group, arr in per_market.items():
        w, s0 = arr.shape[2], SLICE[group].start
        for m in range(4):
            q = col == m
            X[q, :, s0 + m * w:s0 + (m + 1) * w] = arr[q]
    return X


def softmax(z):
    z = z - z.max(-1, keepdims=True)
    p = np.exp(z)
    return p / p.sum(-1, keepdims=True)


class Learner:
    """Conditional logit learned in one pass: predict, then one penalised Newton step per block."""

    def __init__(self):
        self.info = np.diag(RIDGE).copy()
        self.w = np.zeros(SIZE)

    def predict(self, X):
        return softmax((X @ self.w.astype(np.float32)).astype(float))

    def learn(self, X, y, p):
        mean = np.einsum("nv,nvk->nk", p.astype(np.float32), X)
        grad = (X[np.arange(len(y)), y] - mean).sum(0).astype(float)
        R = (X * np.sqrt(p)[:, :, None].astype(np.float32)).reshape(-1, SIZE)
        self.info += (R.T @ R - mean.T @ mean).astype(float)
        self.w = self.w + np.linalg.solve(self.info, grad)


class CrowdEngine:
    """Walk-forward run over every result, and the prediction for the next draw."""

    def __init__(self, table: dict):
        self.st = st = Stream(table)
        self.chart = ch = Chart(st)
        n = len(st)
        P = np.full((n, 100), 0.01)
        learner = Learner()
        self._w = []                                                                  # weights used for each block
        self.hits, self.expected = np.zeros(SIZE), np.zeros(SIZE)                     # measured on every result
        self.hits_new, self.expected_new = np.zeros(SIZE), np.zeros(SIZE)             # ... and on the last year
        for s in range(0, n, BLOCK):
            e = min(n, s + BLOCK)
            idx = np.arange(s, e)
            X = build(ch, ch.day[idx], ch.col[idx], idx)
            mean = X.mean(1)
            hit = X[np.arange(e - s), st.vals[idx]]
            self.hits += hit.sum(0)
            self.expected += mean.sum(0)
            new = idx >= n - 1460
            self.hits_new += hit[new].sum(0)
            self.expected_new += mean[new].sum(0)
            X -= mean[:, None]
            self._w.append(learner.w.copy())
            P[s:e] = p = learner.predict(X)
            learner.learn(X, st.vals[idx], p)
        self.learner = learner
        y = st.vals
        cube = P.reshape(n, 10, 10)
        self.jodi = SimpleNamespace(P=P, y=y)
        self.andar = SimpleNamespace(P=cube.sum(2), y=y // 10)
        self.bahar = SimpleNamespace(P=cube.sum(1), y=y % 10)

    # ------------------------------------------------------------ one draw

    def _draw(self, market: str, date: dt.date) -> tuple[int, np.ndarray]:
        pos = self.st.index_of(market, date)
        X = build(self.chart, date.toordinal() - self.chart.first, MARKETS.index(market), pos)[0]
        return pos, X

    def next(self, market: str, date: dt.date) -> dict:
        """Prediction for a draw without a result, with the weights learned from every result so far."""
        pos, X = self._draw(market, date)
        p = self.learner.predict((X - X.mean(0))[None])[0]
        cube = p.reshape(10, 10)
        return {"position": pos, "jodi": p, "andar": cube.sum(1), "bahar": cube.sum(0)}

    def pushes(self, market: str, date: dt.date) -> dict[str, np.ndarray]:
        """How far each theme moved every number up (+) or down (-) for this draw (log scale)."""
        pos, X = self._draw(market, date)
        w = self._w[pos // BLOCK] if (market, date) in self.st.pos else self.learner.w
        X = X - X.mean(0)
        return {t: X[:, c] @ w[c] for t, c in THEME_COLS.items()}

    def formulas(self, market: str, date: dt.date) -> tuple[dict, dict[int, list[str]]]:
        """The key numbers of this draw and, per number, the crowd formulas that point at it."""
        pos = self.st.index_of(market, date)
        day = np.array([date.toordinal() - self.chart.first])
        keys = {k: int(v[0]) for k, v in draw_keys(self.chart, day, np.array([MARKETS.index(market)]), np.array([pos])).items()}
        out: dict[int, list[str]] = {}
        for k in ("U1", "L1"):
            if keys[k] >= 0 and not (k == "L1" and keys["L1"] == keys["U1"]):
                for f, v in zip(ONE, T1[keys[k]]):
                    out.setdefault(int(v), []).append(f"{f} (X = {keys[k]:02d}, {KEY_LABEL[k]})")
        for a, b in (("U1", "L1"), ("U1", "U2")):
            if keys[a] >= 0 and keys[b] >= 0:
                for f, v in zip(TWO, T2[keys[a], keys[b]]):
                    out.setdefault(int(v), []).append(f"{f} (X = {keys[a]:02d}, Y = {keys[b]:02d})")
        return keys, out

    def followers(self, market: str, date: dt.date) -> tuple[int | None, dict[int, list[tuple[dt.date, str]]]]:
        """X (this market's last result) and the numbers that came the day after X before, in any column."""
        st, ch = self.st, self.chart
        own = st.by_market[market]
        own = own[:np.searchsorted(own, st.index_of(market, date))]
        if not len(own):
            return None, {}
        x, known = int(st.vals[own[-1]]), int(ch.day[own[-1]])
        out: dict[int, list] = {}
        for r, c in zip(*ch.where[x]):
            if r < known and ch.G[r + 1, c] >= 0:
                out.setdefault(int(ch.G[r + 1, c]), []).append((dt.date.fromordinal(ch.first + int(r) + 1), MARKETS[c]))
        return x, out

    def explain(self, positions) -> dict[int, dict]:
        """For draws whose result is known: how far each theme had moved the real number (log scale),
        and the weight this one result changes most (its share of the learning step)."""
        ch, st, cov, out = self.chart, self.st, np.linalg.inv(self.learner.info), {}
        for s in range(0, len(positions), BLOCK):
            idx = np.asarray(positions[s:s + BLOCK])
            X = build(ch, ch.day[idx], ch.col[idx], idx)
            X -= X.mean(1, keepdims=True)
            real = X[np.arange(len(idx)), st.vals[idx]]
            step = (real - np.einsum("nv,nvk->nk", self.jodi.P[idx], X)) @ cov
            for q, i in enumerate(idx):
                w = self._w[i // BLOCK]
                k = int(np.argmax(np.abs(step[q] * real[q])))
                out[int(i)] = {"push": {t: float(real[q, c] @ w[c]) for t, c in THEME_COLS.items()},
                               "taught": (NAMES[k], float(w[k]), float(step[q, k]))}
        return out
