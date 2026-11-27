"""
Builds the published Pokemon Chase Cards artifact HTML from the 3 era JSON
files (produced by build_chase_cards_data.py) and the shared base CSS.

This is the ONE chase-card dashboard going forward — it supersedes the
standalone "Top 10 SIR/IR" and "All SIR/IR Cards" pages (2026-10-28 decision:
maintain this page, not those).

Pure Python, no API calls, no agent. Safe to run as often as needed.
"""

import os
import sys
import json

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "psa", "scripts"))
from _pricecharting import FEE_TIERS

BASE_DIR = os.path.join(os.path.dirname(__file__), "..")
ARTIFACTS_DIR = os.path.join(BASE_DIR, "artifacts")
BASE_CSS = os.path.join(ARTIFACTS_DIR, "_base_style.css")
TEMPLATE = os.path.join(ARTIFACTS_DIR, "chase_cards_template.html")
OUT_HTML = os.path.join(ARTIFACTS_DIR, "chase_cards.html")


SHORT = {"ORIG": "Original", "NEO": "Neo", "PLAT": "Platinum", "HGSS": "HGSS", "XY": "XY",
         "SM": "Sun & Moon", "MISC": "Promos", "SWSH": "SWSH", "SV": "SV", "ME": "ME"}


def era_meta():
    """Era list for the page (display order). eras_meta.json comes from build_chase_cards_data.py;
    rarities/sets for the tab note come from data/era_config.json when present."""
    path = os.path.join(ARTIFACTS_DIR, "eras_meta.json")
    meta = json.load(open(path)) if os.path.exists(path) else [
        {"key": k, "name": n, "source": "existing", "file": f"era_{k.lower()}.json"}
        for k, n in [("SWSH", "Sword & Shield"), ("SV", "Scarlet & Violet"), ("ME", "Mega Evolution")]]
    cfg_path = os.path.join(BASE_DIR, "data", "era_config.json")
    cfg = {e["key"]: e for e in json.load(open(cfg_path)).get("eras", [])} if os.path.exists(cfg_path) else {}
    for m in meta:
        c = cfg.get(m["key"], {})
        m.update(short=SHORT.get(m["key"], m["key"]), group="modern" if m["source"] == "existing" else "vintage",
                 rarities=[r for r in c.get("rarities", []) if r and str(r) != "None"],
                 n_sets=len(c.get("sets", [])), refresh_days=int(c.get("refresh_days", 1)))
    return meta


def main():
    meta = era_meta()
    eras = {}
    for m in meta:
        with open(os.path.join(ARTIFACTS_DIR, m["file"])) as f:
            eras[m["name"]] = json.load(f)

    base_css = open(BASE_CSS).read()
    template = open(TEMPLATE).read()

    html = template.replace("__BASE_CSS__", base_css)
    html = html.replace("const ERAS = __ERAS_JSON__;",
                         "const ERAS = " + json.dumps(eras, separators=(",", ":")) + ";")
    html = html.replace("const ERA_META = __ERA_META_JSON__;",
                        "const ERA_META = " + json.dumps(meta, separators=(",", ":")) + ";")
    assert "__ERA_META_JSON__" not in html, "era meta placeholder substitution failed"

    # Set retention curves (build_retention_data.py) + typical bottom day per era (card signals)
    ret = json.load(open(os.path.join(ARTIFACTS_DIR, "retention_data.json")))
    sig_path = os.path.join(BASE_DIR, "data", "card_signals.parquet")
    ref = {}
    if os.path.exists(sig_path):
        import pandas as pd
        sg = pd.read_parquet(sig_path)
        sg = sg[sg["release_observed"] & sg["nadir_confirmed"]]
        ref = {e: int(v["nadir_day"].median()) for e, v in sg.groupby("era") if len(v) >= 5}
    # SV (only Destined Rivals tracked from release) and SWSH (none): prefer the typical bottom
    # from the PriceCharting monthly launch curves (every set) when it's available
    ref.update(ret.get("ref_nadir_day_pc") or {})
    retention = {"as_of": ret.get("as_of"), "ref_nadir_day": ref,
                 "sets": {k: {"era": v["era"], "release": v["release_date"], "age": v["age_days"], "cards": v["cards"],
                              "src": v.get("src", "justtcg_daily"),
                              "raw": [v["curve_raw"][m].get("vw", v["curve_raw"][m]["p50"]) for m in sorted(v["curve_raw"], key=int)],
                              "adj": [v["curve_adj"][m].get("vw", v["curve_adj"][m]["p50"]) for m in sorted(v["curve_adj"], key=int)]}
                          for k, v in ret["sets"].items()}}
    for k, v in ret["sets"].items():
        retention["sets"][k].update(start=0, late=False)
    # Only sets tracked from release: the panel answers "when does a set bottom after launch?"
    html = html.replace("const RETENTION = __RETENTION_JSON__;",
                        "const RETENTION = " + json.dumps(retention, separators=(",", ":")) + ";")
    assert "__RETENTION_JSON__" not in html, "retention placeholder substitution failed"

    with open(os.path.join(ARTIFACTS_DIR, "era_index.json")) as f:
        html = html.replace("const ERA_INDEX = __ERA_INDEX_JSON__;",
                            "const ERA_INDEX = " + f.read() + ";")
    assert "__ERA_INDEX_JSON__" not in html, "era index placeholder substitution failed"
    html = html.replace("const PSA_FEES = __PSA_FEES_JSON__;",
                         "const PSA_FEES = " + json.dumps(FEE_TIERS) + ";")

    art_path = os.path.join(ARTIFACTS_DIR, "art_index.json")     # build_card_art.py; null = CDN fallback
    html = html.replace("const ART = __ART_JSON__;",
                        "const ART = " + (open(art_path).read() if os.path.exists(art_path) else "null") + ";")
    assert "__ART_JSON__" not in html, "card art placeholder substitution failed"
    assert "__PSA_FEES_JSON__" not in html, "fee table placeholder substitution failed"
    assert "__BASE_CSS__" not in html, "base CSS placeholder substitution failed"
    assert "__ERAS_JSON__" not in html, "data placeholder substitution failed"
    assert html.count("{") == html.count("}"), "brace mismatch after substitution"

    open(OUT_HTML, "w").write(html)

    total = sum(len(v) for v in eras.values())
    print(f"Wrote {OUT_HTML} ({len(html)/1024/1024:.2f} MB, {total} cards across {len(eras)} eras)")
    for k, v in eras.items():
        print(f"  {k}: {len(v)} cards")


if __name__ == "__main__":
    main()
