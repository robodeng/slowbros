"""
Shared helpers for the PriceCharting graded-price + PSA population pipeline.

API key lives in the macOS login Keychain (service: pricecharting_api_key),
never in a file:  security add-generic-password -U -a "$USER" -s pricecharting_api_key -w <key>
"""

import os
import subprocess
import pandas as pd

BASE      = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
DATA_DIR  = os.path.join(BASE, "data", "pricecharting")
SWSH_HIST = os.path.join(BASE, "..", "pokemon swsh sealed analytics", "data", "swsh_chase_history.csv")

MAP_CSV     = os.path.join(DATA_DIR, "pc_card_map.csv")          # card_id -> PriceCharting product id
PRICE_PARQ  = os.path.join(DATA_DIR, "graded_price_history.parquet")
POP_PARQ    = os.path.join(DATA_DIR, "psa_pop_history.parquet")

# PriceCharting reuses video-game column names for card grades. Prices are in USD.
GRADE_COLUMNS = {
    "loose-price":       "ungraded",
    "cib-price":         "grade_7",
    "new-price":         "grade_8",
    "graded-price":      "grade_9",
    "box-only-price":    "grade_9_5",
    "manual-only-price": "psa_10",
    "bgs-10-price":      "bgs_10",
    "condition-17-price": "cgc_10",
    "condition-18-price": "sgc_10",
}


def api_key():
    return subprocess.check_output(
        ["security", "find-generic-password", "-s", "pricecharting_api_key", "-w"],
        text=True,
    ).strip()


def card_universe():
    """All cards we track: SV/ME SIR/IR (card_metadata.csv) + SWSH chase cards."""
    meta = pd.read_csv(os.path.join(BASE, "data", "card_metadata.csv"))
    names = (pd.read_parquet(os.path.join(BASE, "data", "sir_history_cache.parquet"),
                             columns=["card_id", "card_name", "set_name", "rarity"])
             .drop_duplicates("card_id"))
    sv = meta.merge(names, on="card_id", how="left")[
        ["card_id", "tcgplayer_id", "card_name", "set_name", "rarity"]]
    sv["era"] = sv["card_id"].str.contains("-me").map({True: "ME", False: "SV"})

    swsh = (pd.read_csv(SWSH_HIST, usecols=["card_id", "tcgplayer_id", "card_name", "set_name", "rarity"])
            .query("rarity != 'Code Card'")
            .drop_duplicates("card_id"))
    swsh["era"] = "SWSH"

    uni = pd.concat([sv, swsh], ignore_index=True).dropna(subset=["tcgplayer_id"])
    uni["tcgplayer_id"] = uni["tcgplayer_id"].astype(int)
    return uni.drop_duplicates("card_id")
