"""
Fetch TCGPlayer IDs for all SIR/IR cards in the history cache.
Writes data/card_metadata.csv: card_id, tcgplayer_id, tcgplayer_sku_id (NM Holofoil)
Costs 1 API call per set (~18 calls total).
"""

import os
import json
import time
import requests
import pandas as pd
from dotenv import load_dotenv

load_dotenv()
API_KEY  = os.environ["JUSTTCG_API_KEY"]
BASE_URL = "https://api.justtcg.com/v1"
HEADERS  = {"x-api-key": API_KEY}
TARGET_RARITIES = {"Special Illustration Rare", "Illustration Rare"}

DATA_DIR  = os.path.join(os.path.dirname(__file__), "..", "data")
CACHE_CSV = os.path.join(DATA_DIR, "sir_history_cache.parquet")
OUT_CSV   = os.path.join(DATA_DIR, "card_metadata.csv")


def fetch_set_cards(set_id):
    rows = []
    offset = 0
    limit  = 100
    while True:
        resp = requests.get(
            f"{BASE_URL}/cards",
            headers=HEADERS,
            params={"set": set_id, "limit": limit, "offset": offset},
            timeout=15,
        )
        resp.raise_for_status()
        data = resp.json().get("data", [])
        if not data:
            break
        rows.extend(data)
        if len(data) < limit:
            break
        offset += limit
    return rows


def nm_holofoil_sku(variants):
    for v in variants:
        if v.get("condition") == "Near Mint" and v.get("printing") == "Holofoil":
            return v.get("tcgplayerSkuId")
    return None


def main():
    df_cache = pd.read_parquet(CACHE_CSV, columns=["card_id", "set_id", "rarity"])
    df_cache = df_cache[df_cache["rarity"].isin(TARGET_RARITIES)]
    set_ids  = df_cache["set_id"].unique().tolist()
    known_ids = set(df_cache["card_id"].tolist())

    existing = {}
    if os.path.exists(OUT_CSV):
        df_ex = pd.read_csv(OUT_CSV)
        # .to_dict("records") gives plain dicts, matching the shape of the
        # freshly-fetched `records` below. Previously this used iterrows(),
        # which yields pandas Series — mixing Series and dicts in one list
        # and handing it to pd.DataFrame(...) crashes with
        # "'dict' object has no attribute 'dtype'" the moment `records` is
        # non-empty. That only happens when there's actually new data to
        # merge, i.e. exactly the case this script exists to handle — so it
        # silently "worked" on every no-op run and broke on every real one.
        for row in df_ex.to_dict("records"):
            existing[row["card_id"]] = row
        print(f"Loaded {len(existing)} existing metadata rows")

    # Skip any set whose known cards already all have metadata — a
    # tcgplayer_id essentially never changes once assigned, so there is no
    # reason to re-hit every set every day. This was previously missing
    # entirely: the script loaded `existing` but never consulted it, so it
    # re-fetched all 22 sets unconditionally on every run, which is both
    # wasteful and a direct contributor to 429 rate-limit failures when this
    # job runs back-to-back with the other daily fetchers.
    cards_by_set = df_cache.groupby("set_id")["card_id"].apply(set).to_dict()
    sets_to_fetch = [
        sid for sid in set_ids
        if not cards_by_set[sid].issubset(existing.keys())
    ]
    skipped = len(set_ids) - len(sets_to_fetch)
    print(f"Sets needing fetch: {len(sets_to_fetch)} (skipping {skipped} already-complete)")

    records = []
    for i, set_id in enumerate(sets_to_fetch, 1):
        print(f"[{i:2d}/{len(sets_to_fetch)}] {set_id}", flush=True)
        try:
            cards = fetch_set_cards(set_id)
        except requests.exceptions.HTTPError as e:
            if e.response is not None and e.response.status_code == 429:
                print(f"      rate limited on {set_id} — stopping here, will resume next run")
                break
            raise
        for card in cards:
            cid = card.get("id")
            if cid not in known_ids:
                continue
            if card.get("rarity") not in TARGET_RARITIES:
                continue
            records.append({
                "card_id":         cid,
                "tcgplayer_id":    card.get("tcgplayerId"),
                "tcgplayer_sku_id": nm_holofoil_sku(card.get("variants", [])),
            })
        time.sleep(0.3)

    all_records = list(existing.values()) + records
    df_out = pd.DataFrame(all_records).drop_duplicates("card_id", keep="last")
    df_out.to_csv(OUT_CSV, index=False)
    print(f"\nSaved {len(df_out)} cards → {OUT_CSV} ({len(records)} new/updated this run)")


if __name__ == "__main__":
    main()
