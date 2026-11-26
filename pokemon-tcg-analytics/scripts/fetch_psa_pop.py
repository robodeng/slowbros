"""
PSA population + gem rate for every card we track, read from each card's
PriceCharting page (the pop report is not in their API). PriceCharting refreshes
pop counts roughly monthly, so this walks the universe in rolling batches rather
than hitting every page every day:

  - each run fetches the BATCH cards whose pop was checked longest ago
  - ~1,550 cards / 300 per run  ->  every card re-checked about every 5 days
  - a row is appended to psa_pop_history.parquet only when the counts changed,
    so the history is a clean series of census updates

Gem rate = PSA 10 / total PSA graded.  Needs fetch_pricecharting_daily.py to have
run first (it writes pc_card_map.csv).
"""

import json
import os
import re
import sys
import time
from datetime import date

import pandas as pd
import requests

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _pricecharting import DATA_DIR, MAP_CSV, POP_PARQ

BATCH = int(os.environ.get("PSA_POP_BATCH", 300))
DELAY = 2.0                                    # seconds between page requests
CHECK_LOG = os.path.join(DATA_DIR, "psa_pop_last_checked.csv")
POP_RE = re.compile(r"pop_data\s*=\s*(\{.*?\});")
HEADERS = {"User-Agent": "Mozilla/5.0 (personal collection analytics)"}


def fetch_pop(pc_id):
    r = requests.get(f"https://www.pricecharting.com/game/{pc_id}", headers=HEADERS, timeout=20)
    r.raise_for_status()
    m = POP_RE.search(r.text)
    if not m:
        return None
    psa = json.loads(m.group(1)).get("psa") or []
    if len(psa) != 10:
        return None
    return psa                                  # counts for PSA 1..10


def main():
    today = date.today().isoformat()
    cards = pd.read_csv(MAP_CSV)
    checked = pd.read_csv(CHECK_LOG) if os.path.exists(CHECK_LOG) else pd.DataFrame(columns=["card_id", "checked"])
    cards = cards.merge(checked, on="card_id", how="left")
    cards = cards[cards["checked"].fillna("") != today]
    todo = cards.sort_values("checked", na_position="first").head(BATCH)

    hist = pd.read_parquet(POP_PARQ) if os.path.exists(POP_PARQ) else pd.DataFrame()
    latest = {}
    if len(hist):
        for cid, g in hist.sort_values("date").groupby("card_id"):
            latest[cid] = g.iloc[-1][[f"psa_{i}" for i in range(1, 11)]].tolist()

    new_rows, done, errors = [], [], 0
    for _, c in todo.iterrows():
        try:
            psa = fetch_pop(int(c["pc_id"]))
        except requests.RequestException as e:
            errors += 1
            print(f"  [err] {c['pc_name']}: {e}")
            if errors >= 10:
                print("Too many errors — stopping this batch early.")
                break
            time.sleep(DELAY * 3)
            continue
        done.append(c["card_id"])
        if psa is not None and latest.get(c["card_id"]) != psa:
            total = sum(psa)
            new_rows.append({
                "date": today, "card_id": c["card_id"], "era": c["era"],
                "pc_id": int(c["pc_id"]), "pc_name": c["pc_name"], "pc_set": c["pc_set"],
                **{f"psa_{i+1}": n for i, n in enumerate(psa)},
                "psa_total": total,
                "gem_rate": psa[9] / total if total else None,      # PSA 10 share
                "psa_9_plus_rate": (psa[8] + psa[9]) / total if total else None,
            })
        time.sleep(DELAY)

    if new_rows:
        hist = pd.concat([hist, pd.DataFrame(new_rows)], ignore_index=True)
        hist.to_parquet(POP_PARQ, index=False)

    checked = checked[~checked["card_id"].isin(done)]
    checked = pd.concat([checked, pd.DataFrame({"card_id": done, "checked": today})], ignore_index=True)
    checked.to_csv(CHECK_LOG, index=False)

    print(f"PSA pop {today}: checked {len(done)}/{len(todo)}, "
          f"{len(new_rows)} new/changed census rows, {errors} errors")
    # A few page errors are fine (picked up next run); a batch that got nothing is a failure.
    if todo.shape[0] and not done:
        sys.exit(1)


if __name__ == "__main__":
    main()
