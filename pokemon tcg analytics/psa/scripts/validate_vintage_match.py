"""
Validate PriceCharting matches for vintage cards: PriceCharting ungraded price vs the
JustTCG NM price for the same line item should be within MIN_RATIO..MAX_RATIO.

Checks every matched card (not just a sample) and prints:
  - match rate per era, with unmatched reasons
  - price-ratio outliers among a random sample (>= 10/era) and the top 50 by raw price
Writes psa/data/vintage_validation.csv (one row per card with ratio + flag).
"""

import os
import sys

import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _pricecharting import PRICE_PARQ, VINTAGE_HIST, VINTAGE_MATCH_REPORT, DATA_DIR  # noqa: E402

MIN_RATIO, MAX_RATIO = 0.5, 2.0
OUT = os.path.join(DATA_DIR, "vintage_validation.csv")


def main():
    rep = pd.read_csv(VINTAGE_MATCH_REPORT)
    rep["matched"] = rep["match_reason"].str.startswith("ok")
    print("Match rate by era:")
    print(rep.groupby("era")["matched"].agg(["sum", "count", "mean"]).round(3).to_string())
    miss = rep[~rep["matched"]].copy()
    miss["reason_kind"] = miss["match_reason"].str.extract(r"^([a-z ]+)")[0].str.strip()
    print("\nUnmatched reasons:", miss["reason_kind"].value_counts().to_dict())

    v = pd.read_parquet(VINTAGE_HIST).sort_values("date").drop_duplicates("card_id", keep="last")
    pr = pd.read_parquet(PRICE_PARQ)
    pr = pr[pr["date"] == pr["date"].max()][["card_id", "pc_name", "pc_set", "ungraded", "psa_10"]]
    df = v[["card_id", "era", "set_name", "card_name", "card_number", "printing", "price"]].merge(pr, on="card_id")
    df["ratio"] = df["ungraded"] / df["price"]
    df["flag"] = ~df["ratio"].between(MIN_RATIO, MAX_RATIO)
    df.to_csv(OUT, index=False)

    sample = pd.concat([g.sample(min(len(g), 10), random_state=1) for _, g in df.groupby("era")])
    top = df.nlargest(50, "price")
    for name, part in [("random sample (10/era)", sample), ("top 50 by JustTCG price", top)]:
        bad = part[part["flag"]]
        print(f"\n{name}: {len(part)} checked, {len(bad)} outside {MIN_RATIO}-{MAX_RATIO}x")
        if len(bad):
            print(bad[["era", "card_name", "printing", "price", "pc_name", "ungraded", "ratio"]].round(2).to_string(index=False))
    print(f"\nAll matched cards: {int(df['flag'].sum())}/{len(df)} outside band -> {OUT}")


if __name__ == "__main__":
    main()
