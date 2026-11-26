"""
Fetch the top N cards by price across the Sword & Shield era, with daily history.

Approach: pull every card from all 17 SWSH-era sets, rank by current NM price,
keep the top N. This deliberately avoids filtering by rarity — SWSH predates
the "Illustration Rare" / "Special Illustration Rare" names used in SV, and its
chase cards are split across "Secret Rare" (VMAX alt arts like Umbreon VMAX
"Moonbreon") and "Ultra Rare" (V/VMAX/VSTAR full arts). Ranking by price
captures that chase universe without needing an era-specific rarity mapping
that would have to be re-derived for every future era.

`is_alt_art` is still tagged, since "Alternate Art" / "Alternate Full Art" in
the card NAME (not the rarity) is the closest SWSH analog to a Special
Illustration Rare, and it's useful for filtering in the UI.

Output: data/swsh_chase_history.csv — one row per (card, date).
"""

import os, sys, time, requests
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
_HISTORY_CSV    = os.path.join(DATA_DIR, "swsh_chase_history.csv")
HISTORY_PARQUET = os.path.join(DATA_DIR, "swsh_chase_history.parquet")
AUTO_DISCOVERED_PATH = os.path.join(DATA_DIR, "auto_discovered_sets.json")
# Candidates are bounded to the real SWSH release window (see
# DISCOVERY_WINDOW below) rather than left unfiltered. Previously this passed
# prefixes=None on the theory that "SWSH is closed, so any unseen set_id is
# worth a look" — but "unseen" also matched every OTHER era (vintage sets,
# the entire active SV/ME catalog, etc.), since the probe below only checks
# "has any priced card at all," which is true for nearly everything. Fixed
# 2026-11-26 after this silently contaminated swsh_chase_history.csv with 8
# non-SWSH set_ids. A closed era has a fixed date range — bound to it instead.
DISCOVERY_WINDOW = ("2019-11-01", "2023-02-01")

SLEEP = 0.25
# "1y" works for CARDS (returns ~364 daily points). Note it is broken for
# SEALED products, where it returns only ~6 points — the sealed fetchers must
# stay on "180d". Don't unify these two without re-testing both.
HISTORY_DURATION = "1y"
TOP_N = 600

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


def nm_variant(card):
    """Prefer NM Holofoil, fall back to any NM — same convention as the SV project."""
    for v in card.get("variants", []):
        if v.get("condition") == "Near Mint" and v.get("printing") == "Holofoil":
            return v
    for v in card.get("variants", []):
        if v.get("condition") == "Near Mint":
            return v
    return None


def is_alt_art(name):
    n = name.lower()
    return "alternate art" in n or "alternate full art" in n


def fetch_set_cards(set_id):
    cards, offset = [], 0
    quota = None
    while True:
        r = requests.get(
            f"{BASE_URL}/cards",
            headers=HEADERS,
            params={"set": set_id, "limit": 100, "offset": offset,
                     "priceHistoryDuration": HISTORY_DURATION},
            timeout=30,
        )
        if r.status_code == 429:
            print("      rate limited — sleeping 10s")
            time.sleep(10)
            continue
        r.raise_for_status()
        data = r.json()
        quota = data.get("_metadata", {}).get("apiDailyRequestsRemaining")
        page = data.get("data", [])
        if not page:
            break
        cards.extend(page)
        if len(page) < 100:
            break
        offset += 100
        time.sleep(SLEEP)
    return cards, quota


def _probe_has_priced_cards(set_id):
    """Does this set have at least one card with a real price? True/False, or
    None if the check failed (network/quota) — retry next run."""
    try:
        r = requests.get(f"{BASE_URL}/cards", headers=HEADERS,
                          params={"set": set_id, "limit": 20, "offset": 0}, timeout=20)
    except requests.exceptions.RequestException as e:
        print(f"      probe failed for {set_id}: {e}")
        return None
    if r.status_code != 200:
        return None
    data = r.json().get("data", [])
    return any(nm_variant(c) and (nm_variant(c).get("price") or 0) > 0 for c in data)


def migrate_csv_to_parquet():
    """One-time: convert the legacy CSV to Parquet if parquet doesn't exist yet.
    Same pattern as fetch_sir_incremental.py's migrate_csv_to_parquet() — keeps
    this file off the GitHub 100MB-per-file ceiling (it was at 97.5MB as CSV)."""
    if os.path.exists(_HISTORY_CSV) and not os.path.exists(HISTORY_PARQUET):
        print("Migrating swsh_chase_history.csv → .parquet ...")
        df = pd.read_csv(_HISTORY_CSV)
        df.to_parquet(HISTORY_PARQUET, index=False)
        print(f"  -> {len(df):,} rows written to {HISTORY_PARQUET}")


def main():
    print(f"SWSH top-{TOP_N} chase-card fetch (by NM price)\n")
    migrate_csv_to_parquet()

    newly_active = discover_new_sets(
        base_url=BASE_URL, headers=HEADERS, known_set_ids=set(TARGET_SETS),
        sidecar_path=AUTO_DISCOVERED_PATH, probe_fn=_probe_has_priced_cards,
        release_window=DISCOVERY_WINDOW,
    )
    if newly_active:
        print(f"Auto-discovery: added {len(newly_active)} new set(s) to this run: {list(newly_active.keys())}\n")
        TARGET_SETS.extend(newly_active.keys())

    candidates = []   # (current_price, card, set_id, variant)
    quota = None

    for i, set_id in enumerate(TARGET_SETS, 1):
        print(f"[{i:2d}/{len(TARGET_SETS)}] {set_id}", flush=True)
        try:
            cards, quota = fetch_set_cards(set_id)
        except Exception as e:
            print(f"  x Error: {e}")
            continue

        kept = 0
        for c in cards:
            v = nm_variant(c)
            if not v:
                continue
            price = v.get("price") or 0
            if price <= 0:
                continue
            hist = v.get("priceHistory") or []
            if not hist:
                continue
            candidates.append((price, c, set_id, v))
            kept += 1
        print(f"  -> {kept} priced cards with history (of {len(cards)} total)")
        time.sleep(SLEEP)

    print(f"\nCandidate pool: {len(candidates):,} cards across {len(TARGET_SETS)} sets")

    candidates.sort(key=lambda x: -x[0])
    top = candidates[:TOP_N]
    if top:
        print(f"Top {len(top)} by price: ${top[0][0]:,.2f} (highest) -> ${top[-1][0]:,.2f} (cutoff)")

    rows = []
    for price, card, set_id, v in top:
        hist = sorted(v.get("priceHistory") or [], key=lambda x: x.get("t", 0))
        for h in hist:
            if not h.get("p"):
                continue
            rows.append({
                "card_id":      card.get("id"),
                "card_name":    card.get("name"),
                "set_id":       set_id,
                "set_name":     card.get("set_name", ""),
                "card_number":  card.get("number", ""),
                "rarity":       card.get("rarity"),
                "is_alt_art":   is_alt_art(card.get("name", "")),
                "tcgplayer_id": card.get("tcgplayerId"),
                "condition":    v.get("condition"),
                "printing":     v.get("printing"),
                "date":         datetime.fromtimestamp(h["t"], tz=timezone.utc).strftime("%Y-%m-%d"),
                "price":        round(h["p"], 2),
                "current_price": round(price, 2),
            })

    df = pd.DataFrame(rows)

    # Merge with existing history rather than overwrite. The API only serves a
    # trailing ~364 days, so appending is what lets local history grow BEYOND
    # one year over time. Dedup on (card_id, date), keeping the newly fetched
    # value so corrections upstream win.
    if os.path.exists(HISTORY_PARQUET):
        old = pd.read_parquet(HISTORY_PARQUET)
        before = len(old)
        df = pd.concat([old, df], ignore_index=True)
        df = df.drop_duplicates(subset=["card_id", "date"], keep="last")
        added = len(df) - before
        oldest = df["date"].min()
        print(f"\nMerged with existing: {before:,} -> {len(df):,} rows (+{added:,} new)")
        print(f"Local history now reaches back to {oldest}")
    df = df.sort_values(["card_id", "date"])

    df.to_parquet(HISTORY_PARQUET, index=False)
    print(f"Wrote {len(df):,} rows / {df['card_id'].nunique()} cards -> {HISTORY_PARQUET}")
    print(f"Rarity mix: {df.groupby('card_id')['rarity'].first().value_counts().to_dict()}")
    print(f"Alt-art cards: {df.groupby('card_id')['is_alt_art'].first().sum()}")
    print(f"API quota remaining: {quota}")


if __name__ == "__main__":
    main()
