"""Engine 6: no look-ahead, no edge where there is none, and the lock -> score loop on its own files."""
import datetime as dt
import json
import random

import numpy as np

from satta import config, storage
from satta.crowd import engine as C
from satta.crowd import report as R
from satta.crowd import service as S
from satta.pattern import service as shared

from .conftest import synthetic_rows, write_results

ORDER = sorted(config.MARKET_KEYS, key=lambda m: config.MARKETS[m]["result_time"])


def at(y, m, d, hh, mm=0):
    return dt.datetime(y, m, d, hh, mm, tzinfo=config.IST)


def random_table(days, seed=5, avoid_followers=False):
    """Random results; with avoid_followers a number that came the day after X before never follows X again."""
    rnd = random.Random(seed)
    table = {m: {} for m in config.MARKET_KEYS}
    after = {x: set() for x in range(100)}
    for k in range(days):
        d = dt.date(2025, 1, 1) + dt.timedelta(days=k)
        for m in ORDER:
            x = table[m].get(d - dt.timedelta(days=1))
            free = [v for v in range(100) if not avoid_followers or x is None or v not in after[x]] or range(100)
            table[m][d] = rnd.choice(list(free))
        for m in ORDER:
            x = table[m].get(d - dt.timedelta(days=1))
            if x is not None:
                after[x].add(table[m][d])
    return table


def top10_rate(ce, start):
    P, y = ce.jodi.P[start:], ce.jodi.y[start:]
    return float(np.mean([v in np.argsort(-p, kind="stable")[:10] for p, v in zip(P, y)]))


def test_a_prediction_never_uses_its_own_or_a_later_result():
    table = random_table(110)
    whole = C.CrowdEngine(table)
    keys = list(zip(whole.st.dates, whole.st.markets))
    for i in (173, 260, 351):                             # inside a learning block, not at its edge
        later = {m: dict(v) for m, v in table.items()}
        for d, m in keys[i:]:
            later[m][d] = (later[m][d] * 7 + 13) % 100
        other = C.CrowdEngine(later)
        assert np.array_equal(whole.jodi.P[:i + 1], other.jodi.P[:i + 1])
        # the live prediction of draw i, made when only the results before it exist
        before = {m: {d: v for d, v in s.items() if (d, m) in set(keys[:i])} for m, s in table.items()}
        live = C.CrowdEngine(before)
        d, m = keys[i]
        assert live.next(m, d)["position"] == i
        assert np.allclose(live._draw(m, d)[1], whole._draw(m, d)[1])


def test_learns_what_the_crowd_effect_is_worth():
    ce = C.CrowdEngine(random_table(420, avoid_followers=True))
    assert top10_rate(ce, 800) > 0.115                    # numbers that never followed X carry the result
    told = next(t for t in R.themes(ce) if t["key"] == "follow")["rows"][0]
    assert told["ratio"] < 0.5
    assert ce.next("gali", dt.date(2026, 2, 25))["jodi"].sum() > 0.999


def test_no_fake_edge_on_random_results():
    rates = [top10_rate(C.CrowdEngine(random_table(400, seed=s)), 400) for s in (1, 2, 3)]
    assert 0.08 < np.mean(rates) < 0.12                   # 3,600 random draws: 10 % +- 2 %


def test_engine6_locks_scores_and_explains_in_its_own_files(data_dir):
    rows = synthetic_rows(140)                            # 2026-01-01 .. 2026-05-20, 560 draws
    write_results(data_dir / "results.csv", rows)
    out = S.cycle(now=at(2026, 5, 21, 1))                 # Disawar 21 May: all of last night is in
    assert out["new_predictions"] == ["disawar 2026-05-21"]
    assert storage.load_predictions() == [] and not (data_dir / "pattern").exists() and not (data_dir / "engine5").exists()
    p = shared.load_predictions(S.ENGINE_6)[0]
    assert p["engine"] == "6.0" and shared.verify(p) and len(p["top10"]) == 10 and len(p["andar"]) == len(p["bahar"]) == 5
    assert not shared.verify(dict(p, dist=p["dist"][::-1]))
    dash = json.loads((data_dir / "engine6" / "dashboard.json").read_text())
    dis, far = dash["markets"]["disawar"], dash["markets"]["faridabad"]
    assert [c["number"] for c in dis["report"]["top"][:10]] == [v for v, _ in p["top10"]] and dis["draft"] is None
    assert len({c["number"] for c in dis["report"]["top"]} | {c["number"] for c in dis["report"]["avoid"]}) == 35
    # a market whose list is not locked shows a draft, which is not stored anywhere
    assert far["next"] is None and far["draft"]["draft"] and len(far["draft"]["top10"]) == 10
    assert far["waiting"]["for"] == ["Disawar"] and len(shared.load_predictions(S.ENGINE_6)) == 1

    actual = p["top10"][0][0]
    rows.append({"market": "disawar", "date": "2026-05-21", "value": actual, "source": "t", "fetched_at": ""})
    write_results(data_dir / "results.csv", rows)
    assert S.cycle(now=at(2026, 5, 21, 6))["new_predictions"] == ["faridabad 2026-05-21"]
    dash = json.loads((data_dir / "engine6" / "dashboard.json").read_text())
    row = dash["markets"]["disawar"]["live"]["rows"][0]
    assert row["status"] == "hit" and row["rank"] == 1 and row["verified"] and row["top25_hit"]
    assert row["why"][0].startswith("✔ HIT") and row["why"][-1].startswith("Is result se seekha")
    assert dash["markets"]["disawar"]["live"]["summary"]["n"] == 1
    assert sum(b["hits"] for b in dash["calibration"]["buckets"]) == dash["calibration"]["draws"] == 561 - S.START
    assert (data_dir / "engine6" / "prediction_history.csv").read_text().count("\n") == 3
    assert S.cycle(now=at(2026, 5, 21, 7)).get("fast_path") is True
