"""
Latest PSA picture per card -> psa/data/psa_summary.parquet (no API calls).

Joins today's graded prices with each card's latest PSA census:
  gem_rate      PSA 10 / all PSA graded
  psa10_mult    PSA 10 price / raw price
  grading_ev    PSA 10 price - raw NM price - PSA fee, whole dollars: the gain from
                grading a raw copy that gems. Fee tier is set by the PSA 10 price
                (FEE_TIERS in _pricecharting.py). None above the top modeled tier ($5k).
"""

import os
import sys

import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _pricecharting import PRICE_PARQ, POP_PARQ, SUMMARY_PARQ, psa_fee

def grading_ev(psa10, raw):
    if pd.isna(psa10) or pd.isna(raw):
        return None
    fee = psa_fee(psa10)
    return None if fee is None else round(psa10 - raw - fee)


def main():
    prices = pd.read_parquet(PRICE_PARQ)
    prices = prices[prices["date"] == prices["date"].max()]
    hist = pd.read_parquet(POP_PARQ).sort_values(["card_id", "date"])
    # PSA 10 pop growth between the last two censuses (needs >= 2 census rows for the card)
    hist["pop10_prev"] = hist.groupby("card_id")["psa_10"].shift()
    hist["pop_prev_date"] = hist.groupby("card_id")["date"].shift()
    pop = (hist.drop_duplicates("card_id", keep="last")
           .rename(columns={"date": "pop_date", **{f"psa_{g}": f"pop_{g}" for g in range(1, 11)}}))
    pop["pop10_growth_pct"] = (pop["pop_10"] / pop["pop10_prev"] - 1) * 100
    pop = pop[["card_id", "pop_date", "pop_prev_date", "pop10_growth_pct", "psa_total", "gem_rate"]
              + [f"pop_{g}" for g in range(1, 11)]]

    df = prices.merge(pop, on="card_id", how="left")
    df["grading_ev"] = [grading_ev(p, r) for p, r in zip(df["psa_10"], df["ungraded"])]
    df["psa10_mult"] = df["psa_10"] / df["ungraded"]

    out = df[["card_id", "date", "pop_date", "ungraded"]
             + [f"grade_{g}" for g in range(1, 10)] + ["psa_10", "psa10_mult"]
             + [f"pop_{g}" for g in range(1, 11)]
             + ["psa_total", "gem_rate", "grading_ev", "pop10_growth_pct", "pop_prev_date", "sales_volume"]]
    out.to_parquet(SUMMARY_PARQ, index=False)
    have = out["gem_rate"].notna().sum()
    print(f"PSA summary: {len(out)} cards, {have} with census, "
          f"{(out['grading_ev'] > 0).sum()} with positive grading EV")


if __name__ == "__main__":
    main()
