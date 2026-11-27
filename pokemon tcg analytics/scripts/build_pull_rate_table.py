"""
Set x rarity pull-rate table, joined to current SIR/IR market data. Re-run any time (no API calls).

Inputs : data/pull_rates/pullrates_raw.csv  per-set odds scraped from pullrates.com (TCGplayer-sourced
                                            studies where stated); refresh when a new set releases
         data/sir_history_cache.parquet      SIR/IR prices (daily job) -> card counts + current prices
         data/sir_status_<date>.csv          latest still-falling classification (optional)
Outputs: data/pull_rates/set_rarity_pull_rates.csv   long: one row per set x rarity
         data/pull_rates/set_pull_rate_board.csv     wide: one row per set, SIR/IR odds + market

packs_per_specific_card = (1-in-N odds for the rarity) x (number of cards in that rarity).
Booster boxes are 36 packs; special sets (151, Paldean Fates, Shrouded Fable, Prismatic, Ascended
Heroes) have no booster box, so "boxes" there is a 36-pack equivalent.
"""
import glob, json, os, re
import numpy as np
import pandas as pd

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
D = lambda *p: os.path.join(ROOT, "data", *p)
SPECIAL = {"sv-scarlet-violet-151-pokemon", "sv-paldean-fates-pokemon", "sv-shrouded-fable-pokemon",
           "sv-prismatic-evolutions-pokemon", "me-ascended-heroes-pokemon"}
RAR = {"Special Illustration Rare": "sir", "Illustration Rare": "ir"}


def release_dates():
    src = open(os.path.join(ROOT, "scripts", "fetch_sir_incremental.py")).read()
    return {k: pd.Timestamp(v) for k, v in re.findall(r'"([a-z0-9\-]+)":\s+_ts\("(\d{4}-\d\d-\d\d)"\)', src)}


if __name__ == "__main__":
    pr = pd.read_csv(D("pull_rates", "pullrates_raw.csv")).set_index("set_id")
    rel = release_dates()
    sets = {s["id"]: s["name"] for s in json.load(open(D("pokemon_sets.json")))}
    h = pd.read_parquet(D("sir_history_cache.parquet"))
    h = h[h.rarity.isin(RAR) & (h.printing == "Holofoil")].copy()
    h["date"] = pd.to_datetime(h.date)
    last = h.sort_values("date").groupby("card_id").tail(1)
    status_files = sorted(glob.glob(D("sir_status_*.csv")))
    status = pd.read_csv(status_files[-1]) if status_files else None

    long_rows, wide = [], []
    for sid in pr.index:
        p = pr.loc[sid]
        w = dict(set_id=sid, set=sets.get(sid, sid), release=rel.get(sid).date() if sid in rel else None,
                 set_type="Special" if sid in SPECIAL else "Main")
        for rarity, k in RAR.items():
            cards = last[(last.set_id == sid) & (last.rarity == rarity)]
            n = len(cards)
            odds = p.get(f"{k}_1in")
            per = odds * n if pd.notna(odds) and n else np.nan
            med = cards.price.median() if n else np.nan
            long_rows.append(dict(set_id=sid, set=w["set"], release=w["release"], set_type=w["set_type"],
                                  rarity=rarity, odds_1_in_packs=odds, pct_per_pack=p.get(f"{k}_pct"),
                                  cards_in_rarity=n, packs_per_specific_card=per,
                                  boxes_per_specific_card=per / 36 if per == per else np.nan,
                                  median_price=med, top_price=cards.price.max() if n else np.nan,
                                  total_value=cards.price.sum() if n else np.nan,
                                  median_price_per_100_packs=med / per * 100 if per == per and per else np.nan))
            if n:
                top = cards.loc[cards.price.idxmax()]
                w[f"{k}_top_card"], w[f"{k}_top_price"] = top.card_name, top.price
            w.update({f"{k}_1in": odds, f"{k}_cards": n, f"{k}_packs_per_card": per,
                      f"{k}_boxes_per_card": per / 36 if per == per else np.nan, f"{k}_median_price": med})
        for k in ["hyper", "ultra", "double"]:
            w[f"{k}_1in"] = p.get(f"{k}_1in")
        if status is not None:
            st = status[status.set == w["set"]] if "set" in status else pd.DataFrame()
            w["sirs_still_falling"] = int((st.status == "Still falling").sum()) if len(st) else None
            w["sir_median_vs_w34"] = st.vs_w34.median() if len(st) else None
        wide.append(w)

    lg = pd.DataFrame(long_rows).sort_values(["release", "rarity"])
    wd = pd.DataFrame(wide).sort_values("release")
    os.makedirs(D("pull_rates"), exist_ok=True)
    lg.to_csv(D("pull_rates", "set_rarity_pull_rates.csv"), index=False)
    wd.to_csv(D("pull_rates", "set_pull_rate_board.csv"), index=False)

    pd.set_option("display.width", 260)
    cols = ["set", "release", "set_type", "sir_cards", "sir_1in", "sir_packs_per_card", "sir_boxes_per_card",
            "sir_median_price", "sir_top_card", "sir_top_price", "ir_cards", "ir_1in", "ir_packs_per_card", "ir_median_price", "sirs_still_falling"]
    print(wd[cols].round(1).to_string(index=False))
    s = lg[(lg.rarity == "Special Illustration Rare") & lg.packs_per_specific_card.notna()]
    print("\nCorrelation across sets (SIR): packs per specific card vs median price:",
          round(np.corrcoef(np.log(s.packs_per_specific_card), np.log(s.median_price))[0, 1], 2))
