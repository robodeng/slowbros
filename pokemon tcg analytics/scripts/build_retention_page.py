"""
Injects retention_data.json + _base_style.css into retention_template.html,
writing the ready-to-publish artifacts/retention_curves.html.

Pure Python, no API calls. Run after build_retention_data.py.
"""

import os
import json

BASE_DIR = os.path.join(os.path.dirname(__file__), "..")
ARTIFACTS_DIR = os.path.join(BASE_DIR, "artifacts")
BASE_CSS = os.path.join(ARTIFACTS_DIR, "_base_style.css")
TEMPLATE = os.path.join(ARTIFACTS_DIR, "retention_template.html")
DATA = os.path.join(ARTIFACTS_DIR, "retention_data.json")
OUT_HTML = os.path.join(ARTIFACTS_DIR, "retention_curves.html")


def main():
    data_json = open(DATA).read()
    base_css = open(BASE_CSS).read()
    template = open(TEMPLATE).read()

    html = template.replace("__BASE_CSS__", base_css)
    html = html.replace("const D = __DATA_JSON__;", f"const D = {data_json};")

    assert "__BASE_CSS__" not in html
    assert "__DATA_JSON__" not in html
    assert html.count("{") == html.count("}"), "brace mismatch after substitution"

    open(OUT_HTML, "w").write(html)
    data = json.loads(data_json)
    print(f"Wrote {OUT_HTML} ({len(html)/1024:.0f} KB, "
          f"{data['n_release_observed_sets']} release-observed sets, as of {data['as_of']})")


if __name__ == "__main__":
    main()
