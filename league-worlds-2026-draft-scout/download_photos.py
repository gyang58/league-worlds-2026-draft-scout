"""
download_photos.py — save each player's Leaguepedia photo as a small PNG
for use as Tableau custom shapes.

Reads players.csv (from fetch_icons.py) in this folder and writes
player_photos/<playername>.png (200 px, real PNG even if the server sends webp).

  pip install pandas requests pillow
  python download_photos.py
"""
import os
import re
import sys
import time
from io import BytesIO

import pandas as pd
import requests
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
CSV = os.path.join(HERE, "players.csv")
OUT = os.path.join(HERE, "player_photos")
UA = {"User-Agent": "WorldsDashboardClassProject/1.0 (student data-viz project)"}


def main():
    if not os.path.exists(CSV):
        sys.exit(f"players.csv not found in {HERE}")
    p = pd.read_csv(CSV)
    if "thumb_url" not in p.columns or p["thumb_url"].isna().all():
        sys.exit("This players.csv has no thumb_url links. Use the players.csv from the "
                 "latest fetch_icons.py (or the one sent in chat), not an older copy.")

    os.makedirs(OUT, exist_ok=True)
    ok, failed, skipped = 0, [], []
    for _, r in p.iterrows():
        name = str(r["playername"])
        url = r["thumb_url"] if isinstance(r["thumb_url"], str) else r.get("original_url")
        if not isinstance(url, str) or not url:
            skipped.append(name)
            continue
        safe = re.sub(r"[^A-Za-z0-9 _.-]", "", name)
        path = os.path.join(OUT, f"{safe}.png")
        if os.path.exists(path):  # already downloaded on an earlier run
            ok += 1
            continue
        # try the thumbnail, then the full-size file; wait longer after each error
        urls = [u for u in (url, r.get("original_url")) if isinstance(u, str) and u]
        err = None
        for attempt in range(4):
            u = urls[min(attempt // 2, len(urls) - 1)]
            try:
                resp = requests.get(u, headers=UA, timeout=60)
                resp.raise_for_status()
                img = Image.open(BytesIO(resp.content)).convert("RGBA")
                img.thumbnail((200, 200))
                img.save(path, "PNG", optimize=True)
                ok += 1
                err = None
                break
            except Exception as e:
                code = getattr(getattr(e, "response", None), "status_code", "")
                err = f"{e.__class__.__name__} {code}".strip()
                time.sleep(5 * (attempt + 1))
        if err:
            failed.append(f"{name} ({err})")
        time.sleep(1)

    print(f"Saved {ok} photos to {OUT}")
    if skipped:
        print("No photo link (left out):", skipped)
    if failed:
        print("Download failed:", failed)


if __name__ == "__main__":
    main()
