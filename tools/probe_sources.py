"""Which other result sites have charts for a market? (run it where the sites are reachable, e.g. GitHub Actions)

Opens each site's known Faridabad chart and home page, collects the links that name another
market, adds a few guessed URLs, reads every chart found and compares it with data/results.csv.
Nothing is written: a good source is then added by hand to satta/config.py.

    python tools/probe_sources.py [year]     look for charts
    python tools/probe_sources.py --dump     print every value the known charts show since 2021
"""

from __future__ import annotations

import calendar
import datetime as dt
import re
import sys
from pathlib import Path
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from satta import config, scraper, storage  # noqa: E402

SITES = {
    "satta-company": ("https://satta-company.com/", "{name}-chart-{year}.php"),
    "sattacom": ("https://www.sattacom.in/", "satta-king-record-chart-{name}-{year}.php"),
    "satta-xpress": ("https://satta-xpress.com/", "{name}-chart-{year}.php"),
}
NAMES = {
    "disawar": ["desawar", "disawar", "desawer", "disawer", "dishawar"],
    "ghaziabad": ["ghaziabad", "gaziabad", "ghaziyabad"],
    "gali": ["gali"],
}
WORDS = {"disawar": r"d[ie]s+h?aw[ae]r", "ghaziabad": r"g(h)?azi(y)?abad", "gali": r"\bgali\b"}


# charts found so far: site -> market -> name in its URL
KNOWN = {
    "satta-company": {"faridabad": "faridabad", "disawar": "desawar", "ghaziabad": "ghaziabad", "gali": "gali"},
    "sattacom": {"faridabad": "faridabad", "disawar": "desawar", "gali": "gali"},
    "satta-xpress": {"faridabad": "faridabad", "disawar": "desawar", "ghaziabad": "ghaziabad", "gali": "gali"},
}


def dump() -> None:
    """One line per site, market and year: MMDDVV for every value ('*' = shown before its result time)."""
    now, session = config.now_ist(), requests.Session()
    pages = [(site, m, year, urljoin(SITES[site][0], SITES[site][1].format(name=name, year=year)))
             for site, names in KNOWN.items() for m, name in names.items()
             for year in range(config.HISTORY_START.year, now.year + 1)]
    monthly = config.DEFAULT_SOURCES[0]
    pages += [(monthly["id"], None, (y, mo), monthly["url"].format(year=y, mm=f"{mo:02d}", m=mo, month_name=calendar.month_name[mo]))
              for y, mo in scraper._months_between(config.HISTORY_START, now.date())]
    for site, market, when, url in pages:
        html, state = scraper._get(url, session, tries=2)
        year, month = when if isinstance(when, tuple) else (when, None)
        got = scraper.parse_html(html, year=year, month=month, market=market) if html else []
        for m in ([market] if market else config.MARKET_KEYS):
            vals = sorted((d, v) for k, d, v in got if k == m and d.year == year and (month is None or d.month == month))
            print(f"DUMP|{site}|{m}|{year}|{state}|" + " ".join(
                f"{d:%m%d}{v:02d}" + ("*" if now < config.result_datetime(m, d) else "") for d, v in vals), flush=True)


def main() -> None:
    if "--dump" in sys.argv:
        return dump()
    year = int(sys.argv[1]) if len(sys.argv) > 1 else config.now_ist().year
    table, now, session = storage.load_table(), config.now_ist(), requests.Session()
    for site, (root, pattern) in SITES.items():
        urls: dict[str, set[str]] = {m: {urljoin(root, pattern.format(name=n, year=year)) for n in names}
                                     for m, names in NAMES.items()}
        for page in (root, urljoin(root, pattern.format(name="faridabad", year=year))):
            html, state = scraper._get(page, session, tries=2)
            print(f"[{site}] {page}: {state}", flush=True)
            for a in BeautifulSoup(html or "", "html.parser").find_all("a", href=True):
                text = f"{a['href']} {a.get_text(' ', strip=True)}".lower().replace("-", " ").replace("_", " ")
                named = [m for m, rx in WORDS.items() if re.search(rx, text)]
                if len(named) == 1 and ("chart" in text or "record" in text or str(year) in text):
                    urls[named[0]].add(urljoin(page, a["href"]))
        for market, found in urls.items():
            for url in sorted(found)[:14]:
                html, state = scraper._get(url, session, tries=1)
                if html is None:
                    print(f"  {market:10} {state:8} {url}", flush=True)
                    continue
                got = [t for t in scraper.parse_html(html, year=year, market=market) if t[1].year == year]
                got, dropped = scraper.sanitize(got, now)
                have = {d: v for _, d, v in got}
                fit = []
                for shift in (0, 1, -1):
                    both = [d for d in have if d + dt.timedelta(days=shift) in table[market]]
                    fit.append(f"{sum(have[d] == table[market][d + dt.timedelta(days=shift)] for d in both)}/{len(both)}")
                last = max(have) if have else None
                print(f"  {market:10} ok       {url}\n             values {len(have)}, agree same day {fit[0]}, +1 day {fit[1]}, "
                      f"-1 day {fit[2]}, last {last} = {have.get(last)}, dropped {dropped}", flush=True)
                wrong = sorted(d for d in have if d in table[market] and have[d] != table[market][d])
                if wrong and fit[0].split("/")[0] != "0":
                    print("             differs:", ", ".join(f"{d} {have[d]:02d} (stored {table[market][d]:02d})" for d in wrong[-8:]))


if __name__ == "__main__":
    main()
