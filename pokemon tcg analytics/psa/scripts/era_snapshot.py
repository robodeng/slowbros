"""
Daily PriceCharting price snapshot for EVERY product in the vintage / older-era sets
(data/era_config.json, source="vintage"), independent of the JustTCG card list.

Why: the JustTCG backfill is quota-limited and takes days, but PriceCharting's bulk CSV
(1 request/day, already downloaded by fetch_pricecharting_daily.py) has every card with
ungraded + graded prices. Storing it daily from now on builds our own graded-price history.
Rarity isn't in the CSV, so all products in those sets are kept; the dashboard selects the
tracked cards later by joining on PriceCharting id (pc_card_map.csv).

Output: psa/data/era_price_snapshots.parquet (one row per date x PriceCharting product),
upserted by (date, pc_id). Run standalone with a CSV path, or via save_snapshot(pc, day).
"""

import json
import os
import re
import sys
from datetime import date

import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _pricecharting import BASE, DATA_DIR, GRADE_COLUMNS    # noqa: E402
from _vintage_match import console_for                      # noqa: E402

OUT = os.path.join(DATA_DIR, "era_price_snapshots.parquet")


def era_consoles(consoles):
    """PriceCharting console-name -> (era key, set_id) for every vintage-era set."""
    cfg = json.load(open(os.path.join(BASE, "data", "era_config.json")))
    names = {s["id"]: s["name"] for s in json.load(open(os.path.join(BASE, "data", "pokemon_sets.json")))}
    out, missing = {}, []
    for era in cfg["eras"]:
        if era.get("source") != "vintage":
            continue
        for sid in era["sets"]:
            c = console_for(sid, names.get(sid, sid), consoles)
            if c:
                out.setdefault(c, (era["key"], sid))   # shared consoles (e.g. Pokemon Promo) keep first era
            else:
                missing.append(sid)
    return out, missing


PROMO_CONSOLE = "Pokemon Promo"
PROMO_RE = r"#\s*([A-Za-z\-]*)(\d+)\s*$"
# PriceCharting puts every era's Black Star promos in one "Pokemon Promo" console, so the era
# comes from the card-number prefix instead of the console.
PROMO_PREFIX_ERA = {"SM": ("SM", "sm-promos-pokemon"), "XY": ("XY", "xy-promos-pokemon"),
                    "HGSS": ("HGSS", "hgss-promos-pokemon"),
                    "BW": ("MISC", "black-and-white-promos-pokemon"),
                    "DP": ("MISC", "diamond-and-pearl-promos-pokemon")}
MODERN_PREFIXES = ("SWSH", "SVP", "SV", "MEP", "ME")   # tracked by the modern pipelines


def promo_era(product_name):
    """(era, set_id) for a 'Pokemon Promo' product, or None to drop it."""
    m = re.search(PROMO_RE, str(product_name))
    if not m:
        return ("MISC", "unnumbered-promos")            # no card number: can't place it
    pre, num = m.group(1).upper(), m.group(2)
    if pre.startswith(MODERN_PREFIXES):
        return None
    if pre in PROMO_PREFIX_ERA:
        return PROMO_PREFIX_ERA[pre]
    if pre == "":
        # WoTC Black Star: #1-#53 (1-2 digits); Nintendo Black Star: zero-padded #001-#040
        return ("MISC", "nintendo-promos-pokemon") if len(num) == 3 else ("ORIG", "wotc-promo-pokemon")
    return ("MISC", "other-promos")


def to_usd(col):
    return pd.to_numeric(col.astype(str).str.replace(r"[$,]", "", regex=True), errors="coerce")


def save_snapshot(pc, day=None):
    day = day or date.today().isoformat()
    cmap, missing = era_consoles(pc["console-name"].dropna().unique())
    sub = pc[pc["console-name"].isin(cmap) | pc["console-name"].eq(PROMO_CONSOLE)].copy()
    place = [promo_era(n) if c == PROMO_CONSOLE else cmap[c]
             for c, n in zip(sub["console-name"], sub["product-name"])]
    keep = [p is not None for p in place]
    sub, place = sub[keep], [p for p in place if p is not None]
    out = pd.DataFrame({
        "date": day,
        "era": [p[0] for p in place],
        "set_id": [p[1] for p in place],
        "pc_id": pd.to_numeric(sub["id"], errors="coerce").astype("Int64"),
        "console": sub["console-name"],
        "product_name": sub["product-name"],
        "tcg_id": pd.to_numeric(sub["tcg-id"], errors="coerce").astype("Int64"),
        "sales_volume": pd.to_numeric(sub["sales-volume"], errors="coerce"),
    })
    for src, dst in GRADE_COLUMNS.items():
        out[dst] = to_usd(sub[src])
    if os.path.exists(OUT):
        old = pd.read_parquet(OUT)
        out = pd.concat([old[old["date"] != day], out], ignore_index=True)
    out.to_parquet(OUT, index=False)
    today = out[out["date"] == day]
    print(f"Era price snapshot {day}: {len(today):,} products across {today['set_id'].nunique()} sets "
          f"({today['console'].nunique()} PriceCharting consoles); history rows {len(out):,}"
          + (f"; no PriceCharting console for {missing}" if missing else ""))
    return today


if __name__ == "__main__":
    path = sys.argv[1]
    save_snapshot(pd.read_csv(path, dtype=str), sys.argv[2] if len(sys.argv) > 2 else None)
