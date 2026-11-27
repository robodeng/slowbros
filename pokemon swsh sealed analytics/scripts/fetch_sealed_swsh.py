"""
Sealed product fetcher for the Sword & Shield era (ETB, PC ETB, SPC, Booster Box).

Mirrors the SV+ME "pokemon sealed analytics" project, with two lessons already
folded in from that project instead of relearned here:

1. Pass priceHistoryDuration=180d on the set-level /cards?condition=Sealed call
   to get ~180 days of real daily history in one pass, instead of only ever
   capturing "today" and relying on repeated manual runs to build history.
2. SPC ("Special/Premium Collection" boxes) naming is NOT consistent across
   eras. SV-era uses "Premium Collection" / "Special Illustration Collection".
   SWSH-era mostly uses bare "<Set> Collection [Character]" or "Special
   Collection" with no "Premium"/"Illustration" qualifier (e.g. "Champion's
   Path Collection [Dubwool V]", "Pokemon GO Special Collection - Team
   Mystic", "Pikachu VMAX Special Collection"). The classifier below matches
   on bare "collection" and relies entirely on the exclude list (pin/tin/
   tech-sticker/binder/poster/case) to keep out the small accessory items —
   this generalizes across both eras without needing an era-specific
   allow-list.

Output: data/sealed_history_cache.csv, one row per (product, date).
"""

import os, sys, re, time, requests
import pandas as pd
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(__file__))
from _set_discovery import discover_new_sets  # noqa: E402
from dotenv import load_dotenv

load_dotenv()
API_KEY  = os.environ["JUSTTCG_API_KEY"]
BASE_URL = "https://api.justtcg.com/v1"
HEADERS  = {"x-api-key": API_KEY}

DATA_DIR    = os.path.join(os.path.dirname(__file__), "..", "data")
HISTORY_CSV = os.path.join(DATA_DIR, "sealed_history_cache.csv")
AUTO_DISCOVERED_PATH = os.path.join(DATA_DIR, "auto_discovered_sets.json")
# Candidates are bounded to the real SWSH release window (see
# DISCOVERY_WINDOW below) rather than left unfiltered. Previously this passed
# prefixes=None on the theory that "SWSH is closed, so any unseen set_id is
# worth a look" — but "unseen" also matched every OTHER era, including the
# entire active SV/ME sealed-product catalog (since those sets have real
# priced products too, same as any genuine SWSH set). Fixed 2026-11-26 after
# this silently duplicated the whole SV/ME catalog into sealed_history_cache.csv
# (64% of its rows). A closed era has a fixed date range — bound to it instead.
DISCOVERY_WINDOW = ("2019-11-01", "2023-02-01")

SLEEP = 0.3
HISTORY_DURATION = "180d"

# Ordered by release date.
TARGET_SETS = [
    "swsh01-sword-shield-base-set-pokemon",
    "swsh02-rebel-clash-pokemon",
    "swsh03-darkness-ablaze-pokemon",
    "swsh04-vivid-voltage-pokemon",
    "champion-s-path-pokemon",
    "swsh05-battle-styles-pokemon",
    "shining-fates-pokemon",
    "swsh06-chilling-reign-pokemon",
    "swsh07-evolving-skies-pokemon",
    "celebrations-pokemon",
    "swsh08-fusion-strike-pokemon",
    "swsh09-brilliant-stars-pokemon",
    "swsh10-astral-radiance-pokemon",
    "pokemon-go-pokemon",
    "swsh11-lost-origin-pokemon",
    "swsh12-silver-tempest-pokemon",
    "swsh-crown-zenith-pokemon",
]

SET_RELEASE = {
    "swsh01-sword-shield-base-set-pokemon": "2020-02-07",
    "swsh02-rebel-clash-pokemon":           "2020-05-01",
    "swsh03-darkness-ablaze-pokemon":       "2020-08-14",
    "swsh04-vivid-voltage-pokemon":         "2020-11-13",
    "champion-s-path-pokemon":              "2020-09-25",
    "swsh05-battle-styles-pokemon":         "2021-03-19",
    "shining-fates-pokemon":                "2021-02-19",
    "swsh06-chilling-reign-pokemon":        "2021-06-18",
    "swsh07-evolving-skies-pokemon":        "2021-08-27",
    "celebrations-pokemon":                 "2021-10-08",
    "swsh08-fusion-strike-pokemon":         "2021-11-12",
    "swsh09-brilliant-stars-pokemon":       "2022-02-25",
    "swsh10-astral-radiance-pokemon":       "2022-05-27",
    "pokemon-go-pokemon":                   "2022-07-01",
    "swsh11-lost-origin-pokemon":           "2022-09-09",
    "swsh12-silver-tempest-pokemon":        "2022-11-11",
    "swsh-crown-zenith-pokemon":            "2023-01-20",
}

EXCLUDE_PAT = re.compile(
    r"case|tech sticker|binder collection|poster collection|pin collection|"
    r"sticker collection|mini tin|tin display",
    re.I,
)


def product_category(name):
    n = name.lower()
    if "half booster box" in n:
        return "Other"
    if "pokemon center elite trainer box" in n and "case" not in n:
        return "PC ETB"
    if "elite trainer box" in n and "case" not in n:
        return "ETB"
    if "booster box" in n and "case" not in n:
        return "Booster Box"
    if "booster bundle" in n and "case" not in n:
        return "Booster Bundle"
    if "collection" in n and not EXCLUDE_PAT.search(n):
        return "SPC"
    return "Other"


TARGET_CATEGORIES = {"PC ETB", "ETB", "Booster Box", "SPC"}


def _probe_has_target_categories(set_id):
    """Does this set have any sealed product in a tracked category? True/
    False, or None if the check failed (network/quota) — retry next run."""
    try:
        products = fetch_sealed_products(set_id)
    except Exception as e:
        print(f"      probe failed for {set_id}: {e}")
        return None
    return any(product_category(p["name"]) in TARGET_CATEGORIES for p in products)


def fetch_sealed_products(set_id):
    rows, offset, limit = [], 0, 100
    while True:
        r = requests.get(
            f"{BASE_URL}/cards",
            headers=HEADERS,
            params={"set": set_id, "condition": "Sealed", "limit": limit,
                     "offset": offset, "priceHistoryDuration": HISTORY_DURATION},
            timeout=30,
        )
        if r.status_code == 429:
            # A spent daily/monthly quota also answers 429; retrying it looped for 10 h on
            # 2026-11-27. Exit non-zero so the refresh script retries after the reset.
            if "LIMIT_EXCEEDED" in r.text:
                sys.exit("JustTCG request limit reached — stopping; resumes after the reset")
            print("      rate limited — sleeping 10s")
            time.sleep(10)
            continue
        r.raise_for_status()
        data = r.json()
        page = data.get("data", [])
        if not page:
            break
        rows.extend(page)
        if len(page) < limit:
            break
        offset += limit
        time.sleep(SLEEP)
    return rows


def build_rows(prod, set_id, existing_keys):
    cat = product_category(prod["name"])
    if cat not in TARGET_CATEGORIES:
        return []
    v = prod["variants"][0] if prod.get("variants") else {}
    hist = sorted(v.get("priceHistory") or [], key=lambda x: x.get("t", 0))

    rows = []
    for h in hist:
        if not h.get("p"):
            continue
        date_str = datetime.fromtimestamp(h["t"], tz=timezone.utc).strftime("%Y-%m-%d")
        key = (prod["id"], date_str)
        if key in existing_keys:
            continue
        rows.append({
            "product_id":       prod["id"],
            "product_name":     prod["name"],
            "set_id":           set_id,
            "set_name":         prod.get("set_name", ""),
            "category":         cat,
            "release_date":     SET_RELEASE.get(set_id),
            "tcgplayer_id":     prod.get("tcgplayerId"),
            "date":                date_str,
            "price":               round(h["p"], 2),
            "price_7d_chg":        v.get("priceChange7d"),
            "price_30d_chg":       v.get("priceChange30d"),
            "price_90d_chg":       v.get("priceChange90d"),
            "min_price_1y":        v.get("minPrice1y"),
            "max_price_1y":        v.get("maxPrice1y"),
            "min_price_alltime":   v.get("minPriceAllTime"),
            "max_price_alltime":   v.get("maxPriceAllTime"),
        })
        existing_keys.add(key)
    return rows


def main():
    print(f"SWSH sealed fetch — priceHistoryDuration={HISTORY_DURATION}\n")
    print(f"Target categories: {TARGET_CATEGORIES}\n")

    newly_active = discover_new_sets(
        base_url=BASE_URL, headers=HEADERS, known_set_ids=set(TARGET_SETS),
        sidecar_path=AUTO_DISCOVERED_PATH, probe_fn=_probe_has_target_categories,
        release_window=DISCOVERY_WINDOW,
    )
    if newly_active:
        print(f"Auto-discovery: added {len(newly_active)} new set(s) to this run: {list(newly_active.keys())}\n")
        TARGET_SETS.extend(newly_active.keys())
        for sid, rel in newly_active.items():
            SET_RELEASE[sid] = rel or None

    existing_keys = set()
    if os.path.exists(HISTORY_CSV):
        df = pd.read_csv(HISTORY_CSV, usecols=["product_id", "date"])
        existing_keys = set(zip(df["product_id"], df["date"]))
    print(f"Existing row keys: {len(existing_keys):,}\n")

    total_new = 0
    for i, set_id in enumerate(TARGET_SETS, 1):
        print(f"[{i:2d}/{len(TARGET_SETS)}] {set_id}", flush=True)
        try:
            products = fetch_sealed_products(set_id)
        except Exception as e:
            print(f"  x Error: {e}")
            continue

        set_rows = []
        cat_counts = {}
        for prod in products:
            try:
                rows = build_rows(prod, set_id, existing_keys)
            except Exception as e:
                print(f"  x skipped product {prod.get('id')}: {e}")
                continue
            if rows:
                cat = rows[0]["category"]
                cat_counts[cat] = cat_counts.get(cat, 0) + 1
            set_rows.extend(rows)

        print(f"  -> {len(set_rows)} new daily rows | products by category: {cat_counts}")

        if set_rows:
            df_new = pd.DataFrame(set_rows)
            if os.path.exists(HISTORY_CSV):
                df_new.to_csv(HISTORY_CSV, mode="a", header=False, index=False)
            else:
                df_new.to_csv(HISTORY_CSV, index=False)
        total_new += len(set_rows)
        time.sleep(SLEEP)

    print(f"\nTotal new rows appended: {total_new}")
    print(f"History: {HISTORY_CSV}")


if __name__ == "__main__":
    main()
