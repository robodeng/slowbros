"""
Era registry shared by the dashboard builders (era index, card signals, data, page).

Reads data/era_config.json (written by the vintage fetcher) when present; otherwise
falls back to the three modern eras. Vintage card history comes from
data/vintage/vintage_history.parquet. Both paths can be overridden with the env vars
ERA_CONFIG_PATH / VINTAGE_HISTORY_PATH (used for testing against synthetic data).
"""

import json
import os

import pandas as pd

BASE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
CONFIG = os.environ.get("ERA_CONFIG_PATH", os.path.join(BASE, "data", "era_config.json"))
VINTAGE = os.environ.get("VINTAGE_HISTORY_PATH", os.path.join(BASE, "data", "vintage", "vintage_history.parquet"))
CUT_ENERGY = os.path.join(BASE, "data", "cut_energy_cards.csv")   # energy cards dropped 2026-12-29

# Modern eras built by the existing pipeline (key -> display name, chronological order)
MODERN = [("SWSH", "Sword & Shield"), ("SV", "Scarlet & Violet"), ("ME", "Mega Evolution")]
DEFAULT_ORDER = ["ORIG", "NEO", "PLAT", "HGSS", "XY", "SM", "MISC", "SWSH", "SV", "ME"]


def eras():
    """[{key, name, order, source}] in display order. Always includes the modern eras."""
    out = {}
    if os.path.exists(CONFIG):
        for e in json.load(open(CONFIG)).get("eras", []):
            out[e["key"]] = {"key": e["key"], "name": e["name"],
                             "order": e.get("order", DEFAULT_ORDER.index(e["key"]) if e["key"] in DEFAULT_ORDER else 99),
                             "source": e.get("source", "vintage")}
    for i, (k, n) in enumerate(MODERN):
        out.setdefault(k, {"key": k, "name": n, "order": DEFAULT_ORDER.index(k), "source": "existing"})
        out[k]["source"] = "existing"
    return sorted(out.values(), key=lambda e: e["order"])


def vintage_keys():
    return [e["key"] for e in eras() if e["source"] == "vintage"]


def load_vintage(columns=None):
    """Vintage history with an `era` column, or an empty frame if not built yet."""
    if not os.path.exists(VINTAGE):
        return pd.DataFrame(columns=columns or ["card_id", "era", "date", "price"])
    df = pd.read_parquet(VINTAGE, columns=columns)
    df = df[~df["card_id"].isin(pd.read_csv(CUT_ENERGY)["card_id"])]
    keys = set(vintage_keys())
    return df[df["era"].isin(keys)] if "era" in df.columns and keys else df
