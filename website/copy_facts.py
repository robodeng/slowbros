# Facts for the written summaries.
#   trends <new eras.json> [<old eras.json>]       print compact facts about what changed
#   merge  <eras.json> <writeups.json>             put the written summaries into eras.json
import json, sys
from datetime import date

# Same screens as the page (keep in sync with index.html)
RAR = {"Special Illustration Rare": "SIR", "Illustration Rare": "IR", "Hyper Rare": "HR", "Secret Rare": "Secret",
       "Amazing Rare": "Amazing", "Shiny Holo Rare": "Shiny", "Rainbow Rare": "Rainbow"}
def title(c):
    import re
    st = re.sub(r"^[A-Z]{2,5}\d*[a-z]?:\s*", "", c["s"])
    m = re.match(r"^(.*?)\s+-\s+(\S+)$", c["n"]); ab = RAR.get(c["r"], "")
    return f"{st} {m.group(1)}{' ' + ab if ab else ''} {m.group(2)}" if m else f"{st} {c['n']}{' ' + ab if ab and ab not in c['n'] else ''}"
def ok(c, as_of):
    fresh = c.get("ld") and (date.fromisoformat(as_of) - date.fromisoformat(c["ld"])).days <= 5
    return not c["bad"] and (c.get("cv") or 0) >= 85 and fresh
def cheap(cs, a, cap=50):
    return sorted([c for c in cs if 3 <= c["p"] <= cap and ok(c, a) and (c["d7"] or 0) >= 5 and (c["ac"] or 0) > 0
                   and (c["rs"] or 0) > 0 and (c["sv"] or 0) >= 150 and (c["pc"] is None or c["pc"] >= 10)], key=lambda c: -c["d7"])
def bigger(cs, a):
    xs = [c for c in cs if c["p"] > 50 and ok(c, a) and (c["d7"] or 0) >= 1.5 and (c["d30"] or 0) > -5 and (c["ac"] or 0) > 0 and (c["rs"] or 0) > 0
          and c["rg"] is not None and c["rg"] <= 55 and (c["ma"] or 0) <= 12 and (c["sv"] or 0) >= 100
          and (c["pc"] is None or c["pc"] >= 8) and c["st"] != "launch"]
    return sorted(xs, key=lambda c: (-(c["bt"] + ((c["rs3"] or 0) > 0) + (c["rg"] <= 35)), -(c["rs"] or 0)))
def brief(c):
    return {"card": title(c), "price": c["p"], "chg_7d": c["d7"], "chg_30d": c["d30"], "range_pos_1y": c["rg"],
            "bottomed": bool(c["bt"]), "sales": c["sv"]}

def trends(new_path, old_path=None):
    N = json.load(open(new_path)); O = json.load(open(old_path)) if old_path else None
    oe = {e["key"]: e for e in (O or {}).get("eras", [])}
    out = {"as_of": N["asOf"], "previous_as_of": (O or {}).get("asOf"), "eras": []}
    for e in N["eras"]:
        a, cs, o = e["asOf"], e["cards"], oe.get(e["key"])
        ch, bg = cheap(cs, a), bigger(cs, a)
        sets = {}
        for c in cs:
            if c["d30"] is not None: sets.setdefault(c["s"], []).append(c["d30"])
        med = sorted((sorted(v)[len(v) // 2], k) for k, v in sets.items() if len(v) >= 5)
        big = sorted([c for c in cs if c["p"] >= 100 and ok(c, a) and c["d30"] is not None], key=lambda c: -c["d30"])
        row = {"era": e["name"], "key": e["key"], "data_as_of": a, "index": e["idx"], "from_peak_pct": e["peak"],
               "peak_date": e["peakDate"], "index_chg_30d": e["chg30"], "share_up_by_window": e["up"],
               "cards": len(cs), "bottomed": sum(c["bt"] for c in cs),
               "weakest_sets_30d_median": [[k, v] for v, k in med[:3]], "strongest_sets_30d_median": [[k, v] for v, k in med[-3:]],
               "top_cheap_upticks": [brief(c) for c in ch[:5]], "top_bigger_turning": [brief(c) for c in bg[:4]],
               "top_100plus_30d": [brief(c) for c in big[:3]], "cheap_count": len(ch), "bigger_count": len(bg)}
        if o:
            oc, ob = {title(c) for c in cheap(o["cards"], o["asOf"])}, {title(c) for c in bigger(o["cards"], o["asOf"])}
            row["previous"] = {"data_as_of": o["asOf"], "index": o["idx"], "index_chg_30d": o["chg30"],
                               "share_up_30d": (o.get("up") or {}).get("30"), "bottomed": sum(c["bt"] for c in o["cards"])}
            row["new_cheap_upticks"] = [brief(c) for c in ch if title(c) not in oc][:5]
            row["new_bigger_turning"] = [brief(c) for c in bg if title(c) not in ob][:4]
        out["eras"].append(row)
    print(json.dumps(out, separators=(",", ":")))

def merge(eras_path, writeups_path):
    E, W = json.load(open(eras_path)), json.load(open(writeups_path))
    E["blurbs"] = {k: v for k, v in (W.get("blurbs") or {}).items() if isinstance(v, str) and v.strip()}
    E["changes"] = {k: [x for x in v if isinstance(x, str)][:4] for k, v in (W.get("changes") or {}).items() if isinstance(v, list)}
    if isinstance(W.get("cheap_blurb"), str): E["cheapBlurb"] = W["cheap_blurb"]
    E["writtenFor"] = E["asOf"]
    json.dump(E, open(eras_path, "w"), separators=(",", ":"), allow_nan=False)
    print("merged", len(E["blurbs"]), "summaries,", sum(len(v) for v in E["changes"].values()), "change notes")

if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "trends": trends(sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else None)
    elif cmd == "merge": merge(sys.argv[2], sys.argv[3])
    else: sys.exit(__doc__ or "usage: trends|merge")
