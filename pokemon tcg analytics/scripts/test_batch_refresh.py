"""By-ID refreshes (jobs 1, 6, 19) against a fake JustTCG: every card arrives, whether the API
takes 100 per request, rejects that, or silently returns only 20. Run: python test_batch_refresh.py"""
import json as json_mod
import os
import sys
import tempfile
import time

os.environ["JUSTTCG_API_KEY"] = "test"
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "vintage"),
                os.path.join(HERE, "../../pokemon swsh sealed analytics/scripts")]
import pandas as pd  # noqa: E402
import requests  # noqa: E402

import fetch_sir_incremental as sir  # noqa: E402
import fetch_swsh_chase_cards as swsh  # noqa: E402
import fetch_vintage as vin  # noqa: E402

time.sleep = lambda s: None
N, SET = 250, "me01-mega-evolution-pokemon"
IDS = [f"c{i:03d}" for i in range(N)]
sizes = []


def fake_api(mode):
    def post(*a, json=None, **kw):
        sizes.append(len(json))
        r = requests.Response()
        r.status_code = 400 if mode == "reject" and len(json) > 20 else 200
        cards = [{"id": b["cardId"], "set": SET, "variants": [
            {"condition": "Near Mint", "printing": "Holofoil", "price": 5.0,
             "priceHistory": [{"t": int(time.time()), "p": 5.0}]}]} for b in json]
        body = {"data": cards[:20] if mode == "truncate" else cards}
        r._content = json_mod.dumps(body if r.status_code == 200 else {"error": "limit"}).encode()
        return r
    requests.post = post
    requests.request = lambda method, url, **kw: post(json=kw["json"])


tmp = tempfile.mkdtemp()
hist = pd.DataFrame({"card_id": IDS, "set_id": SET, "condition": "Near Mint", "printing": "Holofoil",
                     "date": "2026-01-01", "fetched_date": "2026-01-01"})
sir.HISTORY_PARQUET = swsh.HISTORY_PARQUET = os.path.join(tmp, "h.parquet")
hist.to_parquet(sir.HISTORY_PARQUET)
items = pd.DataFrame({c: IDS if "card_id" in c else "x" for c in vin.ITEM_COLS}).assign(printing="Holofoil")
vin.CHECKPOINT = os.path.join(tmp, "cp.json")

for mode, want in (("ok", [100, 100, 50]), ("reject", [100] + [20] * 12 + [10]), ("truncate", [100] + [20] * 12 + [10])):
    fake_api(mode)
    sizes.clear()
    rows, _, _ = sir.refresh_by_id([SET], "2026-12-29", set())
    assert {r["card_id"] for r in rows} == set(IDS) and sizes == want, ("job 1", mode, sizes)
    sizes.clear()
    out, _ = swsh.fetch_frozen_by_id(set(IDS))
    assert [c["id"] for _, c, _, _ in out] == IDS and sizes == want, ("job 6", mode, sizes)
    sizes.clear()
    vin.HISTORY, vin.ACTIVITY = (os.path.join(tmp, f"{mode}_{x}.parquet") for x in "ha")
    st = {"d": {}}
    vin.fetch_history(items, "30d", "d", st)
    assert set(pd.read_parquet(vin.HISTORY).card_id) == set(IDS) and "missing" not in st["d"].values()
    assert sizes == want, ("job 19", mode, sizes)
sizes.clear()
vin.fetch_history(items, "1y", "y", {"y": {}})
assert max(sizes) == 20, "1y history stays at 20 per request"
print("ok")
