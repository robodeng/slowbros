"""
Backfill daily history for SV/ME cards whose local history starts well after it
could (sets added to tracking late, e.g. White Flare / Black Bolt: released
2025-07, history only from 2026-04-14).

The set-level fetch only returns ~180 days, so this asks for each gap card BY ID
with a 1-year window (batch POST /cards, 20 per request — see memory note on the
JustTCG history quirk) and appends any missing days to sir_history_cache.parquet.

A card is a "gap card" when its first local price is more than GAP_DAYS after the
earliest day the API could still give us (max(set release, today - 360d)).
Idempotent: once filled, nothing qualifies and the script makes no requests.
"""

import os
import sys
import time
from datetime import datetime, timedelta, timezone

import pandas as pd
import requests

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from fetch_sir_incremental import (HEADERS, BASE_URL, HISTORY_PARQUET, SET_RELEASE_TS,  # noqa: E402
                                   build_history_rows)

GAP_DAYS = 14
API_WINDOW_DAYS = 360
BATCH = 20


def gap_cards(hist):
    today = datetime.now(timezone.utc).date()
    earliest_api = today - timedelta(days=API_WINDOW_DAYS)
    first = hist.groupby(["card_id", "set_id", "printing"])["date"].min().reset_index()
    first["first"] = pd.to_datetime(first["date"]).dt.date
    first["could_start"] = [
        max(earliest_api, datetime.fromtimestamp(SET_RELEASE_TS[s], tz=timezone.utc).date())
        if s in SET_RELEASE_TS else earliest_api
        for s in first["set_id"]
    ]
    gaps = first[(first["first"] - first["could_start"]).apply(lambda d: d.days) > GAP_DAYS]
    return gaps


def main():
    hist = pd.read_parquet(HISTORY_PARQUET)
    nm = hist[hist["condition"] == "Near Mint"]
    gaps = gap_cards(nm)
    if gaps.empty:
        print("Backfill: no cards with missing early history.")
        return
    print(f"Backfill: {len(gaps)} cards with missing early history, by set: "
          f"{gaps['set_id'].value_counts().to_dict()}")

    existing = set(zip(hist["card_id"], hist["condition"], hist["printing"], hist["date"]))
    fetched_date = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    rows, items = [], gaps.to_dict("records")
    for i in range(0, len(items), BATCH):
        body = [{"cardId": c["card_id"], "condition": "NM", "printing": c["printing"],
                 "priceHistoryDuration": "1y"} for c in items[i:i + BATCH]]
        r = requests.post(f"{BASE_URL}/cards", headers=HEADERS, json=body,
                          params={"priceHistoryDuration": "1y"}, timeout=60)
        if r.status_code != 200:
            print(f"  batch {i // BATCH + 1}: HTTP {r.status_code} {r.text[:200]}")
            if r.status_code == 429 or "LIMIT" in r.text:
                break
            continue
        for card in r.json().get("data", []):
            rows += build_history_rows(card, SET_RELEASE_TS.get(card.get("set")), fetched_date, existing)
        print(f"  batch {i // BATCH + 1}/{-(-len(items) // BATCH)}: {len(rows):,} new rows so far")
        time.sleep(0.8)

    if rows:
        new = pd.DataFrame(rows)
        combined = pd.concat([hist, new], ignore_index=True).drop_duplicates(
            ["card_id", "condition", "printing", "date"], keep="first")
        combined.to_parquet(HISTORY_PARQUET, index=False)
        print(f"Backfill: appended {len(combined) - len(hist):,} rows; "
              f"earliest date now {new['date'].min()} for these cards")
    else:
        print("Backfill: no new rows returned.")


if __name__ == "__main__":
    main()
