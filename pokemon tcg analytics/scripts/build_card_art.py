"""
Card-art sprite sheets for the chase-cards dashboard's hover preview.

Why: a published claude.ai artifact can't load images from other sites, so the TCGplayer CDN
URLs the hover used only work when the HTML is opened locally. This downloads each card's
TCGplayer image once (cached under data/card_art/, only new cards are fetched on later runs)
and packs them into WebP sprite sheets that are published next to the page as files.

Sheets hold SHEET_N cards in era-tab order, then rank, so hovering within one tab loads only
a few sheets (~0.3 MB each). Cards without a TCGplayer image (CDN 403) are simply left out;
the hover says "No image available" for them.

Inputs:  artifacts/eras_meta.json + artifacts/era_*.json (written by build_chase_cards_data.py)
Outputs: artifacts/art/sheet_NNN.webp, artifacts/art_index.json {tcgplayer_id: [sheet, slot]}
"""

import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor

import requests
from PIL import Image

BASE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
ART = os.path.join(BASE, "artifacts")
CACHE = os.path.join(BASE, "data", "card_art")
SHEETS = os.path.join(ART, "art")
INDEX = os.path.join(ART, "art_index.json")
CDN = "https://tcgplayer-cdn.tcgplayer.com/product/{}_200w.jpg"
CELL_W, CELL_H, COLS, SHEET_N = 180, 251, 8, 48      # 8 x 6 grid per sheet
QUALITY = 62


def card_ids():
    """Unique TCGplayer ids in tab order, then rank."""
    meta = json.load(open(os.path.join(ART, "eras_meta.json")))
    seen, out = set(), []
    for m in sorted(meta, key=lambda m: m.get("order", 0)):
        path = os.path.join(ART, m["file"])
        if not os.path.exists(path):
            continue
        for c in json.load(open(path)):
            i = str(c.get("tcgplayer_id") or "").strip()
            if i and i != "None" and i not in seen:
                seen.add(i)
                out.append(i)
    return out


def fetch(i, sess):
    jpg, miss = os.path.join(CACHE, f"{i}.jpg"), os.path.join(CACHE, f"{i}.missing")
    if os.path.exists(jpg) or os.path.exists(miss):
        return
    try:
        r = sess.get(CDN.format(i), timeout=20)
    except requests.RequestException:
        return                                   # transient: retried next run
    if r.status_code == 200 and r.content[:2] == b"\xff\xd8":
        open(jpg, "wb").write(r.content)
    elif r.status_code in (403, 404):
        open(miss, "w").close()                  # TCGplayer has no image for this product


def main():
    os.makedirs(CACHE, exist_ok=True)
    os.makedirs(SHEETS, exist_ok=True)
    ids = card_ids()
    todo = [i for i in ids if not os.path.exists(os.path.join(CACHE, f"{i}.jpg"))
            and not os.path.exists(os.path.join(CACHE, f"{i}.missing"))]
    print(f"{len(ids)} cards with a TCGplayer id; downloading {len(todo)} new images")
    sess = requests.Session()
    sess.headers["User-Agent"] = "Mozilla/5.0 (card-art cache for a personal dashboard)"
    with ThreadPoolExecutor(8) as ex:
        list(ex.map(lambda i: fetch(i, sess), todo))

    have = [i for i in ids if os.path.exists(os.path.join(CACHE, f"{i}.jpg"))]
    index, sheets = {}, []
    for s in range(0, len(have), SHEET_N):
        chunk = have[s:s + SHEET_N]
        rows = -(-len(chunk) // COLS)
        sheet = Image.new("RGB", (CELL_W * COLS, CELL_H * rows), (24, 24, 24))
        for k, i in enumerate(chunk):
            try:
                im = Image.open(os.path.join(CACHE, f"{i}.jpg")).convert("RGB")
            except Exception:
                continue
            im.thumbnail((CELL_W, CELL_H), Image.LANCZOS)
            sheet.paste(im, ((k % COLS) * CELL_W + (CELL_W - im.width) // 2,
                             (k // COLS) * CELL_H + (CELL_H - im.height) // 2))
            index[i] = [len(sheets), k]
        name = f"sheet_{len(sheets):03d}.webp"
        sheet.save(os.path.join(SHEETS, name), "WEBP", quality=QUALITY, method=6)
        sheets.append(name)
    for f in os.listdir(SHEETS):                 # drop sheets left over from a larger build
        if f.startswith("sheet_") and f not in sheets:
            os.remove(os.path.join(SHEETS, f))
    json.dump({"cell": [CELL_W, CELL_H], "cols": COLS, "sheets": sheets, "ids": index},
              open(INDEX, "w"), separators=(",", ":"))
    size = sum(os.path.getsize(os.path.join(SHEETS, f)) for f in sheets) / 1e6
    missing = len(ids) - len(have)
    print(f"{len(index)} images in {len(sheets)} sheets ({size:.1f} MB); {missing} cards have no TCGplayer image")
    return 0


if __name__ == "__main__":
    sys.exit(main())
