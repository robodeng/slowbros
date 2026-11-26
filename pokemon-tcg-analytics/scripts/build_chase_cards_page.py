"""
Builds the published Pokemon Chase Cards artifact HTML from the 3 era JSON
files (produced by build_chase_cards_data.py) and the shared base CSS.

This is the ONE chase-card dashboard going forward — it supersedes the
standalone "Top 10 SIR/IR" and "All SIR/IR Cards" pages (2026-10-28 decision:
maintain this page, not those).

Pure Python, no API calls, no agent. Safe to run as often as needed.
"""

import os
import json

BASE_DIR = os.path.join(os.path.dirname(__file__), "..")
ARTIFACTS_DIR = os.path.join(BASE_DIR, "artifacts")
BASE_CSS = os.path.join(ARTIFACTS_DIR, "_base_style.css")
TEMPLATE = os.path.join(ARTIFACTS_DIR, "chase_cards_template.html")
OUT_HTML = os.path.join(ARTIFACTS_DIR, "chase_cards.html")


def main():
    eras = {}
    for key, fname in [
        ("Sword & Shield", "era_swsh.json"),
        ("Scarlet & Violet", "era_sv.json"),
        ("Mega Evolution", "era_me.json"),
    ]:
        path = os.path.join(ARTIFACTS_DIR, fname)
        with open(path) as f:
            eras[key] = json.load(f)

    base_css = open(BASE_CSS).read()
    template = open(TEMPLATE).read()

    html = template.replace("__BASE_CSS__", base_css)
    html = html.replace("const ERAS = __ERAS_JSON__;",
                         "const ERAS = " + json.dumps(eras, separators=(",", ":")) + ";")

    assert "__BASE_CSS__" not in html, "base CSS placeholder substitution failed"
    assert "__ERAS_JSON__" not in html, "data placeholder substitution failed"
    assert html.count("{") == html.count("}"), "brace mismatch after substitution"

    open(OUT_HTML, "w").write(html)

    total = sum(len(v) for v in eras.values())
    print(f"Wrote {OUT_HTML} ({len(html)/1024/1024:.2f} MB, {total} cards across 3 eras)")
    for k, v in eras.items():
        print(f"  {k}: {len(v)} cards")


if __name__ == "__main__":
    main()
