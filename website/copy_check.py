# The Long Tail pre-publish validator.
#   python3 -I longtail_validate.py <new eras.json (merged)> <trends.json> [<old eras.json>]
# Prints a JSON report and exits 1 if any check FAILS (warnings do not block).
import json, math, re, sys

KEYS = ["ORIG", "NEO", "PLAT", "HGSS", "XY", "SM", "MISC", "SWSH", "SV", "ME"]
HYPE = ["skyrocket", "explod", "to the moon", "massive", "insane", "huge", "incredible", "must-buy", "must buy",
        "don't miss", "game-changer", "game changer", "soaring", "rocketing", "breakout", "unstoppable"]
fails, warns = [], []
def F(m): fails.append(m)
def W(m): warns.append(m)

def nums_in(obj, out):
    if isinstance(obj, bool) or obj is None: return
    if isinstance(obj, (int, float)):
        if math.isfinite(obj): out.append(float(obj))
    elif isinstance(obj, dict):
        for v in obj.values(): nums_in(v, out)
    elif isinstance(obj, list):
        for v in obj: nums_in(v, out)

def main(new_p, trends_p, old_p=None):
    E = json.load(open(new_p)); T = json.load(open(trends_p)); O = json.load(open(old_p)) if old_p else None
    eras = {e.get("key"): e for e in E.get("eras", [])}

    # 1. Shape and freshness
    if sorted(eras) != sorted(KEYS): F(f"era keys {sorted(eras)} != expected {sorted(KEYS)}")
    if not E.get("asOf"): F("missing asOf")
    if E.get("writtenFor") != E.get("asOf"): F(f"writtenFor {E.get('writtenFor')} != asOf {E.get('asOf')}")
    if T.get("as_of") != E.get("asOf"): F("trends.json is from a different build than eras.json")
    stale = [k for k, e in eras.items() if e.get("asOf") and E.get("asOf") and e["asOf"] < E["asOf"]]
    if stale: W(f"eras with older data than {E.get('asOf')}: {', '.join(stale)} (blurbs must say 'as of <date>')")

    # 2. Card-level sanity
    total = 0
    for k, e in eras.items():
        cs = e.get("cards") or []; total += len(cs)
        if not cs: F(f"{k}: no cards"); continue
        if e.get("idx") is None or not math.isfinite(e["idx"]) or e["idx"] <= 0: F(f"{k}: bad index {e.get('idx')}")
        badp = [c["n"] for c in cs if not c.get("p") or c["p"] <= 0]
        if badp: F(f"{k}: {len(badp)} cards with no/zero price")
        wild = sum(1 for c in cs if c.get("d30") is not None and abs(c["d30"]) > 300)
        if wild / len(cs) > 0.02: F(f"{k}: {wild} cards moved >300% in 30 days (possible bad price feed)")
        up = (e.get("up") or {}).get("30")
        if up is not None and not 0 <= up <= 100: F(f"{k}: share up 30d out of range: {up}")
        # PSA / graded fields
        g10 = sum(1 for c in cs if c.get("g10")); gm_bad = [c["n"] for c in cs if c.get("gm") is not None and not 0 <= c["gm"] <= 100]
        if gm_bad: F(f"{k}: {len(gm_bad)} cards with gem rate outside 0-100")
        e["_g10"] = g10 / len(cs)
        if O:
            oe = next((x for x in O.get("eras", []) if x.get("key") == k), None)
            if oe and oe.get("cards"):
                n0 = len(oe["cards"])
                if abs(len(cs) - n0) / n0 > 0.25: F(f"{k}: card count {n0} -> {len(cs)} (>25% change)")
                og10 = sum(1 for c in oe["cards"] if c.get("g10")) / n0
                if og10 - e["_g10"] > 0.20: F(f"{k}: PSA 10 price coverage fell {og10:.0%} -> {e['_g10']:.0%}")
                if oe.get("idx") and e.get("idx") and abs(e["idx"] / oe["idx"] - 1) > 0.30:
                    F(f"{k}: index jumped {oe['idx']} -> {e['idx']} (>30%) since last publish")
    if O:
        t0 = sum(len(x.get("cards") or []) for x in O.get("eras", []))
        if t0 and abs(total - t0) / t0 > 0.15: F(f"total cards {t0} -> {total} (>15% change)")
        s0, s1 = len(json.dumps(O)), len(json.dumps(E))
        if not 0.5 <= s1 / s0 <= 2: F(f"file size ratio {s1 / s0:.2f} vs last publish")

    # 3. Written copy
    bl, chg, cb = E.get("blurbs") or {}, E.get("changes") or {}, E.get("cheapBlurb") or ""
    miss = [k for k in KEYS if not (bl.get(k) or "").strip()]
    if miss: F(f"missing blurbs: {', '.join(miss)}")
    if not cb.strip(): F("missing cheapBlurb")
    texts = [("blurb " + k, v, k) for k, v in bl.items()] + [("cheap_blurb", cb, None)] + \
            [(f"change {k}", x, k) for k, v in chg.items() for x in v]
    for k, v in bl.items():
        n = len(re.findall(r"[.!?](\s|$)", v))
        if not 2 <= n <= 5: W(f"blurb {k}: {n} sentences (want 2-4)")
        if k in stale and eras[k].get("asOf"):
            d = eras[k]["asOf"]; mon = ["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"][int(d[5:7]) - 1]
            if f"{mon} {int(d[8:])}" not in v and d not in v: F(f"blurb {k}: data is from {d} but blurb does not say 'as of'")
    for k, v in chg.items():
        if len(v) > 3: W(f"changes {k}: {len(v)} bullets (want at most 3)")

    # numbers in the copy must come from trends.json (rounding allowed)
    pool = []; nums_in(T, pool)
    era_pool = {}
    for e in T.get("eras", []):
        era_pool[e.get("key")] = []; nums_in(e, era_pool[e.get("key")])
    cards = set()
    def collect(o):
        if isinstance(o, dict):
            if isinstance(o.get("card"), str): cards.add(o["card"])
            for v in o.values(): collect(v)
        elif isinstance(o, list):
            for v in o: collect(v)
    collect(T)
    for e in T.get("eras", []):
        for s, _ in e.get("weakest_sets_30d_median", []) + e.get("strongest_sets_30d_median", []): cards.add(s)
    for where, t, ek in texts:
        pl = era_pool.get(ek, pool) if ek else pool
        for bad in ("\u2014", "\u2013"):
            if bad in t: F(f"{where}: contains an em/en dash")
        low = t.lower()
        for h in HYPE:
            if re.search(r"\b" + re.escape(h), low): F(f"{where}: hype word '{h}'")
        if re.search(r"\bnot\b[^.]{1,60}\bbut\b", low): W(f"{where}: possible 'not X but Y' contrast")
        s = t
        for c in sorted(cards, key=len, reverse=True): s = s.replace(c, " ")
        s = re.sub(r"\b(January|February|March|April|May|June|July|August|September|October|November|December) \d{4}", " ", s)
        s = re.sub(r"\b(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.? \d{1,2}(, \d{4})?", " ", s)
        s = re.sub(r"\b\d+[ -](days?|weeks?|months?|years?)\b", " ", s)
        s = re.sub(r"\b(19|20)\d\d\b", " ", s)
        s = re.sub(r"\b(POP Series|Series|Gen|SV|SWSH|SM|ME)\s*\d+\b", " ", s)
        for m in re.finditer(r"(-|\+)?\$?(\d[\d,]*\.?\d*)", s):
            x = float(m.group(2).replace(",", "").rstrip(".")); 
            if m.group(1) == "-": x = -x
            if x in (0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10) and not m.group(0).startswith("$") and "%" not in s[m.end():m.end() + 1]:
                continue  # small counting words like "3 sets" / "one or two"
            ok = any(abs(abs(x) - abs(y)) <= max(0.6, 0.03 * abs(y)) for y in pl)
            if not ok: F(f"{where}: number {m.group(0)} not found in trends.json" + (f" for {ek}" if ek else ""))
    print(json.dumps({"ok": not fails, "fails": fails, "warnings": warns,
                      "cards": total, "as_of": E.get("asOf")}, indent=1))
    sys.exit(1 if fails else 0)

if __name__ == "__main__":
    if len(sys.argv) < 3: sys.exit("usage: longtail_validate.py <eras.json> <trends.json> [<old eras.json>]")
    main(*sys.argv[1:4])
