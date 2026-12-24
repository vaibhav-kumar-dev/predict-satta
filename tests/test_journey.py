"""The journey joins the engines' published files; it must never mix test, late and live results."""
import asyncio
import datetime as dt
import json

import pytest

from satta import config, journey

NOW = dt.datetime(2026, 12, 24, 13, 0, tzinfo=config.IST)


def listed(date, top, **extra):
    return {"date": date, "created_at": f"{date}T05:30:00+05:30", "top10": [[v, 0.02] for v in top],
            "andar": [[d, 0.1] for d in (1, 2, 3, 4, 5)], "bahar": [[d, 0.1] for d in (6, 7, 8, 9, 0)], **extra}


def result(date, rank, actual=22, **extra):
    return {"date": date, "actual": actual, "rank": rank, "andar_hit": rank < 40, "bahar_hit": False, "top25_hit": rank <= 25,
            "status": "hit" if rank <= 10 else "miss", "verified": True, "late": False, **extra}


def coverage(top10):
    return {"days": 100, "jodi": [{"n": 10, "tested": top10}, {"n": 25, "tested": 0.3}],
            "andar": [{"k": 5, "tested": 0.5}], "bahar": [{"k": 5, "tested": 0.5}]}


def publish(folder, markets, **extra):
    d = config.DATA_DIR / folder
    d.mkdir(parents=True, exist_ok=True)
    (d / "dashboard.json").write_text(json.dumps({"markets": markets, **extra}), encoding="utf-8")


@pytest.fixture
def engines(data_dir):
    publish("", {
        "faridabad": {"next": listed("2026-12-24", range(10)), "coverage": coverage(0.10),
                      "live": {"rows": [result("2026-12-23", 4), result("2026-12-22", 50), result("2026-12-21", 1, late=True),
                                        {"date": "2026-12-24", "actual": None, "status": "pending", "verified": True, "late": False}]}},
        "gali": {"next": None, "waiting": {"date": "2026-12-24", "for": ["Faridabad", "Ghaziabad"]}, "coverage": coverage(0.14), "live": {"rows": []}},
    }, sync={"waiting_confirmation": {"faridabad|2026-12-24": {"value": 7, "source": "x", "first_seen": "2026-12-24T12:50:00+05:30"}}})
    publish("pattern", {"faridabad": {"next": listed("2026-12-24", range(5, 15)), "live": {"rows": []}}})
    publish("engine6", {
        "faridabad": {"next": listed("2026-12-24", range(8, 18)), "coverage": coverage(0.16),
                      "live": {"rows": [result("2026-12-23", 30)]},
                      "backtest": {"rows": [result("2026-12-23", 2), result("2026-12-22", 3), result("2025-01-01", 9)]}},
        "gali": {"next": None, "draft": listed("2026-12-24", range(20, 30), draft=True),
                 "waiting": {"date": "2026-12-24", "for": ["Faridabad", "Ghaziabad"]}, "live": {"rows": []}},
    })
    return journey.build(NOW)


def test_next_lists_side_by_side(engines):
    faridabad, gali = engines["next"]
    assert [faridabad["market"], gali["market"]] == ["faridabad", "gali"]       # in the order the results come
    assert {k: v["state"] for k, v in faridabad["lists"].items()} == {"main": "locked", "pattern": "locked", "engine6": "locked"}
    assert faridabad["common"] == [[8, ["main", "pattern", "engine6"]], [9, ["main", "pattern", "engine6"]]]
    assert {k: v["state"] for k, v in gali["lists"].items()} == {"engine6": "draft"}
    assert gali["waiting_for"] == ["Faridabad", "Ghaziabad"] and gali["common"] == []


def test_future_lists_start_after_the_next_draw(data_dir):
    far = lambda *dates: [{"date": d, "ahead": 2, "top25": list(range(25))} for d in dates]
    publish("engine6", {"faridabad": {"next": listed("2026-12-24", range(10)), "live": {"rows": []}},
                        "gali": {"next": listed("2026-12-30", range(10)), "live": {"rows": []}}},
            future={"week": {"faridabad": far("2026-12-24", "2026-12-25", "2026-12-26"), "gali": far("2026-12-29")}, "test": {"draws": 9}, "record": {}})
    fut = journey.build(NOW)["future"]
    assert [x["date"] for x in fut["week"]["faridabad"]] == ["2026-12-25", "2026-12-26"]
    assert "gali" not in fut["week"] and fut["test"] == {"draws": 9}


def test_live_record_counts_only_lists_locked_in_time(engines):
    by = {e["kind"]: e for e in engines["engines"]}
    assert engines["future"] is None                                            # an Engine 6 without lists for the week ahead
    assert set(by) == {"main", "pattern", "engine6"}                            # engine5 has published nothing
    assert (by["main"]["live"]["n"], by["main"]["live"]["top10"]) == (2, 1)     # the late one and the pending one do not count
    assert (by["engine6"]["live"]["n"], by["engine6"]["live"]["top10"]) == (1, 0)   # its test results do not count either
    assert by["main"]["tested"]["top10"] == 0.12 and by["pattern"]["tested"] is None


def test_days_mark_test_and_late_results(engines):
    days = {d["date"]: d["by"] for d in engines["days"]}
    assert list(days) == ["2026-12-23", "2026-12-22", "2026-12-21"]             # newest first; no day without a live list
    assert days["2026-12-23"]["engine6"] == {"rank": 30, "andar": True, "bahar": False}         # live wins over the test
    assert days["2026-12-22"]["engine6"]["test"] and days["2026-12-21"]["main"]["late"]


def test_unconfirmed_number_and_file(engines):
    assert engines["unconfirmed"] == [{"market": "faridabad", "date": "2026-12-24", "value": 7, "seen": "2026-12-24T12:50:00+05:30"}]
    assert json.loads((config.DATA_DIR / "journey.json").read_text(encoding="utf-8")) == engines


def test_works_before_any_engine_ran(data_dir):
    out = journey.build(NOW)
    assert out["engines"] == out["next"] == out["days"] == out["unconfirmed"] == [] and out["mistakes"]


def test_server_serves_engine6_and_the_journey(engines):
    from satta import api

    assert asyncio.run(api.journey_json()).path == config.DATA_DIR / "journey.json"
    assert asyncio.run(api.upgraded_dashboard("engine6")).path == config.DATA_DIR / "engine6" / "dashboard.json"
    with pytest.raises(api.HTTPException):
        asyncio.run(api.upgraded_dashboard("engine7"))


def test_one_broken_engine_does_not_stop_the_others(data_dir, monkeypatch):
    from satta import api
    from satta.crowd import service as crowd
    from satta.pattern import service as pattern

    ran = []
    monkeypatch.setattr(pattern, "cycle", lambda fl: ran.append(fl.kind))
    monkeypatch.setattr(crowd, "cycle", lambda: 1 / 0)
    monkeypatch.setattr(journey, "build", lambda: ran.append("journey"))
    api._run_upgraded()
    assert ran == ["pattern", "engine5", "journey"]
