"""
Incremental sealed product price fetcher for Pokemon TCG.
Tracks ETBs, Pokemon Center ETBs, and Booster Boxes across SV + ME era sets.

Dedup layers:
  1. fetch_log.json — skip entire set if fetched today
  2. (product_id, date) key in history cache — skip duplicate daily rows

Output:
  data/sealed_history_cache.csv  — append-only daily history
  data/sealed_snapshot_cache.csv — rewritten each run, top products
  data/sealed_fetch_log.json     — last fetch date per set
"""

import os, sys, json, time, requests
import pandas as pd
from datetime import datetime, timezone, date

sys.path.insert(0, os.path.dirname(__file__))
from _set_discovery import discover_new_sets  # noqa: E402
from dotenv import load_dotenv

load_dotenv()
API_KEY  = os.environ["JUSTTCG_API_KEY"]
BASE_URL = "https://api.justtcg.com/v1"
HEADERS  = {"x-api-key": API_KEY}

DATA_DIR       = os.path.join(os.path.dirname(__file__), "..", "data")
HISTORY_CSV    = os.path.join(DATA_DIR, "sealed_history_cache.csv")
SNAPSHOT_CSV   = os.path.join(DATA_DIR, "sealed_snapshot_cache.csv")
FETCH_LOG_JSON = os.path.join(DATA_DIR, "sealed_fetch_log.json")
AUTO_DISCOVERED_PATH = os.path.join(DATA_DIR, "auto_discovered_sets.json")
SET_ID_PREFIXES = ("sv", "me")  # Scarlet & Violet / Mega Evolution eras —
                                  # see _set_discovery.py header for why this
                                  # prefix filter is safe for these two eras

TODAY    = date.today().isoformat()
SLEEP    = 0.2
HISTORY_DURATION = "180d"   # past daily prices come with the same request, so missed days refill
REFETCH_DAYS = 1   # always refetch sealed — products change price daily


# ── MSRP table (USD) ────────────────────────────────────────────────────────
# Source: Pokemon official / retailer listings
MSRP = {
    # product name keyword → MSRP
    "Booster Box":                     143.64,
    "Pokemon Center Elite Trainer Box": 64.99,
    "Elite Trainer Box":                49.99,
    "Booster Bundle":                   29.99,
}

def msrp_for(name):
    for keyword, price in MSRP.items():
        if keyword in name:
            return price
    return None


# ── Product category classifier ──────────────────────────────────────────────
def product_category(name):
    n = name.lower()
    if "half booster box" in n:
        return "Other"
    if "pokemon center elite trainer box" in n:
        return "PC ETB"
    if "elite trainer box" in n and "case" not in n:
        return "ETB"
    if "booster box" in n and "case" not in n:
        return "Booster Box"
    if "booster bundle" in n and "case" not in n:
        return "Booster Bundle"
    return "Other"


def _probe_has_target_categories(set_id):
    """One cheap request: does this set have any sealed product in a tracked
    category (PC ETB / ETB / Booster Box)? True/False, or None if the check
    itself failed (network/quota) — retry next run rather than record empty."""
    try:
        products = fetch_sealed_products(set_id)
    except Exception as e:
        print(f"      probe failed for {set_id}: {e}")
        return None
    return any(product_category(p["name"]) in TARGET_CATEGORIES for p in products)


# ── Sets to track ────────────────────────────────────────────────────────────
TARGET_SETS = [
    "sv01-scarlet-violet-base-set-pokemon",
    "sv02-paldea-evolved-pokemon",
    "sv03-obsidian-flames-pokemon",
    "sv-scarlet-violet-151-pokemon",
    "sv04-paradox-rift-pokemon",
    "sv-paldean-fates-pokemon",
    "sv05-temporal-forces-pokemon",
    "sv06-twilight-masquerade-pokemon",
    "sv-shrouded-fable-pokemon",
    "sv07-stellar-crown-pokemon",
    "sv08-surging-sparks-pokemon",
    "sv-prismatic-evolutions-pokemon",
    "sv09-journey-together-pokemon",
    "sv10-destined-rivals-pokemon",
    "sv-black-bolt-pokemon",
    "sv-white-flare-pokemon",
    "me01-mega-evolution-pokemon",
    "me02-phantasmal-flames-pokemon",
    "me-ascended-heroes-pokemon",
    "me03-perfect-order-pokemon",
    "me04-chaos-rising-pokemon",
]

# ── Release dates (for ROI/age calculations) ─────────────────────────────────
SET_RELEASE = {
    "sv01-scarlet-violet-base-set-pokemon":  "2023-03-31",
    "sv02-paldea-evolved-pokemon":           "2023-06-09",
    "sv03-obsidian-flames-pokemon":          "2023-08-11",
    "sv-scarlet-violet-151-pokemon":         "2023-09-22",
    "sv04-paradox-rift-pokemon":             "2023-11-03",
    "sv-paldean-fates-pokemon":              "2024-01-26",
    "sv05-temporal-forces-pokemon":          "2024-03-22",
    "sv06-twilight-masquerade-pokemon":      "2024-05-24",
    "sv-shrouded-fable-pokemon":             "2024-08-02",
    "sv07-stellar-crown-pokemon":            "2024-09-13",
    "sv08-surging-sparks-pokemon":           "2024-11-08",
    "sv-prismatic-evolutions-pokemon":       "2025-01-17",
    "sv09-journey-together-pokemon":         "2025-03-28",
    "sv10-destined-rivals-pokemon":          "2025-05-30",
    "sv-black-bolt-pokemon":                 "2025-07-18",
    "sv-white-flare-pokemon":                "2025-07-18",
    "me01-mega-evolution-pokemon":           "2025-05-02",
    "me02-phantasmal-flames-pokemon":        "2025-07-25",
    "me-ascended-heroes-pokemon":            "2025-09-12",
    "me03-perfect-order-pokemon":            "2025-11-14",
    "me04-chaos-rising-pokemon":             "2026-01-23",
}

TARGET_CATEGORIES = {"PC ETB", "ETB", "Booster Box"}


class QuotaSpent(Exception):
    """Daily or monthly JustTCG quota used up: waiting won't help."""


def get_with_wait(params):
    """GET /cards, waiting out the per-minute limit. Both limits answer 429, so tell them apart by body."""
    for _ in range(6):
        resp = requests.get(f"{BASE_URL}/cards", headers=HEADERS, params=params, timeout=30)
        if resp.status_code != 429:
            break
        if "DAILY_LIMIT" in resp.text or "MONTHLY_LIMIT" in resp.text:
            raise QuotaSpent("JustTCG request limit reached")
        print("      per-minute limit, waiting 20s", flush=True)
        time.sleep(20)
    resp.raise_for_status()
    return resp


def fetch_sealed_products(set_id):
    rows = []
    offset = 0
    limit  = 100
    while True:
        resp = get_with_wait({"set": set_id, "condition": "Sealed", "limit": limit, "offset": offset,
                              "priceHistoryDuration": HISTORY_DURATION})
        data = resp.json().get("data", [])
        if not data:
            break
        rows.extend(data)
        if len(data) < limit:
            break
        offset += limit
    return rows


def product_to_row(prod, set_id, today_str):
    """Extract one snapshot row from a sealed product API response."""
    v = prod["variants"][0] if prod.get("variants") else {}
    return {
        "product_id":       prod["id"],
        "product_name":     prod["name"],
        "set_id":           set_id,
        "set_name":         prod.get("set_name", ""),
        "category":         product_category(prod["name"]),
        "msrp":             msrp_for(prod["name"]),
        "tcgplayer_id":     prod.get("tcgplayerId"),
        "date":                today_str,
        "price":               v.get("price"),
        "price_7d_chg":        v.get("priceChange7d"),
        "price_30d_chg":       v.get("priceChange30d"),
        "price_90d_chg":       v.get("priceChange90d"),
        "min_price_1y":        v.get("minPrice1y"),
        "max_price_1y":        v.get("maxPrice1y"),
        "min_price_alltime":   v.get("minPriceAllTime"),
        "max_price_alltime":   v.get("maxPriceAllTime"),
        "avg_price_7d":        v.get("avgPrice7d"),
        "avg_price_30d":       v.get("avgPrice30d"),
        "avg_price_90d":       v.get("avgPrice90d"),
        "cov_price_30d":       v.get("covPrice30d"),
        "cov_price_90d":       v.get("covPrice90d"),
        "trend_slope_30d":     v.get("trendSlope30d"),
        "trend_slope_90d":     v.get("trendSlope90d"),
        "price_changes_7d":    v.get("priceChangesCount7d"),
        "price_changes_30d":   v.get("priceChangesCount30d"),
        "min_price_7d":        v.get("minPrice7d"),
        "max_price_7d":        v.get("maxPrice7d"),
        "stddev_price_30d":    v.get("stddevPopPrice30d"),
    }


def missed_day_rows(prod, row, existing_keys):
    """Rows for past days not saved yet: price only, since JustTCG's other stats describe today."""
    base = {k: row[k] for k in ("product_id", "product_name", "set_id", "set_name", "category", "msrp", "tcgplayer_id")}
    out = []
    for h in (prod.get("variants") or [{}])[0].get("priceHistory") or []:
        day = datetime.fromtimestamp(h["t"], tz=timezone.utc).strftime("%Y-%m-%d")
        if h.get("p") and day < TODAY and (row["product_id"], day) not in existing_keys:
            existing_keys.add((row["product_id"], day))
            out.append({**dict.fromkeys(row), **base, "date": day, "price": round(h["p"], 2)})
    return out


def load_fetch_log():
    if os.path.exists(FETCH_LOG_JSON):
        with open(FETCH_LOG_JSON) as f:
            return json.load(f)
    return {}


def save_fetch_log(log):
    with open(FETCH_LOG_JSON, "w") as f:
        json.dump(log, f, indent=2)


def load_existing_keys():
    if not os.path.exists(HISTORY_CSV):
        return set()
    df = pd.read_csv(HISTORY_CSV, usecols=["product_id", "date"])
    return set(zip(df["product_id"], df["date"]))


def main():
    print(f"Sealed product fetch — {TODAY}")
    print(f"Target categories: {TARGET_CATEGORIES}\n")

    newly_active = discover_new_sets(
        base_url=BASE_URL, headers=HEADERS, known_set_ids=set(TARGET_SETS),
        sidecar_path=AUTO_DISCOVERED_PATH, probe_fn=_probe_has_target_categories,
        prefixes=SET_ID_PREFIXES,
    )
    if newly_active:
        print(f"Auto-discovery: added {len(newly_active)} new set(s) to this run: {list(newly_active.keys())}\n")
        for sid, rel in newly_active.items():
            TARGET_SETS.append(sid)
            SET_RELEASE[sid] = rel or TODAY

    fetch_log    = load_fetch_log()
    existing_keys = load_existing_keys()

    print(f"Existing row keys: {len(existing_keys):,}")
    print()

    new_rows = []

    for i, set_id in enumerate(TARGET_SETS, 1):
        last_fetch = fetch_log.get(set_id, "never")

        if last_fetch == TODAY:
            print(f"[{i:2d}/{len(TARGET_SETS)}] SKIP (fetched today)  {set_id}")
            continue

        print(f"[{i:2d}/{len(TARGET_SETS)}] FETCH {set_id}  (last={last_fetch})", flush=True)
        try:
            products = fetch_sealed_products(set_id)
        except QuotaSpent as e:
            print(f"  ✗ {e}")
            break
        except Exception as e:
            print(f"  ✗ Error: {e}")
            continue
        if not any(product_category(p["name"]) in TARGET_CATEGORIES for p in products):
            print("  ✗ Error: no ETBs or booster boxes returned")
            continue

        fetched = 0
        for prod in products:
            cat = product_category(prod["name"])
            if cat not in TARGET_CATEGORIES:
                continue
            row = product_to_row(prod, set_id, TODAY)
            new_rows += missed_day_rows(prod, row, existing_keys)
            key = (row["product_id"], TODAY)
            if key in existing_keys:
                continue
            new_rows.append(row)
            existing_keys.add(key)
            fetched += 1

        print(f"  → {fetched} products kept")
        fetch_log[set_id] = TODAY
        save_fetch_log(fetch_log)
        time.sleep(SLEEP)

    print(f"\nNew rows to append: {len(new_rows)}")

    if new_rows:
        df_new = pd.DataFrame(new_rows)
        if os.path.exists(HISTORY_CSV):
            df_new.to_csv(HISTORY_CSV, mode="a", header=False, index=False)
        else:
            df_new.to_csv(HISTORY_CSV, index=False)
        print(f"Appended {len(new_rows)} rows → {HISTORY_CSV}")
    else:
        print("Nothing new to append.")

    # ── Build snapshot ────────────────────────────────────────────────────────
    if not os.path.exists(HISTORY_CSV):
        print("No history yet — skipping snapshot.")
        return

    df = pd.read_csv(HISTORY_CSV)
    df_today = df[df["date"] == TODAY]

    if df_today.empty:
        # Use latest date per product
        df_today = df.sort_values("date").groupby("product_id").last().reset_index()

    df_today = df_today.copy()
    df_today["roi_vs_msrp"] = df_today.apply(
        lambda r: round((r["price"] / r["msrp"] - 1) * 100, 1) if pd.notna(r["msrp"]) and r["msrp"] > 0 else None,
        axis=1,
    )
    df_today["release_date"] = df_today["set_id"].map(SET_RELEASE)
    df_today = df_today.sort_values(["category", "price"], ascending=[True, False])

    df_today.to_csv(SNAPSHOT_CSV, index=False)
    print(f"\nSnapshot: {len(df_today)} products → {SNAPSHOT_CSV}")

    # ── Summary by category ───────────────────────────────────────────────────
    for cat in ["PC ETB", "ETB", "Booster Box"]:
        sub = df_today[df_today["category"] == cat].copy()
        if sub.empty:
            continue
        print(f"\n── {cat} ({len(sub)}) ──────────────────────────────────")
        print(f"{'Product':<55} {'Price':>8}  {'7d%':>6}  {'30d%':>6}  {'ROI vs MSRP':>12}")
        print("-" * 95)
        for _, r in sub.iterrows():
            roi_str = f"{r['roi_vs_msrp']:+.0f}%" if pd.notna(r.get("roi_vs_msrp")) else "  n/a"
            p7  = f"{r['price_7d_chg']:+.1f}%" if pd.notna(r.get("price_7d_chg")) else "  n/a"
            p30 = f"{r['price_30d_chg']:+.1f}%" if pd.notna(r.get("price_30d_chg")) else "  n/a"
            name = r["product_name"][:54]
            print(f"{name:<55} ${r['price']:>7.2f}  {p7:>6}  {p30:>6}  {roi_str:>12}")

    print(f"\nHistory: {HISTORY_CSV}")
    print(f"Snapshot: {SNAPSHOT_CSV}")

    # Exit non-zero so the job shows as failed and the retry fetches only these sets.
    missing = [s for s in TARGET_SETS if fetch_log.get(s) != TODAY]
    if missing:
        sys.exit(f"INCOMPLETE: no prices today for {len(missing)} of {len(TARGET_SETS)} sets: {', '.join(missing)}")


if __name__ == "__main__":
    main()
