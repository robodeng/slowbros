"""
Daily data integrity and coverage QA for all three Pokemon TCG databases.

Checks per database:
  SIR/IR history   — gap detection, stale sets, missing cards vs API
  Sealed history   — gap detection, stale products, price anomalies
  Set value daily  — gap detection, stale sets, zero-value dates

Output:
  data/qa_report_YYYY-MM-DD.json  — machine-readable, ingested by HTML report
  Prints human-readable summary to stdout (captured by launchd log)

Exit code:
  0 — all checks passed (or only warnings)
  1 — one or more CRITICAL failures
"""

import os, sys, json, re, time
from datetime import datetime, date as _date, timedelta, timezone
from collections import defaultdict

import requests
import pandas as pd
import numpy as np
from dotenv import load_dotenv

load_dotenv()
API_KEY  = os.environ["JUSTTCG_API_KEY"]
BASE_URL = "https://api.justtcg.com/v1"
HEADERS  = {"x-api-key": API_KEY}

BASE              = os.path.dirname(os.path.abspath(__file__))
SIR_HISTORY       = os.path.join(BASE, "../data/sir_history_cache.parquet")
SIR_SNAPSHOT      = os.path.join(BASE, "../data/sir_snapshot_cache.parquet")
SEALED_HISTORY    = os.path.join(BASE, "../../pokemon sealed analytics/data/sealed_history_cache.csv")
SET_VALUE_HISTORY = os.path.join(BASE, "../data/set_value_history.parquet")
QA_DIR            = os.path.join(BASE, "../data/qa")

TARGET_RARITIES = {"Special Illustration Rare", "Illustration Rare"}

# Maximum acceptable gap (days) before flagging as a hole
GAP_WARN_DAYS     = 4    # warn
GAP_CRIT_DAYS     = 10   # critical
# Maximum age of most-recent date before flagging as stale
STALE_WARN_DAYS   = 2
STALE_CRIT_DAYS   = 5
# Price sanity — flag if a card's price jumps/drops by this factor in a single day
PRICE_SPIKE_RATIO = 3.0


# ── Helpers ───────────────────────────────────────────────────────────────────

def today_str() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def days_since(date_str: str) -> int:
    return (datetime.now(timezone.utc).date() - _date.fromisoformat(date_str)).days


def find_gaps(sorted_dates: list[str]) -> list[tuple[str, str, int]]:
    """Return list of (gap_start, gap_end, gap_days) for consecutive date gaps > 1."""
    gaps = []
    for i in range(1, len(sorted_dates)):
        a = _date.fromisoformat(sorted_dates[i - 1])
        b = _date.fromisoformat(sorted_dates[i])
        delta = (b - a).days
        if delta > 1:
            gaps.append((sorted_dates[i - 1], sorted_dates[i], delta))
    return gaps


def severity(gaps: list, stale_days: int) -> str:
    if stale_days >= STALE_CRIT_DAYS:
        return "CRITICAL"
    if stale_days >= STALE_WARN_DAYS:
        return "WARN"
    if any(g[2] >= GAP_CRIT_DAYS for g in gaps):
        return "CRITICAL"
    if any(g[2] >= GAP_WARN_DAYS for g in gaps):
        return "WARN"
    return "OK"


# ── API card count lookup ─────────────────────────────────────────────────────

_api_card_counts: dict[str, int] = {}

def api_card_count(set_id: str) -> int:
    """Return number of SIR/IR cards in set per API (cached)."""
    if set_id in _api_card_counts:
        return _api_card_counts[set_id]
    count, offset = 0, 0
    while True:
        try:
            r = requests.get(
                f"{BASE_URL}/cards",
                headers=HEADERS,
                params={"set": set_id, "limit": 20, "offset": offset},
                timeout=20,
            )
            if r.status_code != 200:
                break
            data = r.json()
            for c in data.get("data", []):
                if c.get("rarity") in TARGET_RARITIES:
                    count += 1
            if not data.get("meta", {}).get("hasMore", False):
                break
            offset += 20
            time.sleep(0.5)
        except Exception:
            break
    _api_card_counts[set_id] = count
    return count


# ── Check 1: SIR/IR history ───────────────────────────────────────────────────

def check_sir_history() -> dict:
    result = {"db": "sir_history", "sets": {}, "summary": {}}

    if not os.path.exists(SIR_HISTORY):
        result["summary"] = {"status": "CRITICAL", "message": "File missing"}
        return result

    df = pd.read_parquet(SIR_HISTORY)
    nm = df[(df["condition"] == "Near Mint") & (df["printing"] == "Holofoil")]
    today = today_str()

    total_gaps_warn = 0
    total_gaps_crit = 0
    total_stale = 0
    total_missing_cards = 0
    set_results = {}

    for set_id, grp in nm.groupby("set_id"):
        dates = sorted(grp["date"].unique())
        if not dates:
            continue

        # Gap check
        gaps = find_gaps(dates)
        big_gaps = [(a, b, d) for a, b, d in gaps if d >= GAP_WARN_DAYS]
        crit_gaps = [(a, b, d) for a, b, d in gaps if d >= GAP_CRIT_DAYS]

        # Staleness
        stale_days = days_since(dates[-1])

        # Card coverage vs API
        local_cards = grp["card_id"].nunique()
        api_cards = api_card_count(set_id)
        missing = max(0, api_cards - local_cards)

        # Price spike check (per card)
        price_spikes = []
        for card_id, cgrp in grp.groupby("card_id"):
            prices = cgrp.sort_values("date")["price"].values
            if len(prices) < 2:
                continue
            ratios = np.where(prices[:-1] > 0, prices[1:] / prices[:-1], 1.0)
            if np.any(ratios > PRICE_SPIKE_RATIO) or np.any(ratios < 1 / PRICE_SPIKE_RATIO):
                price_spikes.append(card_id)

        sev = severity(crit_gaps or big_gaps, stale_days)
        if missing > 0:
            sev = "WARN" if sev == "OK" else sev

        set_results[set_id] = {
            "status":        sev,
            "dates":         len(dates),
            "date_range":    f"{dates[0]} → {dates[-1]}",
            "stale_days":    stale_days,
            "local_cards":   local_cards,
            "api_cards":     api_cards,
            "missing_cards": missing,
            "gaps_warn":     len(big_gaps),
            "gaps_crit":     len(crit_gaps),
            "worst_gap":     max((g[2] for g in gaps), default=0),
            "price_spikes":  len(price_spikes),
            "gap_detail":    [{"from": a, "to": b, "days": d} for a, b, d in big_gaps[:5]],
        }

        if crit_gaps:
            total_gaps_crit += 1
        if big_gaps:
            total_gaps_warn += 1
        if stale_days >= STALE_WARN_DAYS:
            total_stale += 1
        if missing > 0:
            total_missing_cards += missing

    overall = "OK"
    if total_gaps_crit > 0 or any(v["stale_days"] >= STALE_CRIT_DAYS for v in set_results.values()):
        overall = "CRITICAL"
    elif total_gaps_warn > 0 or total_stale > 0 or total_missing_cards > 0:
        overall = "WARN"

    result["sets"] = set_results
    result["summary"] = {
        "status":              overall,
        "total_sets":          len(set_results),
        "sets_with_gaps_warn": total_gaps_warn,
        "sets_with_gaps_crit": total_gaps_crit,
        "sets_stale":          total_stale,
        "missing_cards_total": total_missing_cards,
        "total_rows":          len(df),
        "total_nm_holo_rows":  len(nm),
    }
    return result


# ── Check 2: Sealed history ───────────────────────────────────────────────────

def check_sealed_history() -> dict:
    result = {"db": "sealed_history", "products": {}, "summary": {}}

    if not os.path.exists(SEALED_HISTORY):
        result["summary"] = {"status": "CRITICAL", "message": "File missing"}
        return result

    df = pd.read_csv(SEALED_HISTORY)
    if "date" not in df.columns or "product_id" not in df.columns:
        result["summary"] = {"status": "CRITICAL", "message": "Schema mismatch — missing date or product_id column"}
        return result

    # Only check gaps in the last 30 days — older gaps are expected for a recently-started DB
    cutoff = (datetime.now(timezone.utc).date() - timedelta(days=30)).isoformat()

    total_gaps_warn = 0
    total_stale = 0
    product_results = {}

    for pid, grp in df.groupby("product_id"):
        dates = sorted(grp["date"].astype(str).unique())
        if not dates:
            continue

        recent_dates = [d for d in dates if d >= cutoff]
        gaps = find_gaps(recent_dates) if len(recent_dates) > 1 else []
        big_gaps = [(a, b, d) for a, b, d in gaps if d >= GAP_WARN_DAYS]
        stale_days = days_since(dates[-1])

        # Price sanity
        prices = grp.sort_values("date")["price"].values
        spikes = 0
        if len(prices) > 1:
            ratios = np.where(prices[:-1] > 0, prices[1:] / prices[:-1], 1.0)
            spikes = int(np.sum((ratios > PRICE_SPIKE_RATIO) | (ratios < 1 / PRICE_SPIKE_RATIO)))

        sev = severity(big_gaps, stale_days)
        pname = grp["product_name"].iloc[0] if "product_name" in grp.columns else pid

        product_results[pid] = {
            "status":      sev,
            "name":        pname[:60],
            "dates":       len(dates),
            "stale_days":  stale_days,
            "gaps_warn":   len(big_gaps),
            "worst_gap":   max((g[2] for g in gaps), default=0),
            "price_spikes": spikes,
        }

        if big_gaps:
            total_gaps_warn += 1
        if stale_days >= STALE_WARN_DAYS:
            total_stale += 1

    overall = "OK"
    if any(v["stale_days"] >= STALE_CRIT_DAYS for v in product_results.values()):
        overall = "CRITICAL"
    elif total_gaps_warn > 0 or total_stale > 0:
        overall = "WARN"

    result["products"] = product_results
    result["summary"] = {
        "status":               overall,
        "total_products":       len(product_results),
        "products_with_gaps":   total_gaps_warn,
        "products_stale":       total_stale,
        "total_rows":           len(df),
    }
    return result


# ── Check 3: Set value history ────────────────────────────────────────────────

def check_set_value_history() -> dict:
    result = {"db": "set_value_history", "sets": {}, "summary": {}}

    if not os.path.exists(SET_VALUE_HISTORY):
        result["summary"] = {"status": "WARN", "message": "File not yet created — run fetch_set_value_daily.py"}
        return result

    df = pd.read_parquet(SET_VALUE_HISTORY)
    total_gaps_warn = 0
    total_stale = 0
    zero_dates = 0
    set_results = {}

    for set_id, grp in df.groupby("set_id"):
        dates = sorted(grp["date"].astype(str).unique())
        if not dates:
            continue

        gaps = find_gaps(dates)
        big_gaps = [(a, b, d) for a, b, d in gaps if d >= GAP_WARN_DAYS]
        stale_days = days_since(dates[-1])
        zeros = int((grp["filtered_value_usd"] == 0).sum())

        sev = severity(big_gaps, stale_days)
        if zeros > 0 and sev == "OK":
            sev = "WARN"

        set_results[set_id] = {
            "status":           sev,
            "set_name":         grp["set_name"].iloc[0],
            "dates":            len(dates),
            "stale_days":       stale_days,
            "gaps_warn":        len(big_gaps),
            "worst_gap":        max((g[2] for g in gaps), default=0),
            "zero_value_dates": zeros,
            "latest_total":     round(float(grp.sort_values("date")["filtered_value_usd"].iloc[-1]), 2),
        }

        if big_gaps:
            total_gaps_warn += 1
        if stale_days >= STALE_WARN_DAYS:
            total_stale += 1
        zero_dates += zeros

    overall = "OK"
    if any(v["stale_days"] >= STALE_CRIT_DAYS for v in set_results.values()):
        overall = "CRITICAL"
    elif total_gaps_warn > 0 or total_stale > 0 or zero_dates > 0:
        overall = "WARN"

    result["sets"] = set_results
    result["summary"] = {
        "status":            overall,
        "total_sets":        len(set_results),
        "sets_with_gaps":    total_gaps_warn,
        "sets_stale":        total_stale,
        "zero_value_dates":  zero_dates,
        "total_rows":        len(df),
    }
    return result


# ── Report builder ────────────────────────────────────────────────────────────

def print_section(title: str, summary: dict):
    status = summary.get("status", "?")
    icon = {"OK": "✓", "WARN": "⚠", "CRITICAL": "✗"}.get(status, "?")
    print(f"\n{icon} {title}  [{status}]")
    for k, v in summary.items():
        if k != "status":
            print(f"    {k}: {v}")


def main():
    today = today_str()
    print(f"{'='*65}")
    print(f"Pokemon TCG — Data Integrity QA — {today}")
    print(f"{'='*65}")

    results = {}
    exit_code = 0

    print("\n[1/3] Checking SIR/IR history (API card count check included)…")
    sir = check_sir_history()
    results["sir_history"] = sir
    print_section("SIR/IR History", sir["summary"])

    # Print per-set detail for anything not OK
    for sid, s in sir.get("sets", {}).items():
        if s["status"] != "OK":
            gaps_str = f"  gaps: {s['gaps_warn']} warn / {s['gaps_crit']} crit (worst={s['worst_gap']}d)" if s["gaps_warn"] else ""
            missing_str = f"  missing cards: {s['missing_cards']}/{s['api_cards']}" if s["missing_cards"] else ""
            stale_str = f"  stale: {s['stale_days']}d" if s["stale_days"] >= STALE_WARN_DAYS else ""
            spike_str = f"  price spikes: {s['price_spikes']}" if s["price_spikes"] else ""
            print(f"    [{s['status']}] {sid}{gaps_str}{missing_str}{stale_str}{spike_str}")
            for g in s.get("gap_detail", []):
                print(f"           gap: {g['from']} → {g['to']} ({g['days']}d)")

    print("\n[2/3] Checking sealed product history…")
    sealed = check_sealed_history()
    results["sealed_history"] = sealed
    print_section("Sealed History", sealed["summary"])

    for pid, p in sealed.get("products", {}).items():
        if p["status"] != "OK":
            print(f"    [{p['status']}] {p['name']}  stale={p['stale_days']}d  gaps={p['gaps_warn']}  spikes={p['price_spikes']}")

    print("\n[3/3] Checking set value history…")
    sv = check_set_value_history()
    results["set_value_history"] = sv
    print_section("Set Value History", sv["summary"])

    for sid, s in sv.get("sets", {}).items():
        if s["status"] != "OK":
            print(f"    [{s['status']}] {s['set_name']}  stale={s['stale_days']}d  gaps={s['gaps_warn']}  zeros={s['zero_value_dates']}")

    # Overall
    statuses = [r["summary"]["status"] for r in results.values()]
    if "CRITICAL" in statuses:
        overall = "CRITICAL"
        exit_code = 1
    elif "WARN" in statuses:
        overall = "WARN"
    else:
        overall = "OK"

    print(f"\n{'='*65}")
    print(f"OVERALL: {overall}")
    print(f"{'='*65}\n")

    # Write JSON report
    os.makedirs(QA_DIR, exist_ok=True)
    report_path = os.path.join(QA_DIR, f"qa_report_{today}.json")
    with open(report_path, "w") as f:
        json.dump({
            "run_at": datetime.now(timezone.utc).isoformat(),
            "overall_status": overall,
            "checks": results,
        }, f, indent=2, default=str)

    # Also write latest symlink-equivalent (always-overwrite latest)
    latest_path = os.path.join(QA_DIR, "qa_report_latest.json")
    with open(latest_path, "w") as f:
        json.dump({
            "run_at": datetime.now(timezone.utc).isoformat(),
            "overall_status": overall,
            "checks": results,
        }, f, indent=2, default=str)

    print(f"Report saved → {report_path}")
    sys.exit(exit_code)


if __name__ == "__main__":
    main()
