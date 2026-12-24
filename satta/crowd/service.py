"""Engine 6 loop: read results -> learn -> predict -> lock -> score -> publish.

Reads the shared data/results.csv and writes only data/engine6/: predictions.jsonl (hash-locked),
dashboard.json, prediction_history.csv and future.jsonl (the week ahead, see future.py). Lock times,
holidays and scoring are the same as for the other engines, so all of them predict each draw with
the same information. A market whose list is not locked yet gets a draft: shown, never scored, and
replaced by the locked list.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import logging
from pathlib import Path

import numpy as np

from .. import config, service as main, storage
from ..engine import recency
from ..engine.base import SeriesData
from ..engine.ensemble import DIGIT_K, rank_of, summarize
from ..pattern import engine as stream_engine, service as shared
from ..pattern.engine import START
from . import ENGINE6, future
from .engine import BLOCK, SIZE, THEMES, CrowdEngine
from .report import UPGRADES, analysis, calibration, themes, why

log = logging.getLogger(__name__)
ENGINE_6 = shared.Flavor("engine6", ENGINE6, False)
EXPLAINED = 400            # locked predictions per market that keep their explanation
# share of real numbers inside the Top-10 / Top-25 of drafts made before the three results in
# between were known (6,712 draws, same weights; the locked lists had 15.6 % / 36.2 % there)
DRAFT_TEST = {"draws": 6712, "top10": 0.149, "top25": 0.340}


def _code_hash() -> str:
    h = hashlib.sha256()
    for p in (*sorted(Path(__file__).parent.glob("*.py")), Path(stream_engine.__file__), Path(shared.__file__)):
        h.update(p.read_bytes())
    return h.hexdigest()[:16]


CODE_HASH = _code_hash()


def _list(ce: CrowdEngine, market: str, date: dt.date) -> dict:
    nx = ce.next(market, date)
    return {"trained_on": int(nx["position"]), "top10": shared._top(nx["jodi"], 10), "andar": shared._top(nx["andar"], DIGIT_K),
            "bahar": shared._top(nx["bahar"], DIGIT_K), "dist": [round(float(x), 5) for x in nx["jodi"]]}


def make_prediction(ce: CrowdEngine, sd: SeriesData, date: dt.date, now: dt.datetime) -> dict:
    rt = config.result_datetime(sd.market, date)
    lst = _list(ce, sd.market, date)
    push = ce.pushes(sd.market, date)
    top = [v for v, _ in lst["top10"]]
    mean = sorted(((t, float(push[t][top].mean())) for t in push), key=lambda x: -abs(x[1]))
    said = [f"{THEMES[t][0]} ({x:+.2f})" for t, x in mean]
    pred = {
        "market": sd.market,
        "date": date.isoformat(),
        "created_at": now.astimezone(config.IST).isoformat(timespec="seconds"),
        "result_time": rt.isoformat(timespec="minutes"),
        "late": now > rt,
        "engine": ENGINE6,
        "last_result": sd.dates[-1].isoformat() if sd.n else None,
        **lst,
        "model": f"Engine 6: {SIZE} patterns ka ek model, {lst['trained_on']} results se seekha",
        "support": [s for s, (_, x) in zip(said, mean) if x > 0.02],
        "contra": [s for s, (_, x) in zip(said, mean) if x < -0.02],
    }
    pred["hash"] = shared.pattern_hash(pred)
    return pred


def _live(market: str, preds: list[dict], table: dict, ce: CrowdEngine, now: dt.datetime) -> dict:
    """Every locked prediction of a market with its result; late ones are shown but not counted."""
    mine = sorted((p for p in preds if p["market"] == market), key=lambda p: p["date"], reverse=True)
    at = {p["date"]: ce.st.pos.get((market, dt.date.fromisoformat(p["date"]))) for p in mine[:EXPLAINED]}
    told = ce.explain(sorted(i for i in at.values() if i is not None))
    rows, scores, counted = [], [], []
    for p in mine:
        d = dt.date.fromisoformat(p["date"])
        actual = table[market].get(d)
        row = {"date": p["date"], "created_at": p["created_at"], "late": p.get("late", False), "engine": p["engine"],
               "hash": p["hash"], "verified": shared.verify(p), "top10": [v for v, _ in p["top10"]],
               "andar": [x for x, _ in p["andar"]], "bahar": [x for x, _ in p["bahar"]], "locked_digits": len(p["andar"]),
               "actual": actual, "top25": main.top_n(p)}
        if actual is None:
            overdue = now.astimezone(config.IST) > config.result_datetime(market, d) + dt.timedelta(days=2)
            row["status"] = "no-result" if overdue else "pending"
        else:
            sc = shared._score(np.array(p["dist"]), None, None, actual, row["andar"], row["bahar"])
            row.update(status="hit" if sc["hit10"] else "miss",
                       **{k: sc[k] for k in ("rank", "hit1", "andar_hit", "bahar_hit", "andar1_hit", "bahar1_hit")},
                       **main.grid_scores(row, actual))
            if at.get(p["date"]) is not None:
                row["why"] = why(ce, at[p["date"]], sc, row["andar"], row["bahar"], told[at[p["date"]]])
            if not row["late"] and row["verified"]:
                scores.append(sc)
                counted.append(row)
        rows.append(row)
    digits = {key: {"hits": sum(1 for r in counted if r[key]), "n": len(counted), "chance": chance}
              for key, chance in (("andar_hit", DIGIT_K / 10), ("bahar_hit", DIGIT_K / 10), ("andar1_hit", 0.1), ("bahar1_hit", 0.1),
                                  ("grid_hit", main.GRID_N / 100), ("top25_hit", main.GRID_N / 100))}
    return {"summary": main._clean(summarize(scores)), "digits": digits, "rows": rows}


def _backtest(ce: CrowdEngine, positions: list[int]) -> tuple[dict, dict, dict | None]:
    """(tested record, coverage, decision) of a market from the walk-forward run."""
    st, P, A, B = ce.st, ce.jodi.P, ce.andar.P, ce.bahar.P
    scores = [shared._score(P[i], A[i], B[i], int(st.vals[i])) for i in positions]
    told, rows = ce.explain(positions[-200:]), []
    for i, sc in list(zip(positions, scores))[-200:][::-1]:
        andar, bahar = shared._digits(A[i]), shared._digits(B[i])
        rows.append({"date": st.dates[i].isoformat(), "actual": int(st.vals[i]),
                     "top10": [int(v) for v in np.argsort(-P[i], kind="stable")[:10]], "andar": andar, "bahar": bahar,
                     **{k: sc[k] for k in ("rank", "hit10", "hit1", "andar_hit", "bahar_hit", "andar1_hit", "bahar1_hit")},
                     "why": why(ce, i, sc, andar, bahar, told[i])})
    ranks = np.array([s["rank"] for s in scores])
    a_ranks = np.array([rank_of(A[i], int(st.vals[i]) // 10) for i in positions])
    b_ranks = np.array([rank_of(B[i], int(st.vals[i]) % 10) for i in positions])
    decision = shared._decision(ranks <= 10)
    if decision:
        decision["text"] = ("Tested edge: Engine 6 ki Top-10 random se behtar sabit hui hai." if decision["verdict"] == "EDGE" else
                            "Insufficient predictive edge: is market me Top-10 random (10%) se behtar sabit nahi hui.")
    return {**shared._summaries(scores), "rows": rows}, shared._coverage(ranks, a_ranks, b_ranks), decision


def _analyse(table, market, preds, now, lock_new, ce, rec, closed, cache, calib) -> tuple[dict, dict | None]:
    sd = SeriesData(table, market)
    meta = config.MARKETS[market]
    base = {"key": market, "name": meta["name"], "short": meta["short"], "result_time": meta["result_time"], "n_results": sd.n,
            "first": sd.dates[0].isoformat() if sd.n else None, "last": sd.dates[-1].isoformat() if sd.n else None}
    positions = [int(i) for i in ce.st.by_market[market] if i >= START]
    if sd.n < main.MIN_DATA or len(positions) < 10:
        return {**base, "ready": False, "reason": f"Engine 6 ko kam se kam {START} results (sab markets) chahiye."}, None
    target = main.next_target_date(market, sd, now)
    locked = next((p for p in preds if p["market"] == market and p["date"] == target.isoformat()), None)
    ready, waiting, deadline = main.lock_status(table, sd, target, now, closed)
    new = None
    if locked is None and lock_new and ready:
        new = locked = make_prediction(ce, sd, target, now)
    wait_info = draft = None
    if locked is None:
        wait_info = {"date": target.isoformat(), "deadline": deadline.isoformat(timespec="minutes"),
                     "for": [config.MARKETS[o]["name"] for o, _ in waiting],
                     "for_times": [config.MARKETS[o]["result_time"] for o, _ in waiting],
                     "for_dates": [d.isoformat() for _, d in waiting]}
        draft = {"market": market, "date": target.isoformat(), "engine": ENGINE6, "draft": True, "test": DRAFT_TEST,
                 "result_time": config.result_datetime(market, target).isoformat(timespec="minutes"), **_list(ce, market, target)}
    backtest, coverage, decision = _backtest(ce, positions)
    return {**base, "ready": True, "closed_days": main.closed_days(sd), "next": locked, "waiting": wait_info, "draft": draft,
            "backtest": backtest, "coverage": coverage, "decision": decision,
            "arrival": main._arrival(market, storage.load_result_rows()),
            "compare": shared._compare(ce, rec, positions, cache),
            "report": analysis(ce, market, target, main.top_n(locked or draft, 100), calib), "live": None}, new


def _future(ce: CrowdEngine, table: dict, closed: dict, now: dt.datetime, lock_new: bool, prev: dict | None) -> dict | None:
    """The lists for the week ahead. They are an extra: if they fail, the locked predictions are still published."""
    try:
        targets = {m: main.next_target_date(m, SeriesData(table, m), now) for m in config.MARKET_KEYS if table[m]}
        return future.update(ce, table, targets, closed, now, lock_new)
    except Exception:
        log.exception("the lists for the week ahead failed; keeping the last ones")
        return prev


def _refresh(prev: dict, now: dt.datetime) -> dict:
    """No new result and nothing to lock: only times and statuses change."""
    for payload in prev["markets"].values():
        for row in (payload.get("live") or {}).get("rows", []):
            if row["status"] == "pending" and now.astimezone(config.IST) > config.result_datetime(
                    payload["key"], dt.date.fromisoformat(row["date"])) + dt.timedelta(days=2):
                row["status"] = "no-result"
    prev["generated_at"] = now.astimezone(config.IST).isoformat(timespec="seconds")
    return prev


def _write(dash: dict) -> None:
    (shared.pattern_dir(ENGINE_6) / "dashboard.json").write_text(
        json.dumps(dash, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def cycle(now: dt.datetime | None = None, lock_new: bool = True) -> dict:
    """One run of Engine 6 on the results already in data/results.csv."""
    now = now or config.now_ist()
    table = storage.load_table()
    preds = shared.load_predictions(ENGINE_6)
    thash = main.table_hash(table)
    out_path = shared.pattern_dir(ENGINE_6) / "dashboard.json"
    prev = json.loads(out_path.read_text(encoding="utf-8")) if out_path.exists() else {}
    if (prev.get("data_hash") == thash and prev.get("code_hash") == CODE_HASH
            and (not lock_new or shared._nothing_to_lock(table, preds, now))):
        _write(_refresh(prev, now))
        return {"generated_at": prev["generated_at"], "fast_path": True, "new_predictions": []}
    ce = CrowdEngine(table)
    rec, closed = recency.Recency(table), main.closed_map(table)
    calib = calibration(ce)
    markets, created, cache = {}, [], {}
    for m in config.MARKET_KEYS:
        markets[m], new = _analyse(table, m, preds, now, lock_new, ce, rec, closed, cache, calib)
        if new is not None:
            shared.append_prediction(new, ENGINE_6)
            preds.append(new)
            created.append(f"{m} {new['date']}")
    for m, payload in markets.items():
        if payload["ready"]:
            payload["live"] = _live(m, preds, table, ce, now)
    dash = main._clean({
        "generated_at": now.astimezone(config.IST).isoformat(timespec="seconds"),
        "engine": ENGINE6, "kind": ENGINE_6.kind, "data_hash": thash, "code_hash": CODE_HASH,
        "primary": config.PRIMARY_MARKET, "history_start": config.HISTORY_START.isoformat(),
        "settings": {"patterns": SIZE, "learned_from": len(ce.st), "block": BLOCK, "start": START},
        "upgrades": UPGRADES, "calibration": calib, "themes": themes(ce),
        "compare_all": shared._compare(ce, rec, list(range(START, len(ce.st))), cache),
        "markets": markets,
        "future": _future(ce, table, closed, now, lock_new, prev.get("future")),
        "results": main.results_table(table),
    })
    _write(dash)
    (shared.pattern_dir(ENGINE_6) / "prediction_history.csv").write_text(main.prediction_history(markets), encoding="utf-8")
    return {"generated_at": dash["generated_at"], "new_predictions": created}
