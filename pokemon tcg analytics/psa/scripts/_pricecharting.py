"""
Shared helpers for the PriceCharting graded-price + PSA population pipeline.

API key: the PRICECHARTING_API_KEY environment variable when set (the GitHub Actions
pipeline passes it from an encrypted repo secret), else the macOS login Keychain
(service: pricecharting_api_key). Never in a file:
  security add-generic-password -U -a "$USER" -s pricecharting_api_key -w <key>
"""

import os
import subprocess
import pandas as pd

PSA_DIR   = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")   # pokemon tcg analytics/psa
BASE      = os.path.join(PSA_DIR, "..")                                       # pokemon tcg analytics
DATA_DIR  = os.path.join(PSA_DIR, "data")
SWSH_HIST = os.path.join(BASE, "..", "pokemon swsh sealed analytics", "data", "swsh_chase_history.parquet")   # parquet is the live file; the CSV is pre-migration
VINTAGE_HIST = os.path.join(BASE, "data", "vintage", "vintage_history.parquet")   # older eras (ORIG..SM, MISC)
CUT_ENERGY = os.path.join(BASE, "data", "cut_energy_cards.csv")   # energy cards dropped 2026-12-29
VINTAGE_MATCH_REPORT = os.path.join(BASE, "psa", "data", "vintage_match_report.csv")

MAP_CSV     = os.path.join(DATA_DIR, "pc_card_map.csv")          # card_id -> PriceCharting product id
PRICE_PARQ  = os.path.join(DATA_DIR, "graded_price_history.parquet")
POP_PARQ    = os.path.join(DATA_DIR, "psa_pop_history.parquet")
SUMMARY_PARQ = os.path.join(DATA_DIR, "psa_summary.parquet")      # latest per card, read by the dashboard

# PSA submission fee by max declared value (psacard.com/services/tradingcardgrading;
# PSA's page blocks scripted fetches, so these are the user's figures, cross-checked
# against Nov 2026 fee guides on 2026-11-26). A card that grades above its tier's cap is
# upcharged into the matching tier, so the tier is chosen by the PSA 10 price.
FEE_TIERS = [            # (tier, max declared value, fee)
    ("Value",          500,  39.99),
    ("Standard",      1000,  59.99),
    ("Priority",      1500,  79.99),
    ("Express",       2500, 199.00),
    ("Super Express", 5000, 349.00),
]                        # above $5,000: not modeled -> fee None


def psa_fee(value):
    for _, cap, fee in FEE_TIERS:
        if value <= cap:
            return fee
    return None

# PriceCharting reuses video-game column names for card grades (mapping verified
# 2026-11-26 against a card page's "Full Price Guide" table). Prices are in USD.
# Grades 1-9.5 are generic ("Grade 9"), not PSA-specific; only the 10s name a grader.
GRADE_COLUMNS = {
    "loose-price":        "ungraded",
    "condition-9-price":  "grade_1",
    "condition-10-price": "grade_2",
    "condition-13-price": "grade_3",
    "condition-14-price": "grade_4",
    "condition-15-price": "grade_5",
    "condition-16-price": "grade_6",
    "cib-price":          "grade_7",
    "new-price":          "grade_8",
    "graded-price":       "grade_9",
    "box-only-price":     "grade_9_5",
    "manual-only-price":  "psa_10",
    "bgs-10-price":       "bgs_10",
    "condition-20-price": "bgs_10_black",
    "condition-17-price": "cgc_10",
    "condition-19-price": "cgc_10_pristine",
    "condition-18-price": "sgc_10",
    "condition-21-price": "tag_10",
    "condition-22-price": "ace_10",
}


def api_key():
    if os.environ.get("PRICECHARTING_API_KEY"):
        return os.environ["PRICECHARTING_API_KEY"].strip()
    return subprocess.check_output(
        ["security", "find-generic-password", "-s", "pricecharting_api_key", "-w"],
        text=True,
    ).strip()


def card_universe():
    """Every single card the Pokemon projects track (no sealed):
    SV/ME (sir_history_cache), SWSH chase cards, and SM Tag Team GX.
    tcgplayer_id is the primary join key; cards without one (new sets before
    fetch_card_metadata.py catches up, Tag Team GX) fall back to set name + number."""
    cols = ["card_id", "card_name", "set_name", "card_number", "rarity"]
    meta = pd.read_csv(os.path.join(BASE, "data", "card_metadata.csv"))[["card_id", "tcgplayer_id"]]
    sv = (pd.read_parquet(os.path.join(BASE, "data", "sir_history_cache.parquet"), columns=cols)
          .drop_duplicates("card_id")
          .merge(meta, on="card_id", how="left"))
    sv["era"] = sv["card_id"].str.startswith("pokemon-me").map({True: "ME", False: "SV"})
    sv_frozen = os.path.join(BASE, "data", "sv_frozen_cards.csv")       # finished era, frozen list
    if os.path.exists(sv_frozen):
        sv = sv[(sv["era"] == "ME") | sv["card_id"].isin(pd.read_csv(sv_frozen)["card_id"])]

    swsh = (pd.read_parquet(SWSH_HIST, columns=cols + ["tcgplayer_id"])
            .query("rarity != 'Code Card'")
            .drop_duplicates("card_id"))
    swsh["era"] = "SWSH"

    sm = pd.read_csv(os.path.join(BASE, "data", "tag_team_gx_snapshot.csv"), usecols=cols)
    sm["tcgplayer_id"] = pd.NA
    sm["era"] = "SM"

    parts = [sv, swsh, sm]
    if os.path.exists(VINTAGE_HIST):
        # one row per tracked line item (card_id is printing-suffixed when a card has >1 printing)
        v = (pd.read_parquet(VINTAGE_HIST, columns=["card_id", "card_name", "set_id", "set_name", "card_number",
                                                     "rarity", "printing", "era", "tcgplayer_id", "date"])
             .sort_values("date").drop_duplicates("card_id", keep="last").drop(columns="date"))
        v["source"] = "vintage"
        parts.append(v)
    uni = pd.concat(parts, ignore_index=True).drop_duplicates("card_id")
    uni = uni[~uni["card_id"].isin(pd.read_csv(CUT_ENERGY)["card_id"])]
    uni["tcgplayer_id"] = pd.to_numeric(uni["tcgplayer_id"], errors="coerce").astype("Int64")
    # "SM - Team Up" / "ME: 30th Celebration" -> "Pokemon Team Up" / "Pokemon 30th Celebration"
    uni["pc_set_guess"] = "Pokemon " + uni["set_name"].str.replace(r"^.*?(: | - )", "", regex=True)
    uni["number"] = uni["card_number"].astype(str).str.split("/").str[0].str.lstrip("0")
    return uni.reset_index(drop=True)
