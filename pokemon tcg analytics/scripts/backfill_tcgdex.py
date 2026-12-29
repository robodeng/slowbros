"""
One-off backfill: real TCGplayer sales by condition, Nov 2022 - Nov 2023 and May - Sep 2024, from
TCGdex's open price-history repo (its README says MIT). Not part of the nightly job.

Why: it is the only daily source found from before TCGCSV's archive starts (2024-02-08). Dec 2023
to Feb 7, 2024 is not covered. A row is the average of the sales recorded that day, so thinly
traded cards have gaps.

Conditions: 2022-2023 has only "good", which behaves like Lightly Played: its median sits 2-5% under
TCGplayer market price for Sun & Moon and Sword & Shield, but 15-50% under for older eras. "nearmint"
starts in May 2024 (2-13% above market price). So never join it to the Near Mint price lines.

Left out: cards with 1st Edition and Unlimited printings (TCGdex mixes the two), finishes TCGplayer
doesn't list for the card, and card numbers that fit more than one product.

Usage:  git clone --depth 1 https://github.com/tcgdex/price-history    WORKDIR/price-history
        git clone --depth 1 https://github.com/tcgdex/cards-database   WORKDIR/cards-database
        python3 scripts/backfill_tcgcsv.py build TCGCSV_WORKDIR        (first: gives the card list)
        python3 scripts/backfill_tcgdex.py WORKDIR TCGCSV_WORKDIR
Output: data/tcgdex_sales.parquet   date, product_id (TCGplayer id), printing, condition, avg, sales
"""

import glob
import json
import os
import re
import sys

import pandas as pd

BASE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
OUT = os.path.join(BASE, "data", "tcgdex_sales.parquet")
PRINTING = {"normal": "Normal", "holo": "Holofoil", "reverse": "Reverse Holofoil"}


def bare(number):
    return number.fillna("").str.split("/").str[0].str.strip().str.lstrip("0")


def read_sales(root):
    rows = []
    for path in glob.glob(os.path.join(root, "en", "*", "*.tcgplayer.json")):
        set_id, name = path.split(os.sep)[-2:]
        for variant, v in (json.load(open(path)).get("data") or {}).items():
            finish, condition = variant.split("-")
            for day, p in (v.get("history") or {}).items():
                rows.append((set_id, name.split(".")[0], PRINTING[finish], condition, day, p["avg"] / 100, p["count"]))
    return pd.DataFrame(rows, columns=["set", "number", "printing", "condition", "date", "avg", "sales"])


def set_groups(root):
    """TCGdex set id -> TCGplayer group id."""
    out = {}
    for path in glob.glob(os.path.join(root, "data", "*", "*.ts")):
        text = open(path, encoding="utf-8").read()
        sid, gid = re.search(r'\bid:\s*"([^"]+)"', text), re.search(r"tcgplayer:\s*(\d+)", text)
        if sid and gid:
            out[sid[1]] = int(gid[1])
    return out


def main(work, tcgcsv_work):
    cards = pd.read_parquet(os.path.join(BASE, "data", "tcgcsv_cards.parquet"))
    prices = pd.read_parquet(os.path.join(BASE, "data", "tcgcsv_history"), columns=["product_id", "printing"]).drop_duplicates()
    names = {g["groupId"]: g["name"] for g in json.load(open(os.path.join(tcgcsv_work, "meta", "groups.json")))["results"]}
    groups = set_groups(os.path.join(work, "cards-database"))

    cards["n"] = bare(cards["number"])
    cards["plain"] = ~cards["name"].str.contains(r"\(")          # "(Prerelease)", "(Staff)" share the number
    cards = cards.sort_values("plain", ascending=False)
    key = ["set_name", "n"]
    only = cards.groupby(key)["plain"].transform("sum").eq(1) & cards["plain"] | cards.groupby(key)["plain"].transform("size").eq(1)
    cards = cards[only]
    assert not cards.duplicated(key).any()

    sales = read_sales(os.path.join(work, "price-history"))
    total = sales.groupby(["set", "number"]).ngroups
    sales["set_name"], sales["n"] = sales["set"].map(groups).map(names), bare(sales["number"])
    sales = sales.merge(cards[key + ["product_id"]], on=key).merge(prices, on=["product_id", "printing"])
    out = sales[["date", "product_id", "printing", "condition", "avg", "sales"]]
    out.sort_values(["product_id", "printing", "condition", "date"]).to_parquet(OUT, index=False, compression="zstd")
    print(f"{out['product_id'].nunique():,} of {total:,} cards matched; {len(out):,} rows, {out['date'].min()} to {out['date'].max()}")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(*sys.argv[1:])
