"""python3 website/test_build.py"""
from datetime import date, timedelta

from build import daily, set_row

D = [date(2026, 1, 1) + timedelta(i) for i in range(40)]
a = {d: 10.0 if i < 39 else 11.0 for i, d in enumerate(D)}   # +10% on the last day
b = {d: 500.0 for d in D[5:]}                                 # joins later: must not move the index
r = set_row("x", [a, b], D[-1])
assert r["ix"] == round(100 * 511 / 510, 1) and r["n"] == 2 and r["up"] == 50.0 and r["fp"] == 0, r
assert r["v"][-1] == r["ix"] and r["d0"] == str(D[-1] - timedelta(35)), r

c = {"d0": "2026-01-01", "qe": 0, "dr": [[0, 2], [2, 1]], "pq": [5, 1, 1]}   # two days missing, then one more price
assert list(daily(c, False).values()) == [5, 6, 6, 6, 7]
print("ok")
