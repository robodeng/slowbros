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
from _pricecharting import (DATA_DIR, MAP_CSV, PRICE_PARQ, GRADE_COLUMNS, VINTAGE_MATCH_REPORT,
                            api_key, card_universe)
from _vintage_match import match_cards
from era_snapshot import save_snapshot

CSV_URL = "https://www.pricecharting.com/price-guide/download-custom"


def to_usd(col):
    return pd.to_numeric(col.astype(str).str.replace(r"[$,]", "", regex=True), errors="coerce")


def main():
    os.makedirs(DATA_DIR, exist_ok=True)
    today = date.today().isoformat()

    resp = requests.get(CSV_URL, params={"t": api_key(), "category": "pokemon-cards"}, timeout=180)
    resp.raise_for_status()
    pc = pd.read_csv(io.StringIO(resp.text), dtype=str)
    # Every product in every English era, stored daily (no extra request; see era_snapshot.py)
    try:
        save_snapshot(pc.copy(), today)
    except Exception as e:                    # never let the snapshot block the main pull
        print(f"::error::Era price snapshot failed: {e}")
    pc["tcg-id"] = pd.to_numeric(pc["tcg-id"], errors="coerce").astype("Int64")

    uni = card_universe()
    # Vintage / older eras: tcg-id is unreliable across printings there, so they are matched on
    # console + number + printing tag + name (see _vintage_match.py) instead of the rules below.
    is_vint = uni["source"].eq("vintage") if "source" in uni else pd.Series(False, index=uni.index)
    vint, uni = uni[is_vint], uni[~is_vint]
    # TCGplayer shares one ID across printings, so PC can have several products per ID
    # (e.g. "Eevee #125" and "Eevee [Reverse Holo] #125"). Prefer the base printing
    # (no [bracketed] variant tag), then the highest-volume one.
    pc["sales-volume"] = pd.to_numeric(pc["sales-volume"], errors="coerce").fillna(0)
    pc["_variant"] = pc["product-name"].str.contains(r"\[", regex=True)
    pc = pc.sort_values(["_variant", "sales-volume"], ascending=[True, False])
    by_tcg = pc.dropna(subset=["tcg-id"]).drop_duplicates("tcg-id")
    m1 = uni.merge(by_tcg, left_on="tcgplayer_id", right_on="tcg-id", how="inner")

    # Fallback for cards with no / unmatched TCGplayer ID: PC set name + card number.
    pc["_number"] = pc["product-name"].str.extract(r"#(\w+)\s*$")[0].str.lstrip("0")
    by_num = pc.drop_duplicates(["console-name", "_number"])
    rest = uni[~uni["card_id"].isin(m1["card_id"])]
    m2 = rest.merge(by_num, left_on=["pc_set_guess", "number"],
                    right_on=["console-name", "_number"], how="inner")
    m = pd.concat([m1, m2], ignore_index=True)
    if len(vint):
        vm = match_cards(vint, pc)
        vm.merge(vint[["card_id", "era", "set_id", "card_name", "card_number", "printing"]], on="card_id") \
          .to_csv(VINTAGE_MATCH_REPORT, index=False)
        vm = vm[vm["match_reason"].str.startswith("ok")].drop(columns="match_reason")
        m = pd.concat([m, vint.merge(vm, on="card_id")], ignore_index=True)
        print(f"Vintage: {len(vm)}/{len(vint)} matched (report: {VINTAGE_MATCH_REPORT})")
        uni = pd.concat([uni, vint], ignore_index=True)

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
