"""
Builds reports/pull_rate_board.html (published as an Artifact) from the pull-rate board CSVs.
Run after build_pull_rate_table.py.
"""
import json, os
import numpy as np
import pandas as pd

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
B = pd.read_csv(os.path.join(ROOT, "..", "pokemon tcg analytics", "data", "pull_rates", "set_pull_rate_board.csv"))
OUT = os.path.join(ROOT, "reports", "pull_rate_board.html")


def clean(v):
    if isinstance(v, (float, np.floating)):
        return None if np.isnan(v) else round(float(v), 2)
    if isinstance(v, (np.integer,)):
        return int(v)
    return v


rows = [{k: clean(v) for k, v in r.items()} for r in B.to_dict("records")]
for r in rows:
    r["era"] = "Mega Evolution" if r["set_id"].startswith("me") else "Scarlet & Violet"
    r["short"] = {"Scarlet & Violet Base Set": "SV Base", "Scarlet & Violet 151": "151"}.get(
        r["set"].split(": ", 1)[-1], r["set"].split(": ", 1)[-1])
data = dict(rows=rows, asof=pd.Timestamp.today().strftime("%b %-d, %Y"))
html = open(os.path.join(ROOT, "scripts", "pull_rate_page_template.html")).read()
html = html.replace("/*__DATA__*/null", json.dumps(data, separators=(",", ":")))
os.makedirs(os.path.dirname(OUT), exist_ok=True)
open(OUT, "w").write(html)
print("wrote", OUT, f"{os.path.getsize(OUT) / 1e3:.0f} KB")
