"""Builds The Long Tail website into <out> from the saved data (data branch checkout).

  python3 website/build.py <data branch checkout> <out dir>

static/ is the page; writeups.json is the written copy, dated by its "asOf".
"""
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
    shutil.copytree(HERE / "static", out, dirs_exist_ok=True)
    cut(art, data / "pokemon tcg analytics/artifacts/art", slots, out / "thumbs")
    dump = lambda o, f: (out / f).write_text(json.dumps(o, separators=(",", ":"), allow_nan=False))
    dump({"asOf": max(m["as_of"] for m in meta), "eras": res, "blurbs": w["blurbs"], "changes": w["changes"],
          "cheapBlurb": w["cheap_blurb"], "writtenFor": w["asOf"]}, "eras.json")
    dump({"cell": art["cell"], "cols": 1, "sheets": list(files), "ids": ids}, "thumbs.json")
    print("built", sum(len(e["cards"]) for e in res), "cards,", len(ids), "with art")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
