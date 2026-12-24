"""The journey: all engines side by side, before and after each result.

What every engine says about the next draw of each market, Engine 6's lists for the week after it,
what each one said before and what came, how the engines got better, and which mistakes were found and fixed. Reads only the files
the engines publish (data/**/dashboard.json) and writes data/journey.json; it predicts nothing,
so a failure here cannot touch an engine.
"""

from __future__ import annotations

import datetime as dt
import json

from . import config

# folder of the engine's files, name, the idea it added
ENGINES = {
    "main": ("", "Engine 4.0", "Recency: jo number haal me kisi bhi market me aaya, wo thoda zyada dohrata hai"),
    "pattern": ("pattern", "Pattern Engine P-1.0", "Har pattern ka test, sirf paas hue patterns; Andar/Bahar ke alag digit model"),
    "engine5": ("engine5", "Engine 5.0", "Transitions: kal ke number X ke baad pehle aa chuka number kam dohrata hai"),
    "engine6": ("engine6", "Engine 6.0", "Bheed ke ulta: log chart se jo number nikaalte hain, result unse bachta hai (290 patterns)"),
}
KEEP = 1200                # results in the day-by-day table

# hits per number (8,048 draws): in the Top-10 of all four engines; in Engine 6's but not in Engine 5's
COMMON_TEST = {"all4": 0.0157, "six_not_five": 0.0149, "random": 0.01}

MISTAKES = [
    {"date": "2026-12-24", "what": "Faridabad 19 Oct ka result 6 baar 72 aur 57 ke beech badla, 16 Nov ka 3 baar",
     "why": "sattacom website ke khaane me result aane tak pichle saal ka number dikhta hai. Jab baaki websites nahi khulti thi, "
            "tool akele usi ko maan leta tha",
     "fix": "Har website ka vote yaad rehta hai, ek akeli site pakka number nahi badal sakti, aur pichle saal wala number gina hi nahi jata"},
    {"date": "2026-12-24", "what": "5 baar pehle galat number aaya (Ghaziabad 28 Sep; Gali 3, 11, 23 Oct aur 14 Nov). "
                                   "17 predictions galat number ke saath lock hui",
     "why": "Result late ho to website kabhi kal ka, kabhi doosre market ka number dikha deti hai",
     "fix": "Naya number pehle jaancha jata hai: time se pehle aaya, kal ka hi number, ya doosre market ka number ho to ruk kar "
            "dekhte hain; do alag websites ek hi number dikhayein to turant. Pichle 3 mahine dobara chala kar dekhe: ek bhi galat number andar nahi aaya"},
    {"date": "2026-12-24", "what": "Faridabad ke 6 purane result galat the (24 Sep aur 19 Dec 2024; 7 May, 12 Jun, 13 Jun aur 1 Dec 2025)",
     "why": "Purane chart me website ne baad me number sudhara, tool ke paas purana number reh gaya",
     "fix": "5 saal ke saare result chaaron websites se dobara milaye. Nayi website judte hi yeh jaanch khud hoti hai"},
    {"date": "2026-12-24", "what": "Faridabad ke 3 result aise din ke the jab market band thi (31 Jul, 30 Sep, 30 Nov 2026)",
     "why": "Mahine ke aakhri din website pichle din ka number dohra deti hai",
     "fix": "Teeno hata diye. Band din ka number tabhi maana jata hai jab do alag websites naya number dikhayein"},
    {"date": "2026-12-24", "what": "Disawar, Ghaziabad aur Gali ka result sirf ek website se aata tha",
     "why": "Uski galti pakadne wala koi nahi tha",
     "fix": "Ab har market ke liye 3-4 websites. 2026 ke 346 din ek-ek karke milaye"},
    {"date": "2026-12-24", "what": "Lambi list me number do line me toot jata tha: 60 ki jagah '6' aur agli line me '0'",
     "why": "Page lambi line ko kahin se bhi tod deta tha, phone par sabse zyada",
     "fix": "Ab koi number nahi tootta. Chaaron engine ke saare tab phone aur computer par jaanche: pehle 5,837 jagah, ab 0"},
    {"date": "2026-12-24", "what": "Raat 12 baje ke baad Gali ke aage 'Aaj result nahi (chhutti)' likha aata tha",
     "why": "Tareekh badal jati thi, par Gali ka result (23:30) aksar raat 12:20 se 1:40 ke beech aata hai",
     "fix": "Ab 'Kal ka result aana baaki' likha aata hai, aur har market ke neeche kal ka result bhi dikhta hai"},
    {"date": "2026-12-16", "what": "9 Dec shaam se 16 Dec subah tak koi prediction nahi bani",
     "why": "GitHub ne tool ke job chalaye hi nahi", "fix": "Tool 16 Dec se khud wapas chal raha hai. Un dino ke result baad me aa gaye"},
]


def _load(folder: str) -> dict | None:
    path = config.DATA_DIR / folder / "dashboard.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def _tested(dash: dict) -> dict | None:
    """Walk-forward record over all markets."""
    total, sums = 0, {"top10": 0.0, "top25": 0.0, "andar5": 0.0, "bahar5": 0.0}
    for p in dash["markets"].values():
        c = p.get("coverage")
        if not c:
            continue
        size = {r["n"]: r["tested"] for r in c["jodi"]}
        total += c["days"]
        for key, rate in (("top10", size[10]), ("top25", size[25]), ("andar5", c["andar"][-1]["tested"]), ("bahar5", c["bahar"][-1]["tested"])):
            sums[key] += rate * c["days"]
    return {"n": total, **{k: round(v / total, 4) for k, v in sums.items()}} if total else None


def _live_rows(dash: dict) -> list[tuple[str, dict]]:
    return [(m, r) for m, p in dash["markets"].items() for r in ((p.get("live") or {}).get("rows") or [])]


def _live(dash: dict) -> dict:
    """Record of the predictions that were locked in time."""
    done = [r for _, r in _live_rows(dash) if r.get("actual") is not None and not r.get("late") and r["verified"]]
    n = len(done)
    return {"n": n, "top10": sum(r["status"] == "hit" for r in done), "top25": sum(bool(r["top25_hit"]) for r in done),
            "andar5": sum(bool(r["andar_hit"]) for r in done), "bahar5": sum(bool(r["bahar_hit"]) for r in done),
            "rank": round(sum(r["rank"] for r in done) / n, 1) if n else None}


def _days(dashes: dict[str, dict]) -> list[dict]:
    """Per result: which rank every engine's locked list gave the real number. Engine 6 did not exist
    before 24 Dec 2026, so its earlier days show its walk-forward test (`test`), kept out of its record."""
    rows: dict[tuple[str, str], dict] = {}
    for kind, dash in dashes.items():
        for m, r in _live_rows(dash):
            if r.get("actual") is not None:
                cell = rows.setdefault((r["date"], m), {"date": r["date"], "market": m, "actual": r["actual"], "by": {}})
                cell["by"][kind] = {"rank": r["rank"], "andar": bool(r["andar_hit"]), "bahar": bool(r["bahar_hit"]),
                                    **({"late": True} if r.get("late") or not r["verified"] else {})}
    for m, p in ((dashes.get("engine6") or {}).get("markets") or {}).items():
        for r in (p.get("backtest") or {}).get("rows", []):
            cell = rows.get((r["date"], m))
            if cell and "engine6" not in cell["by"]:
                cell["by"]["engine6"] = {"rank": r["rank"], "andar": bool(r["andar_hit"]), "bahar": bool(r["bahar_hit"]), "test": True}
    order = sorted(rows.values(), key=lambda c: (c["date"], config.MARKETS[c["market"]]["result_time"]), reverse=True)
    return order[:KEEP]


def _next(dashes: dict[str, dict]) -> list[dict]:
    """Every market's next draw with the list of each engine: locked, draft (Engine 6 only) or not yet."""
    out = []
    for m in config.MARKET_KEYS:
        lists, date = {}, None
        for kind, dash in dashes.items():
            p = dash["markets"].get(m) or {}
            lst = p.get("next") or p.get("draft")
            if lst:
                lists[kind] = {"state": "draft" if lst.get("draft") else "locked", "date": lst["date"], "locked_at": lst.get("created_at"),
                               "top10": [v for v, _ in lst["top10"]], "andar": [v for v, _ in lst["andar"]], "bahar": [v for v, _ in lst["bahar"]]}
                date = max(date or lst["date"], lst["date"])
        waiting = next((p["waiting"] for p in (d["markets"].get(m) or {} for d in dashes.values()) if p.get("waiting")), None)
        date = date or (waiting or {}).get("date")
        if date is None:
            continue
        votes: dict[int, list[str]] = {}
        for kind, lst in lists.items():
            if lst["date"] == date:
                for v in lst["top10"]:
                    votes.setdefault(v, []).append(kind)
        out.append({"market": m, "name": config.MARKETS[m]["name"], "date": date,
                    "result_time": config.result_datetime(m, dt.date.fromisoformat(date)).isoformat(timespec="minutes"),
                    "lists": {k: v for k, v in lists.items() if v["date"] == date},
                    "waiting_for": (waiting or {}).get("for", []) if (waiting or {}).get("date") == date else [],
                    "common": sorted(([v, ks] for v, ks in votes.items() if len(ks) >= 3), key=lambda x: (-len(x[1]), x[0]))})
    return sorted(out, key=lambda r: r["result_time"])


def _future(dash: dict | None, upcoming: list[dict]) -> dict | None:
    """Engine 6's lists for the days after each market's next draw, with their test and live record."""
    fut = (dash or {}).get("future")
    if not fut:
        return None
    after = {n["market"]: n["date"] for n in upcoming}
    week = {m: [x for x in fut["week"].get(m, []) if x["date"] > date] for m, date in after.items()}
    return {**fut, "week": {m: lists for m, lists in week.items() if lists}}


def build(now: dt.datetime | None = None) -> dict:
    now = now or config.now_ist()
    dashes = {k: d for k, d in ((k, _load(folder)) for k, (folder, _, _) in ENGINES.items()) if d and d.get("markets")}
    waiting = ((dashes.get("main") or {}).get("sync") or {}).get("waiting_confirmation") or {}
    upcoming = _next(dashes)
    out = {
        "generated_at": now.astimezone(config.IST).isoformat(timespec="seconds"),
        "engines": [{"kind": k, "name": name, "idea": idea, "since": min((r["date"] for _, r in _live_rows(dashes[k])), default=None),
                     "tested": _tested(dashes[k]), "live": _live(dashes[k])}
                    for k, (_, name, idea) in ENGINES.items() if k in dashes],
        "next": upcoming, "common_test": COMMON_TEST,
        "future": _future(dashes.get("engine6"), upcoming),
        "days": _days(dashes),
        "unconfirmed": [{"market": key.split("|")[0], "date": key.split("|")[1], "value": v["value"], "seen": v["first_seen"]}
                        for key, v in sorted(waiting.items())],
        "mistakes": MISTAKES,
    }
    (config.DATA_DIR / "journey.json").write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return out
