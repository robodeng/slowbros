"""
Daily graded-price snapshot from PriceCharting for every card we track.

One API request per run: downloads the full Pokemon price-guide CSV (~98k rows),
keeps only our cards (matched on TCGplayer ID), and upserts today's row per card
into data/pricecharting/graded_price_history.parquet.

Also refreshes data/pricecharting/pc_card_map.csv (card_id -> PriceCharting id),
which fetch_psa_pop.py uses to find each card's population report.
"""

import io
import os
import sys
from datetime import date

import pandas as pd
import requests

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _pricecharting import (DATA_DIR, MAP_CSV, PRICE_PARQ, GRADE_COLUMNS,
                            api_key, card_universe)

CSV_URL = "https://www.pricecharting.com/price-guide/download-custom"


def to_usd(col):
    return pd.to_numeric(col.astype(str).str.replace(r"[$,]", "", regex=True), errors="coerce")


def main():
    os.makedirs(DATA_DIR, exist_ok=True)
    today = date.today().isoformat()

    resp = requests.get(CSV_URL, params={"t": api_key(), "category": "pokemon-cards"}, timeout=180)
    resp.raise_for_status()
    pc = pd.read_csv(io.StringIO(resp.text), dtype=str)
    pc = pc.dropna(subset=["tcg-id"])
    pc["tcg-id"] = pd.to_numeric(pc["tcg-id"], errors="coerce")

    uni = card_universe()
    # TCGplayer shares one ID across printings, so PC can have several products per ID
    # (e.g. "Eevee #125" and "Eevee [Reverse Holo] #125"). Prefer the base printing
    # (no [bracketed] variant tag), then the highest-volume one.
    pc["sales-volume"] = pd.to_numeric(pc["sales-volume"], errors="coerce").fillna(0)
    pc["_variant"] = pc["product-name"].str.contains(r"\[", regex=True)
    pc = (pc.sort_values(["_variant", "sales-volume"], ascending=[True, False])
            .drop_duplicates("tcg-id"))
    m = uni.merge(pc, left_on="tcgplayer_id", right_on="tcg-id", how="inner")

    out = pd.DataFrame({
        "date": today,
        "card_id": m["card_id"],
        "era": m["era"],
        "pc_id": m["id"].astype(int),
        "pc_name": m["product-name"],
        "pc_set": m["console-name"],
        "sales_volume": m["sales-volume"].astype(int),
    })
    for src, dst in GRADE_COLUMNS.items():
        out[dst] = to_usd(m[src])

    out[["card_id", "pc_id", "pc_name", "pc_set", "era"]].to_csv(MAP_CSV, index=False)

    if os.path.exists(PRICE_PARQ):
        hist = pd.read_parquet(PRICE_PARQ)
        hist = hist[hist["date"] != today]          # idempotent re-runs
        out = pd.concat([hist, out], ignore_index=True)
    out.to_parquet(PRICE_PARQ, index=False)

    unmatched = len(uni) - len(m)
    print(f"PriceCharting {today}: {len(m)}/{len(uni)} cards matched "
          f"({unmatched} unmatched), history rows: {len(out)}")


if __name__ == "__main__":
    main()
