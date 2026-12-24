"""What Engine 6 says about a draw, in words: why a number is up or down, and what a result taught.

Everything here is read from the data and the locked list; nothing here changes a prediction.
Probabilities are measured, not claimed: how often the real number had that rank in the test.
"""

from __future__ import annotations

import datetime as dt
import math

import numpy as np

from .. import config
from ..engine.ensemble import DIGIT_K
from ..engine.stats import binom_sf
from ..pattern.engine import START
from .engine import KEY_LABEL, LOG_COLS, NAMES, THEME_COLS, THEMES, CrowdEngine

BUCKETS = [(1, 5), (6, 10), (11, 25), (26, 50), (51, 75), (76, 90), (91, 100)]
AVOID = 10                 # size of the "nobody should bet on these" list
EPS = 0.02                 # a push below 2 % is not worth a word

# OLD METHOD -> FAILURE -> NEW DISCOVERY -> CHANGE -> TEST RESULT (walk-forward, every result once)
UPGRADES = [
    {"version": "6.0", "date": "2026-12-24",
     "old": "Engine 5.0: 23 patterns (recency, gap, palti, transitions), sirf jinka |t| > 2",
     "failure": "Live record (28 Sep - 24 Dec 2026): 5.0 ki Top-10 285 me 29 baar sahi (10.2%), 4.0 ki 307 me 27 (8.8%). "
                "Random 10% hai, yaani purane engine live me random jaise hi nikle",
     "discovery": "Result un numbers se bachta hai jo log chart se nikaalte hain. X = kal ka number: jo number pichle 30 din me "
                  "(kisi bhi market me) X ke agle din aaya, wo 0.24 guna aata hai; isi market me pichle 6 mahine me aaya to 0.44 guna; "
                  "doosre market ke chart me X ke theek upar wala (30 din) 0.5 guna; X se formule laga kar bana number 0.84 guna. "
                  "Jitne zyada formule ek number par, utna kam. 'Hot' aur 'overdue' dono kam aate hain",
     "change": "Ek hi model, 290 maapi hui baatein (follower, bagal ka number, 69 log-formule, digit rishte, haal ki ginti, gap, "
               "palti/cut parivar). Weights har result ke baad data se badalte hain. Andar/Bahar isi list ka jod hain",
     "test": "Same 8,048 draws: Top-10 12.3% -> 15.1%, Top-25 29.9% -> 35.3%, Andar top-5 52.2% -> 55.0%, Bahar top-5 "
             "52.9% -> 54.7%. 6 Oct ke baad ke 309 result (inse engine ka kuch chuna nahi gaya): Top-10 14.9%, Top-25 35.9%. "
             "Ulta-pulta (shuffled) data par sirf 10.0-10.6%, yaani asar asli hai"},
    {"version": "6.0 + agle 7 din", "date": "2026-12-24",
     "old": "Sirf har market ke agle result ki list",
     "failure": "2 din ya zyada aage ka kuch nahi dikhta tha: 290 me se 175 patterns ko ek din pehle ka number chahiye, jo tab pata nahi hota",
     "discovery": "Baaki 115 patterns (kaun sa number kab aaya, kitne din se nahi aaya, palti/cut parivar) 7 din pehle bhi kaam karte hain: "
                  "2022 se 2026 tak har saal random se upar",
     "change": "Har result ke baad us market ke agle 7 din ki lists banti hain, hash ke saath band hoti hain, aur result aane par ginti hoti hai",
     "test": "Same 8,048 draws: LOCKED list Top-10 15.1%, Top-25 35.3%; 2 din pehle bani list 13.4% / 31.4%; 7 din pehle bani 12.8% / 30.6%. "
             "6 Oct ke baad ke 309 result par 2-7 din pehle wali lists: 10.7-11.7% / 27.2-30.7%. Random numbers par wahi test: 10.0% / 25.1%"},
    {"version": "6.0 (test kiye, nahi jode)", "date": "2026-12-24",
     "old": "-", "failure": "-",
     "discovery": "Weekday, tareekh, mahina; digit ke followers; paas wale numbers ka gap; parivar ki lambi yaad; "
                  "machine-learning trees (LightGBM); do patterns ka mel",
     "change": "Nahi jode: inse test me koi fayda nahi mila", "test": "Kisi ne bhi score nahi badhaya (kuch ne ghataya)"},
]


def calibration(ce: CrowdEngine) -> dict:
    """How often the real number had each rank in the walk-forward test, per rank bucket and per year."""
    st, idx = ce.st, np.arange(START, len(ce.st))
    order = np.argsort(-ce.jodi.P[idx], axis=1, kind="stable")
    ranks = np.argmax(order == st.vals[idx][:, None], axis=1) + 1
    years = np.array([st.dates[i].year for i in idx])
    n = len(ranks)
    out = []
    for lo, hi in BUCKETS:
        k, size = int(((ranks >= lo) & (ranks <= hi)).sum()), hi - lo + 1
        out.append({"from": lo, "to": hi, "hits": k, "n": n, "per_number": round(k / max(n, 1) / size, 5),
                    "p_value": round(float(binom_sf(k, n, size / 100)), 6)})
    return {"draws": n, "buckets": out,
            "tens": [round(float(((ranks > 10 * d) & (ranks <= 10 * d + 10)).mean()), 4) for d in range(10)] if n else [],
            "years": [{"year": int(y), "n": int((years == y).sum()), "top10": round(float((ranks[years == y] <= 10).mean()), 4),
                       "top25": round(float((ranks[years == y] <= 25).mean()), 4)} for y in sorted(set(years))]}


def _rate(calib: dict, rank: int) -> float:
    return next(b["per_number"] for b in calib["buckets"] if b["from"] <= rank <= b["to"])


def _said(theme: str, push: float) -> str:
    return f"{THEMES[theme][0]} (chance x{math.exp(push):.2f})"


def _sides(push: dict[str, float], k: int = 2) -> tuple[list[str], list[str]]:
    """The themes that pushed a number up / down most."""
    up = sorted((t for t in push if push[t] > EPS), key=lambda t: -push[t])
    down = sorted((t for t in push if push[t] < -EPS), key=lambda t: push[t])
    return [_said(t, push[t]) for t in up[:k]], [_said(t, push[t]) for t in down[:k]]


def _facts(v: int, x: int | None, followers: dict, formulas: dict) -> list[str]:
    """What people see in the chart when they look for number v."""
    out = []
    seen = followers.get(v, [])
    if seen:
        d, m = max(seen)
        out.append(f"{x:02d} ke baad pehle {len(seen)} baar aa chuka (aakhri: {config.MARKETS[m]['name']} {d.isoformat()})")
    hints = formulas.get(v, [])
    if hints:
        out.append(f"{len(hints)} log-formule isi par: " + "; ".join(hints[:3]) + ("..." if len(hints) > 3 else ""))
    return out


def why(ce: CrowdEngine, i: int, sc: dict, andar: list[int], bahar: list[int], told: dict) -> list[str]:
    """Explains one finished draw. `told` = CrowdEngine.explain()[i]."""
    st = ce.st
    y, market, date = int(st.vals[i]), st.markets[i], st.dates[i]
    lines = [f"✔ HIT: {y:02d} Top-10 me #{sc['rank']} par tha." if sc["hit10"] else
             f"✘ MISS: {y:02d} ko rank {sc['rank']}/100 mila (probability {sc['prob']:.2%}, random 1.00%).",
             *(("✔" if sc[f"{k}_hit"] else "✘") + f" {k.title()} {d} top-{DIGIT_K} ({' '.join(map(str, picks))}) me "
               + ("tha." if sc[f"{k}_hit"] else "nahi tha.") for k, d, picks in (("andar", y // 10, andar), ("bahar", y % 10, bahar)))]
    keys, formulas = ce.formulas(market, date)
    lines.append("Us din chart ke khaas number: " + ", ".join(f"{KEY_LABEL[k]} {keys[k]:02d}" for k in ("U1", "L1") if keys[k] >= 0) + ".")
    lines += [f"{y:02d}: {f}." for f in _facts(y, *ce.followers(market, date), formulas)]
    up, down = _sides(told["push"])
    if up:
        lines.append("Is number ko upar laaye: " + "; ".join(up) + ".")
    if down:
        lines.append("Is number ko neeche kiya: " + "; ".join(down) + ".")
    name, w, step = told["taught"]
    lines.append(f"Is result se seekha: \"{name}\" ka weight {w:+.4f} → {w + step:+.4f}.")
    return lines


def themes(ce: CrowdEngine, k: int = 5) -> list[dict]:
    """The measured patterns behind the engine: how often such numbers came against random (1.00)."""
    out = []
    for t, cols in THEME_COLS.items():
        cols = [c for c in cols if c not in LOG_COLS and ce.expected[c] >= 20]
        z = {c: (ce.hits[c] - ce.expected[c]) / math.sqrt(ce.expected[c]) for c in cols}
        rows = [{"name": NAMES[c], "came": round(float(ce.hits[c]), 1), "expected": round(float(ce.expected[c]), 1),
                 "ratio": round(float(ce.hits[c] / ce.expected[c]), 3), "z": round(float(z[c]), 1),
                 "ratio_new": round(float(ce.hits_new[c] / ce.expected_new[c]), 3) if ce.expected_new[c] >= 5 else None}
                for c in sorted(cols, key=lambda c: -abs(z[c]))[:k]]
        out.append({"key": t, "label": THEMES[t][0], "rows": rows})
    return out


def analysis(ce: CrowdEngine, market: str, date: dt.date, order: list[int], calib: dict) -> dict:
    """Engine 6 analysis of one coming draw; `order` = all 100 numbers in the order of the list shown."""
    push = ce.pushes(market, date)
    keys, formulas = ce.formulas(market, date)
    x, followers = ce.followers(market, date)

    def number(rank: int) -> dict:
        v = order[rank - 1]
        up, down = _sides({t: float(push[t][v]) for t in push})
        return {"number": v, "rank": rank, "prob": round(_rate(calib, rank) * 100, 2), "up": up, "down": down}

    top = [number(r) for r in range(1, 26)]
    free = sum(1 for v in order[:10] if v not in followers)
    hits = {b["from"]: b["hits"] for b in calib["buckets"]}
    top10 = (hits[1] + hits[6]) / max(calib["draws"], 1)
    return {
        "market": market, "date": date.isoformat(), "top": top,
        "keys": [{"label": KEY_LABEL[k], "value": keys[k]} for k in KEY_LABEL if keys[k] >= 0],
        "strongest": {**top[0], "why": (f"{x:02d} ke baad 5 saal me kabhi nahi aaya. " if x is not None and top[0]["number"] not in followers else "")
                      + ("Upar laaye: " + "; ".join(top[0]["up"]) + "." if top[0]["up"] else "Kisi bheed wale pattern me nahi hai.")},
        "avoid": [{**number(100 - q), "facts": _facts(order[99 - q], x, followers, formulas)} for q in range(AVOID)],
        "avoid_rate": round(_rate(calib, 100) * 100, 2),
        "fresh": f"Top-10 me {free} number aise hain jo {x:02d} ke baad 5 saal me kabhi nahi aaye." if x is not None else None,
        "uncertainty": (f"Sabse upar wale number ka bhi asli chance ~{_rate(calib, 1) * 100:.1f}% hai (random 1%). Top-10 me asli number "
                        f"test me {top10:.1%} baar aaya, yaani {1 - top10:.0%} din Top-10 MISS hogi."),
    }
