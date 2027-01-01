"""Builds The Long Tail website into <out> from the saved data (data branch checkout).

  python3 website/build.py <data branch checkout> <out dir>

static/ is the page; writeups.json is the written copy. The build stops if its "asOf" isn't the prices' date.
"""
import statistics
from datetime import date, timedelta
import json, math, shutil, sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image

HERE = Path(__file__).parent


def grab(s, name):
    key = f"const {name} = "
    return json.JSONDecoder().raw_decode(s, s.index(key) + len(key))[0]


def fin(x, n=1):
    return None if x is None or (isinstance(x, float) and not math.isfinite(x)) else round(x, n)


def spark(c):
    """Weekly prices for the last 13 weeks, from the dashboard's delta-coded daily prices."""
    sc, k, v, pts = 10 ** c["qe"], 0, 0, []
    for _, n in c.get("dr") or []:
        for _ in range(n):
            v += c["pq"][k]
            k += 1
            pts.append(round(v * sc, 2))
    pts = pts[-91:]
    return pts[(len(pts) - 1) % 7::7] if pts else []


def card(c):
    p, g = c["current_price"], c.get("gp") or []
    bad = bool(c.get("raw_est")) or bool(c.get("psa10") and c["psa10"] / p >= 100) or \
        (len(g) > 2 and (g[2] or 0) >= 30 and p < g[2] * 0.8)
    return {"n": c["card_name"], "s": c["set_name"], "r": c.get("rarity") or "",
            "p": fin(p, 2), "d7": fin(c.get("velocity_7d_pct")), "d30": fin(c.get("velocity_30d_pct")),
            "ac": fin(c.get("accel_momentum"), 2), "rs": fin(c.get("rs_1m")), "rs3": fin(c.get("rs_3m")),
            "rg": fin(c.get("range_pos"), 0), "hi": fin(c.get("below_high"), 0), "ma": fin(c.get("gap_ma90")),
            "bt": 1 if c.get("nadir_conf") else 0, "st": c.get("stage"), "sv": c.get("sales_vol"),
            "pc": c.get("pcc30"), "cv": fin(c.get("coverage_pct"), 0), "ld": c.get("window_last_date"),
            "g10": fin(c.get("psa10"), 0), "gm": fin(c["gem"] * 100) if c.get("gem") is not None else None,
            "ev": c.get("gem_ev"), "gpop": sum(x or 0 for x in (c.get("gpop") or [])) or None,
            "bad": 1 if bad else 0, "sp": spark(c)}


def daily(c, vintage):
    """{date: price} from first to last tracked day, gaps carried forward. Vintage prices are steadied like
    build_era_index.clean_vintage: capped at 3x their 90-day median, then a 5-day median."""
    d, sc, k, v, got = date.fromisoformat(c["d0"]), 10 ** c["qe"], 0, 0, {}
    for skip, n in c.get("dr") or []:
        d += timedelta(skip)
        for _ in range(n):
            v += c["pq"][k]
            k += 1
            got[d] = v * sc
            d += timedelta(1)
    if not got:
        return {}
    first = min(got)
    days, ps = [first + timedelta(i) for i in range((max(got) - first).days + 1)], []
    for x in days:
        ps.append(got.get(x, ps[-1] if ps else None))
    if vintage:
        ps = [min(p, 3 * statistics.median(ps[max(0, i - 90):i])) if i >= 20 else p for i, p in enumerate(ps)]
        ps = [statistics.median(ps[max(0, i - 4):i + 1]) for i in range(len(ps))]
    return dict(zip(days, ps))


def set_row(name, cards, end):
    """One row of a set table: a price-weighted index, 100 on the first day, that moves only on price changes."""
    cards = [c for c in cards if c]
    d, lv = min(min(c) for c in cards), 100.0
    ix = {d: lv}
    while d < end:
        nxt = d + timedelta(1)
        both = [c for c in cards if d in c and nxt in c]
        if both:
            lv *= sum(c[nxt] for c in both) / sum(c[d] for c in both)
        ix[nxt], d = lv, nxt
    chg = lambda s, n: fin((s[end] / s[end - timedelta(n)] - 1) * 100) if end in s and end - timedelta(n) in s else None
    peak, moves = max(ix, key=ix.get), [chg(c, 30) for c in cards]
    moves = [m for m in moves if m is not None]
    weeks = [end - timedelta(7 * i) for i in range(52, -1, -1) if end - timedelta(7 * i) in ix]
    return {"s": name, "n": len(cards), "start": str(min(ix)), "ix": fin(ix[end]), "fp": fin((ix[end] / ix[peak] - 1) * 100),
            "pkd": str(peak), "c7": chg(ix, 7), "c30": chg(ix, 30), "c90": chg(ix, 90),
            "up": fin(sum(m > 0 for m in moves) / len(moves) * 100) if moves else None,
            "d0": str(weeks[0]), "v": [fin(ix[w]) for w in weeks]}


def set_table(cards, end, vintage):
    """Every set with 2+ cards that the era index also uses (idx_excl marks the ones it leaves out)."""
    sets, end = {}, date.fromisoformat(end)
    for c in cards:
        s = {} if c.get("idx_excl") else {d: p for d, p in daily(c, vintage).items() if d <= end}
        if s:
            sets.setdefault(c["set_name"], []).append(s)
    rows = [set_row(k, v, end) for k, v in sets.items() if len(v) > 1]
    return sorted(rows, key=lambda r: -1e9 if r["c30"] is None else r["c30"], reverse=True)


def era_line(x):
    """The past year of an era's 7-day average index."""
    t0 = date.fromisoformat(x["dates"][-1]) - timedelta(365)
    pts = [((date.fromisoformat(d) - t0).days, v) for d, v in zip(x["dates"], x["ma7"]) if v is not None and d >= str(t0)]
    return {"d0": str(t0), "t": [t for t, _ in pts], "v": [v for _, v in pts]}


def watch_card(w, c):
    ps = daily(c, False)
    days = sorted(ps)[-366:]
    gem = c.get("gem")
    return {**w, "price": c["current_price"], "v7": c["velocity_7d_pct"], "v30": c["velocity_30d_pct"],
            "below_high": c["below_high"], "sales": c.get("sales_vol") or 0, "psa10": c.get("psa10"),
            "gem": None if gem is None else round(gem * 100), "gem_ev": c.get("gem_ev"),
            "d0": str(days[0]), "series": [fin(ps[d], 2) for d in days]}


def grade_row(w, c):
    """A raw copy valued as a PSA 7 to 9, weighted by how PSA's population splits across those grades."""
    raw, gp, pop = c["current_price"], c["gp"], c["gpop"]
    price, n = gp[6:9], pop[6:9]
    ev = sum(p * k for p, k in zip(price, n)) / sum(n)
    fee = lambda v: 25 if v < 500 else 75 if v <= 1500 else 150
    even = [g for g, p in enumerate(gp, 1) if g >= 7 and p and p >= raw + fee(p)]
    return {**w, "raw": raw, "psa8": price[1], "psa9": price[2], "s7": round(n[0] / sum(n) * 100),
            "s8": round(n[1] / sum(n) * 100), "s9": round(n[2] / sum(n) * 100), "ev": round(ev),
            "net": round(ev - raw - fee(ev)), "be": even[0] if even else None, "gem": fin(c["gem"] * 100)}


def watchlist(eras):
    """Today's numbers for the hand-picked cards in watchlist.json. A card the data can't price is left out."""
    by = {(c["card_name"], c["set_name"]): c for cs in eras.values() for c in cs if c.get("current_price")}
    res = {}
    for part, cards in json.loads((HERE / "watchlist.json").read_text(encoding="utf8")).items():
        res[part] = []
        for w in cards:
            c = by.get((w["card"], w["from"]))
            if not c or (part == "vintage" and not (all((c.get("gp") or [None] * 9)[6:9]) and c.get("gem") is not None)) \
                    or (part in ("modern", "mid") and not c.get("psa10")):
                print("watchlist: no usable data today for", w["card"], "in", w["from"])
                continue
            show = {k: w[k] for k in ("id", "name", "set")}
            res[part].append(grade_row(show, c) if part == "vintage" else watch_card(show, c))
    for m in res["modern"] + res["mid"]:
        m.pop("series")
    return res


def fnv(t):
    """Same hash as fnv() in static/index.html (32-bit FNV-1a over UTF-16 units)."""
    x, b = 0x811C9DC5, t.encode("utf-16-le")
    for i in range(0, len(b), 2):
        x = ((x ^ (b[i] | b[i + 1] << 8)) * 0x01000193) & 0xFFFFFFFF
    return f"{x:x}"


def cut(art, sheets, slots, out):
    """One small picture per card, so a page downloads only the cards it shows, not whole 0.4 MB sheets."""
    w, h = art["cell"]
    out.mkdir(parents=True, exist_ok=True)

    def one(s):
        with Image.open(sheets / art["sheets"][s]) as im:
            sheet = im.convert("RGB")
        for k in slots[s]:
            x, y = k % art["cols"] * w, k // art["cols"] * h
            sheet.crop((x, y, x + w, y + h)).save(out / f"{s}-{k}.webp", quality=80)
    with ThreadPoolExecutor() as ex:
        list(ex.map(one, slots))


def main(data, out):
    html = (data / "publish/chase_cards.html").read_text(encoding="utf8")
    eras, meta, idx = grab(html, "ERAS"), grab(html, "ERA_META"), grab(html, "ERA_INDEX")
    art = json.loads((data / "pokemon tcg analytics/artifacts/art_index.json").read_text())
    res, ids, files, slots = [], {}, {}, {}
    for m in meta:
        priced = [c for c in eras.get(m["name"], []) if c.get("current_price")]
        for c in priced:
            tile = art["ids"].get(str(c.get("tcgplayer_id")))
            if tile:
                key = fnv(f"{c['card_name']}|{c['set_name']}|{c.get('rarity') or ''}")
                n = files.setdefault(f"{tile[0]}-{tile[1]}.webp", len(files))
                slots.setdefault(tile[0], set()).add(tile[1])
                ids.setdefault(key, []).append([n, 0, c["current_price"]])
        st = (idx.get(m["name"]) or {}).get("stats") or {}
        res.append({"name": m["name"], "key": m["key"], "group": m["group"], "asOf": m["as_of"],
                    "idx": st.get("now"), "peak": st.get("from_peak"), "peakDate": st.get("peak_date"),
                    "chg30": st.get("chg30"), "up": st.get("share_w") or {}, "cards": [card(c) for c in priced]})
    if not res or not all(e["cards"] for e in res) or not ids:
        sys.exit("no cards or no card art found in the data; not building")
    w = json.loads((HERE / "writeups.json").read_text())
    if w["asOf"] != max(m["as_of"] for m in meta):
        sys.exit(f"writeups.json is for {w['asOf']} but the prices are newer or older; not building")
    shutil.copytree(HERE / "static", out, dirs_exist_ok=True)
    cut(art, data / "pokemon tcg analytics/artifacts/art", slots, out / "thumbs")
    dump = lambda o, f: (out / f).write_text(json.dumps(o, separators=(",", ":"), allow_nan=False))
    as_of = max(m["as_of"] for m in meta)
    dump({"asOf": as_of, "eras": {m["key"]: set_table(eras[m["name"]], m["as_of"], m["group"] != "modern") for m in meta}}, "sets.json")
    dump({m["key"]: era_line(idx[m["name"]]) for m in meta}, "indices.json")
    dates = {m["key"]: m["as_of"] for m in meta}
    dump({"asOf": dates["ME"], "vintageAsOf": dates["ORIG"], "smAsOf": dates["SM"], **watchlist(eras)}, "data.json")
    page = (out / "index.html").read_text(encoding="utf8")
    (out / "index.html").write_text(page.replace("{{AS_OF}}", f"{date.fromisoformat(as_of):%b %-d, %Y}"), encoding="utf8")
    dump({"asOf": as_of, "eras": res, "blurbs": w["blurbs"], "changes": w["changes"],
          "cheapBlurb": w["cheap_blurb"], "writtenFor": w["asOf"]}, "eras.json")
    dump({"cell": art["cell"], "cols": 1, "sheets": list(files), "ids": ids}, "thumbs.json")
    print("built", sum(len(e["cards"]) for e in res), "cards,", len(ids), "with art")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
