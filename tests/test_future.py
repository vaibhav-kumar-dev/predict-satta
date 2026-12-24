"""Engine 6's lists for the week ahead: no look-ahead, written once, scored by how early they were made."""
import datetime as dt
import json

import numpy as np

from satta import config, storage
from satta.__main__ import main
from satta.crowd import engine as C
from satta.crowd import future as F
from satta.crowd import service as S

from .conftest import synthetic_rows, write_results
from .test_crowd import at, random_table


def test_a_past_list_knows_only_the_results_of_its_day():
    table = random_table(120)
    ce = C.CrowdEngine(table)
    for draw, ahead in ((301, 2), (366, 4), (423, 7)):
        market, date = ce.st.markets[draw], ce.st.dates[draw]
        made = date - dt.timedelta(days=ahead)                           # right after this market's result of that day
        slot = config.MARKETS[market]["result_time"]
        known = {m: {d: v for d, v in s.items() if d < made or (d == made and config.MARKETS[m]["result_time"] <= slot)}
                 for m, s in table.items()}
        small = C.CrowdEngine(known)
        then = F._weigh(small._draw(market, date)[1], small._w[len(small.st) // C.BLOCK])
        assert np.array_equal(F.past_list(ce, draw, ahead), then)
    # looking back leaves the chart as it was
    fresh = C.CrowdEngine(table).chart
    assert all(np.array_equal(getattr(ce.chart, k), getattr(fresh, k)) for k in ("G", "count", "last"))


def test_the_test_finds_nothing_in_random_numbers():
    ce = C.CrowdEngine(random_table(400, seed=4))
    r = np.concatenate([F.measure(ce, h, start=400) for h in (2, 5)])
    assert len(r) > 2300 and 0.08 < (r[:, 1] <= 10).mean() < 0.12 and 0.21 < (r[:, 1] <= 25).mean() < 0.29


def test_coming_days_skip_the_next_draw_and_closed_days():
    d = lambda day, month=12: dt.date(2026, month, day)
    assert F.coming(d(23), d(24), ["month_end"]) == [d(k) for k in range(25, 31)]
    assert F.coming(d(29), d(30), ["month_end"]) == [dt.date(2027, 1, k) for k in (1, 2, 3, 4, 5)]   # 31 Dec: closed
    assert F.coming(d(10), d(17), []) == []                              # no result for a week: nothing to go by


def test_lists_are_written_once_and_scored_by_distance(data_dir, capsys):
    rows = synthetic_rows(140)                                           # until 20 May 2026, 560 draws
    write_results(data_dir / "results.csv", rows)
    S.cycle(now=at(2026, 5, 21, 1))
    first = F.load()
    assert len(first) == 24 and {x["ahead"] for x in first} == {2, 3, 4, 5, 6, 7}
    assert all(x["hash"] == F.fingerprint(x) and sorted(F.order(x)) == list(range(100)) for x in first)
    week = json.loads((data_dir / "engine6" / "dashboard.json").read_text())["future"]["week"]
    assert [x["date"] for x in week["faridabad"]] == [f"2026-05-{k}" for k in range(22, 28)]

    # Disawar's result: only Disawar gets new lists, the old ones stay as they are
    rows.append({"market": "disawar", "date": "2026-05-21", "value": 7, "source": "t", "fetched_at": ""})
    write_results(data_dir / "results.csv", rows)
    S.cycle(now=at(2026, 5, 21, 6))
    second = F.load()
    assert second[:24] == first and {x["market"] for x in second[24:]} == {"disawar"} and len(second) == 30
    assert S.cycle(now=at(2026, 5, 21, 7)).get("fast_path") and len(F.load()) == 30

    # 22 May: scored with the lists made two days and one day earlier; a changed list does not count
    mine = {x["ahead"]: x for x in second if x["market"] == "disawar" and x["date"] == "2026-05-22"}
    assert set(mine) == {2}                                              # 21 May's own lists start at 23 May
    actual = F.order(mine[2])[3]
    table = storage.load_table()
    table["disawar"][dt.date(2026, 5, 22)] = actual
    rec = F.record(second, table)
    assert rec["by_ahead"]["2"]["n"] == rec["by_ahead"]["2"]["top10"] == 1
    assert rec["days"] == [{"date": "2026-05-22", "market": "disawar", "actual": actual, "ranks": {"2": 4}}]
    forged = [dict(x, order=x["order"][::-1]) if x is mine[2] else x for x in second]
    assert F.record(forged, table)["days"] == []
    (data_dir / "engine6" / "future.jsonl").write_text("".join(json.dumps(x) + "\n" for x in forged))
    main(["verify"])
    said = capsys.readouterr().out
    assert "Engine 6: 2 locked predictions, 2 verified, 0 tampered" in said
    assert "Engine 6, agle 7 din: 30 locked predictions, 29 verified, 1 tampered\n  TAMPERED: disawar 2026-05-22" in said


def test_a_failure_leaves_the_locked_predictions_alone(data_dir, monkeypatch):
    write_results(data_dir / "results.csv", synthetic_rows(130))
    monkeypatch.setattr(F, "make_list", lambda *a: 1 / 0)
    assert S.cycle(now=at(2026, 5, 11, 1))["new_predictions"] == ["disawar 2026-05-11"]
    assert json.loads((data_dir / "engine6" / "dashboard.json").read_text())["future"] is None
