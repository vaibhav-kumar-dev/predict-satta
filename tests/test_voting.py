"""Wrong numbers that websites really showed in Sep-Dec 2026 must not reach the engines again."""
import datetime as dt

import pytest

from satta import config, scraper, storage, voting

SKF, COMPANY, SATTACOM, XPRESS = "satta-king-fast", "satta-company", "sattacom", "satta-xpress"
PRIO = {s["id"]: s["priority"] for s in config.DEFAULT_SOURCES}
D = dt.date


def show(market, date, **by):
    """What each site shows: show("gali", d, skf=1, company=1)."""
    ids = {"skf": SKF, "company": COMPANY, "sattacom": SATTACOM, "xpress": XPRESS}
    return [(ids[k], PRIO[ids[k]], market, date, v) for k, v in by.items()]


def row(market, date, value, source=SKF, seen=""):
    return {"market": market, "date": date.isoformat(), "value": value, "source": source, "fetched_at": seen}


def history(until, arrive=None):
    """40 days of results before `until`; Gali shows up 50-89 min after its official time."""
    out = []
    for k in range(40, 0, -1):
        d = until - dt.timedelta(days=k)
        for i, m in enumerate(config.MARKET_KEYS):
            seen = config.result_datetime(m, d) + dt.timedelta(minutes=(arrive or {}).get(m, 50) + 40 - k)
            out.append(row(m, d, (37 * k + 11 * i) % 100, seen=seen.isoformat()))
    return out


def watch(rows, timeline, market, date, start, end):
    """Fetch every 10 minutes; `timeline` = [(time, what the sites show from then on)]. Returns [(time, stored value)]."""
    pending, stored, now = {}, [], start
    while now <= end:
        shown = [x for t, x in timeline if t <= now][-1:]
        rows, _, changed = voting.merge(rows, shown[0] if shown else [], now.isoformat(), pending, date - dt.timedelta(days=2),
                                        voting.Checks(rows))
        if changed:
            stored.append((now, next(r["value"] for r in rows if (r["market"], r["date"]) == (market, date.isoformat()))))
        now += dt.timedelta(minutes=10)
    return stored, rows, pending


def ist(y, m, d, hh, mm):
    return dt.datetime(y, m, d, hh, mm, tzinfo=config.IST)


def test_a_site_that_did_not_load_keeps_its_vote():
    """Faridabad 19 Oct 2026: whenever the others failed, sattacom's lone 57 replaced the real 72."""
    d = D(2026, 10, 19)
    rows = [row("faridabad", d, 72, f"{COMPANY}+{SKF}+{XPRESS}")]
    rows, _, changed = voting.merge(rows, show("faridabad", d, sattacom=57), "t")
    assert changed == 0 and rows[0]["value"] == 72
    # and a site that changes its mind is counted where it stands now
    rows, _, changed = voting.merge(rows, show("faridabad", d, skf=57, sattacom=57), "t")
    assert changed == 1 and rows[0]["value"] == 57 and rows[0]["source"] == f"{SKF}+{SATTACOM}"


def test_sites_that_copy_each_other_share_one_vote():
    """satta-company and satta-xpress had the same wrong Gali numbers; two votes would beat the real one."""
    d = D(2026, 11, 14)
    rows, conflicts, _ = voting.merge([], show("gali", d, skf=97, company=1, xpress=1), "t")
    assert rows[0]["value"] == 97 and conflicts[0]["chosen"] == 97
    rows, _, _ = voting.merge([], show("gali", d, skf=1, sattacom=97, company=97, xpress=97), "t")
    assert rows[0]["value"] == 97


def test_last_years_number_is_not_a_result():
    """sattacom reuses last year's page: a cell not updated yet shows last year's number."""
    d = D(2026, 10, 19)
    rows = [row("faridabad", D(2025, 10, 19), 57)]
    out, conflicts, changed = voting.merge(rows, show("faridabad", d, sattacom=57), "t")
    assert out == rows and changed == 0 and conflicts == []
    out, _, changed = voting.merge(rows, show("faridabad", d, sattacom=81), "t")   # nor does it ever stand alone
    assert out == rows and changed == 0
    out, _, _ = voting.merge(rows, show("faridabad", d, skf=72, sattacom=72), "t")
    assert out[-1]["value"] == 72 and out[-1]["source"] == f"{SKF}+{SATTACOM}"


@pytest.mark.parametrize("wrong", ["yesterday", "ghaziabad", "other"])
def test_number_shown_before_the_result_is_out_is_not_used(wrong):
    """Gali 3 / 11 Oct 2026: 01 (yesterday's) and 46 (Ghaziabad's) stood for 1.5-2 hours, then 68 / 40 came."""
    d = D(2026, 10, 11)
    rows = history(d) + [row("ghaziabad", d, 46)]
    bad = {"yesterday": next(r["value"] for r in rows if r["market"] == "gali" and r["date"] == "2026-10-10"),
           "ghaziabad": 46, "other": 48}[wrong]
    real = 40
    late = ist(2026, 10, 12, 1, 36) if wrong != "other" else ist(2026, 10, 12, 0, 38)
    stored, rows, pending = watch(rows, [(ist(2026, 10, 11, 23, 34), show("gali", d, skf=bad)), (late, show("gali", d, skf=real))],
                                  "gali", d, ist(2026, 10, 11, 23, 34), ist(2026, 10, 12, 4, 0))
    assert [v for _, v in stored] == [real] and pending == {}
    assert stored[0][0] <= late + dt.timedelta(minutes=41)
    # the stored time is when the site first showed it
    assert dt.datetime.fromisoformat(rows[-1]["fetched_at"]) <= late + dt.timedelta(minutes=10)


def test_a_normal_result_is_used_quickly():
    d = D(2026, 10, 11)
    # two independent sites: at once
    t = ist(2026, 10, 12, 0, 24)
    stored, _, _ = watch(history(d), [(t, show("gali", d, skf=40, company=40))], "gali", d, t, t + dt.timedelta(hours=1))
    assert stored == [(t, 40)]
    # one site: after it stood 30 minutes; it is waiting (and shown as such) until then
    stored, _, _ = watch(history(d), [(t, show("gali", d, skf=40))], "gali", d, t, t + dt.timedelta(hours=1))
    assert stored == [(t + dt.timedelta(minutes=30), 40)]
    _, _, pending = watch(history(d), [(t, show("gali", d, skf=40))], "gali", d, t, t)
    assert pending == {"gali|2026-10-11": {"value": 40, "source": SKF, "first_seen": t.isoformat()}}
    # Ghaziabad, with Gali's lock less than 90 minutes away: the second sighting is enough
    t = ist(2026, 10, 11, 22, 24)
    stored, _, _ = watch(history(d), [(t, show("ghaziabad", d, skf=5))], "ghaziabad", d, t, t + dt.timedelta(hours=1))
    assert stored == [(t + dt.timedelta(minutes=10), 5)]


def test_no_result_on_a_day_the_market_is_closed():
    """Faridabad 30 Sep / 30 Nov 2026: the site repeated the day before; 31 Jul: only one site had a number."""
    rows = []
    for k in range(200):
        d = D(2026, 5, 1) + dt.timedelta(days=k)
        if (d + dt.timedelta(days=1)).day != 1:
            rows.append(row("faridabad", d, (7 * k) % 100, f"{SKF}+{COMPANY}"))
    closed, before = D(2026, 11, 30), D(2026, 11, 29)
    rows.append(row("faridabad", before, 69))
    now = ist(2026, 11, 30, 23, 0)
    for shown in (dict(skf=69), dict(skf=69, company=69), dict(company=5, xpress=5)):
        pending = {}
        out, _, changed = voting.merge(rows, show("faridabad", closed, **shown), now.isoformat(), pending,
                                       before, voting.Checks(rows))
        assert changed == 0 and pending == {}
        assert voting.drop_phantoms(rows + [row("faridabad", closed, 69, SKF)])[0] == rows
    # two independent sites with a new number: the market really was open
    out, _, changed = voting.merge(rows, show("faridabad", closed, skf=5, company=5), now.isoformat(), {}, before,
                                   voting.Checks(rows))
    assert changed == 1 and voting.drop_phantoms(out)[0] == out


def test_pages_of_a_source():
    src = next(s for s in config.DEFAULT_SOURCES if s["id"] == COMPANY)
    pages = list(scraper._pages(src, D(2025, 12, 20), D(2026, 1, 20)))
    assert (2026, None, "disawar", "https://satta-company.com/desawar-chart-2026.php") in pages and len(pages) == 8
    assert not any("ghaziabad" in s.get("markets", {}) for s in config.DEFAULT_SOURCES if s["id"] == SATTACOM)
    month = list(scraper._pages(config.DEFAULT_SOURCES[0], D(2026, 11, 20), D(2026, 12, 2)))
    assert [p[:3] for p in month] == [(2026, 11, None), (2026, 12, None)]


def test_sync_rechecks_the_whole_history_once_when_the_sources_change(data_dir, monkeypatch):
    d, now = D(2024, 9, 24), ist(2026, 12, 24, 12, 0)
    rows = [row(m, now.date() - dt.timedelta(days=k), (k + 7 * i) % 100) for i, m in enumerate(config.MARKET_KEYS) for k in range(3, 9)]
    storage.save_result_rows(rows + [row("faridabad", d, 32, f"{COMPANY}+{XPRESS}")])
    starts = []

    def fetch(start, end, now=None):
        starts.append(start)
        return show("faridabad", d, skf=12, company=12, xpress=12) if start <= d else [], []
    monkeypatch.setattr(scraper, "fetch_all", fetch)
    monkeypatch.setattr(config, "HISTORY_START", D(2024, 9, 1))
    assert scraper.sync(now=now)["new_or_changed"] == 1
    assert storage.load_table()["faridabad"][d] == 12
    scraper.sync(now=now + dt.timedelta(hours=1))
    assert starts[0] == D(2024, 9, 1) and starts[1] > D(2026, 11, 1)
