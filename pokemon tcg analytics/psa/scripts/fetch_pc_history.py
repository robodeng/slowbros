"""
Monthly price history since release from PriceCharting card pages (VGPC.chart_data).

Why: JustTCG only returns 1 year of history and our SV tracking began 2025-04-19, so only
Destined Rivals was observed from launch. PriceCharting's product page chart holds one point
per month back to the card's release — enough for month-by-month launch (retention) curves for
every SV set. No API quota: same page reads as fetch_psa_pop.py, same pace.

chart_data series -> our names (same mapping as the bulk CSV, see _pricecharting.GRADE_COLUMNS):
  used=ungraded, cib=grade_7, new=grade_8, graded=grade_9, boxonly=grade_9_5, manualonly=psa_10
Values are cents; 0 = no price that month (stored as NaN). Each point is dated the 1st of its month.

Usage:  python3 scripts/fetch_pc_history.py SV [SWSH ...]
Output: psa/data/pc_monthly_history.parquet  (card_id, pc_id, era, month, ungraded, grade_7,
        grade_8, grade_9, grade_9_5, psa_10, fetched)  — upserted by card_id; resumable.
"""

import json
import os
import re
import sys
import time
from datetime import date, datetime, timezone

import numpy as np
import pandas as pd
import requests

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _pricecharting import DATA_DIR    # noqa: E402

OUT = os.path.join(DATA_DIR, "pc_monthly_history.parquet")
MAP = os.path.join(DATA_DIR, "pc_card_map.csv")
HEADERS = {"User-Agent": "Mozilla/5.0 (personal collection analytics)"}
DELAY = 2.0
SAVE_EVERY = 50
SERIES = {"used": "ungraded", "cib": "grade_7", "new": "grade_8", "graded": "grade_9",
          "boxonly": "grade_9_5", "manualonly": "psa_10"}
CHART_RE = re.compile(r"VGPC\.chart_data\s*=\s*(\{.*?\});", re.S)


def parse(html):
    m = CHART_RE.search(html)
    if not m:
        return None
    data = json.loads(m.group(1))
    months = {}
    for src, dst in SERIES.items():
        for ts, cents in data.get(src) or []:
            d = datetime.fromtimestamp(ts / 1000, tz=timezone.utc).date().replace(day=1)
            months.setdefault(d, {})[dst] = cents / 100 if cents else np.nan
    return months


def save(rows):
    new = pd.DataFrame(rows)
    if os.path.exists(OUT):
        old = pd.read_parquet(OUT)
        new = pd.concat([old[~old["card_id"].isin(new["card_id"])], new], ignore_index=True)
    new.to_parquet(OUT, index=False)


def main(eras):
    cards = pd.read_csv(MAP)
    cards = cards[cards["era"].isin(eras)].drop_duplicates("card_id")
    done = set(pd.read_parquet(OUT, columns=["card_id"])["card_id"]) if os.path.exists(OUT) else set()
    todo = cards[~cards["card_id"].isin(done)]
    print(f"{len(cards)} cards in {eras}; {len(todo)} to fetch (~{len(todo) * (DELAY + 0.7) / 60:.0f} min)")
    rows, fails, today = [], [], date.today().isoformat()
    sess = requests.Session()
    for n, r in enumerate(todo.itertuples(), 1):
        resp = None
        try:
            resp = sess.get(f"https://www.pricecharting.com/game/{int(r.pc_id)}", headers=HEADERS, timeout=20)
            months = parse(resp.text) if resp.status_code == 200 else None
        except requests.RequestException:
            months = None
        if resp is not None and getattr(resp, "status_code", 200) == 429:
            print("rate limited — waiting 60s"); time.sleep(60)
        if not months:
            fails.append(r.card_id)
        else:
            for d, v in sorted(months.items()):
                rows.append({"card_id": r.card_id, "pc_id": int(r.pc_id), "era": r.era,
                             "month": d.isoformat(), **{c: v.get(c, np.nan) for c in SERIES.values()},
                             "fetched": today})
        if n % SAVE_EVERY == 0 or n == len(todo):
            if rows:
                save(rows)
                rows = []
            print(f"  {n}/{len(todo)} done, {len(fails)} without chart data", flush=True)
        time.sleep(DELAY)
    print(f"Finished: {len(todo) - len(fails)} cards saved, {len(fails)} failed (re-run to retry)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:] or ["SV"]))
