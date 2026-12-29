"""Sealed fetch against a fake JustTCG with a per-minute limit. Run: python test_fetch_sealed.py"""
import json
import os
import tempfile
import time

os.environ["JUSTTCG_API_KEY"] = "test"
import pandas as pd
import requests

import fetch_sealed_incremental as f

ALL = list(f.TARGET_SETS)
state = {}


def fake_get(url, params=None, **kw):
    r = requests.Response()
    r.status_code, body = 200, {"data": []}
    if url.endswith("/cards"):
        state["calls"] += 1
        if state["quota"] is not None and state["calls"] > state["quota"]:
            r.status_code, body = 429, {"code": "DAILY_LIMIT_EXCEEDED"}
        elif state["minute"] >= 9:
            r.status_code, body = 429, {"code": "RATE_LIMIT_EXCEEDED"}
        elif params["set"] != state["empty"]:
            state["minute"] += 1
            body = {"data": [{"id": params["set"], "name": "X Elite Trainer Box", "variants": [
                {"price": 50.0, "priceHistory": [{"t": int(time.time()) - 86400 * d, "p": 40.0 + d} for d in range(4)]}]}]}
    r._content = json.dumps(body).encode()
    return r


def sleep(s):
    if s >= 20:
        state["minute"] = 0


requests.get, time.sleep = fake_get, sleep


def run(quota=None, empty=None, folder=None):
    """Returns (exit message or None, sets saved today, folder)."""
    d = folder or tempfile.mkdtemp()
    f.HISTORY_CSV, f.SNAPSHOT_CSV = os.path.join(d, "h.csv"), os.path.join(d, "s.csv")
    f.FETCH_LOG_JSON, f.AUTO_DISCOVERED_PATH = os.path.join(d, "l.json"), os.path.join(d, "a.json")
    f.TARGET_SETS[:] = ALL
    state.update(calls=0, minute=0, quota=quota, empty=empty)
    msg = None
    try:
        f.main()
    except SystemExit as e:
        msg = str(e)
    h = pd.read_csv(f.HISTORY_CSV)
    assert not h.duplicated(["product_id", "date"]).any()
    assert len(h) == 4 * h.product_id.nunique(), "the 3 missed days are filled in"
    assert (h[h.date == f.TODAY].price == 50).all()
    return msg, h[h.date == f.TODAY].product_id.nunique(), d


n = len(ALL)
assert run()[:2] == (None, n), "per-minute limit: waits, then saves every set"
msg, saved, d = run(quota=5)
assert f"{n - 5} of {n} sets" in msg and saved == 5, "spent quota: keeps what it has and fails"
assert run(folder=d)[:2] == (None, n) and state["calls"] < n + 3, "retry fetches only the missing sets"
msg, saved, _ = run(empty=ALL[3])
assert f"1 of {n} sets" in msg and ALL[3] in msg and saved == n - 1, "empty answer counts as missing"
print("ok")
