"""
fetch_icons.py — build image lookup tables for the Worlds 2026 Tableau dashboard.

Outputs (written next to this script, or to --out):
  champions.csv  champion, ddragon_id, icon_url, main_role, main_role_share, games_2026
  players.csv    playername, teamname, position, leaguepedia_page, image_file,
                 image_url (Tableau-ready, <200 KB), original_url, thumb_url, image_kb

Sources (cite these on the dashboard):
  - Champion icons: Riot Games Data Dragon (ddragon.leagueoflegends.com)
  - Player photos:  Leaguepedia (lol.fandom.com), via its Cargo + MediaWiki APIs
  - Match data:     Oracle's Elixir 2026 match data

Usage:
  pip install pandas requests pillow
  python fetch_icons.py path/to/2026_LoL_esports_match_data_from_OraclesElixir.csv
  python fetch_icons.py data.csv --download      # also save PNGs (for Tableau custom shapes)
  python fetch_icons.py data.csv --offline       # skip the internet; roles + mapping only
"""
import argparse
import os
import re
import sys
import time

import pandas as pd

WORLDS = "WLDs"
UA = {"User-Agent": "WorldsDashboardClassProject/1.0 (student data-viz project)"}
LP_API = "https://lol.fandom.com/api.php"
DD = "https://ddragon.leagueoflegends.com"

# Data Dragon ids that can't be derived by stripping punctuation from the display name.
DD_EXCEPTIONS = {
    "Wukong": "MonkeyKing",
    "Renata Glasc": "Renata",
    "Nunu & Willump": "Nunu",
    "LeBlanc": "Leblanc",
    "Kai'Sa": "Kaisa",
    "Cho'Gath": "Chogath",
    "Vel'Koz": "Velkoz",
    "Kha'Zix": "Khazix",
    "Bel'Veth": "Belveth",
    "Fiddlesticks": "Fiddlesticks",
}


def guess_dd_id(name: str) -> str:
    if name in DD_EXCEPTIONS:
        return DD_EXCEPTIONS[name]
    # "K'Sante" -> "KSante", "Dr. Mundo" -> "DrMundo", "Jarvan IV" -> "JarvanIV"
    return re.sub(r"[^A-Za-z0-9]", "", name)


# ---------------------------------------------------------------- data prep
def load(csv_path):
    df = pd.read_csv(csv_path, low_memory=False)
    players = df[df["position"] != "team"]
    return df, players


def champion_roles(players):
    """Most common position per champion across ALL 2026 pro games (bigger sample
    than Worlds alone). Used to give bans a role, since a ban has no player."""
    counts = (players.dropna(subset=["champion"])
              .groupby(["champion", "position"]).size().rename("n").reset_index())
    totals = counts.groupby("champion")["n"].transform("sum")
    counts["share"] = counts["n"] / totals
    top = counts.sort_values(["champion", "n"], ascending=[True, False]).drop_duplicates("champion")
    top = top.merge(counts.groupby("champion")["n"].sum().rename("games_2026").reset_index(), on="champion")
    return top.rename(columns={"position": "main_role", "share": "main_role_share"})[
        ["champion", "main_role", "main_role_share", "games_2026"]]


def champions_needed(df):
    w = df[df["league"] == WORLDS]
    cols = ["champion"] + [f"{k}{i}" for k in ("ban", "pick") for i in range(1, 6)]
    names = pd.unique(w[cols].values.ravel())
    return sorted(n for n in names if isinstance(n, str) and n.strip())


def worlds_players(players):
    w = players[players["league"] == WORLDS]
    return (w.groupby(["playername", "teamname", "position"]).size()
             .reset_index(name="games").sort_values("games", ascending=False)
             .drop_duplicates("playername")[["playername", "teamname", "position"]])


# ---------------------------------------------------------------- champions
def build_champions(names, roles, session=None):
    version, by_name = None, {}
    if session is not None:
        version = session.get(f"{DD}/api/versions.json", timeout=30).json()[0]
        data = session.get(f"{DD}/cdn/{version}/data/en_US/champion.json", timeout=30).json()["data"]
        by_name = {v["name"]: v["id"] for v in data.values()}
        print(f"Data Dragon version {version}: {len(by_name)} champions")

    rows = []
    for n in names:
        dd_id = by_name.get(n) or guess_dd_id(n)
        url = f"{DD}/cdn/{version}/img/champion/{dd_id}.png" if version else ""
        rows.append({"champion": n, "ddragon_id": dd_id, "icon_url": url,
                     "id_source": "data dragon" if n in by_name else "guessed"})
    out = pd.DataFrame(rows).merge(roles, on="champion", how="left")
    if session is not None:
        missing = out[out["id_source"] == "guessed"]["champion"].tolist()
        if missing:
            print("  ! not in Data Dragon by name, id guessed (check these):", missing)
    return out.drop(columns="id_source")


# ---------------------------------------------------------------- players
DEBUG = {"shown": False}


def cargo(session, **params):
    params.update({"action": "cargoquery", "format": "json", "limit": 500})
    for attempt in range(6):
        resp = session.get(LP_API, params=params, headers=UA, timeout=60)
        try:
            r = resp.json()
        except ValueError:
            print(f"  ! Leaguepedia sent non-JSON (HTTP {resp.status_code}):", resp.text[:300])
            time.sleep(10 * (attempt + 1))
            continue
        if "error" in r:
            info = str(r["error"].get("info", r["error"]))
            if "rate" in info.lower() or "limit" in info.lower():
                print("  ! rate limited, waiting...")
                time.sleep(10 * (attempt + 1))
                continue
            print("  ! Leaguepedia error:", info)
            return []
        rows = [x["title"] for x in r.get("cargoquery", [])]
        if not DEBUG["shown"]:  # show one raw sample so problems are visible
            DEBUG["shown"] = True
            print("  Leaguepedia sample reply:", str(r)[:400])
        return rows
    print("  ! giving up on this batch after repeated errors")
    return []


def _in_list(names):
    return ",".join("'" + n.replace("'", "\\'") + "'" for n in names)


def lp_player_images(session, wp):
    """Find each player's Leaguepedia page + current photo.
    Pass 1: Players.ID (the current handle). Pass 2: PlayerRedirects for old/alt names."""
    names = wp["playername"].tolist()
    found = []
    for i in range(0, len(names), 25):
        chunk = names[i:i + 25]
        found += cargo(session, tables="Players",
                       fields="Players.ID=lp_id,Players.OverviewPage=lp_page,"
                              "Players.Image=lp_image,Players.Team=lp_team",
                       where=f"Players.ID IN ({_in_list(chunk)})")
        time.sleep(3)

    have = {str(f.get("lp_id", "")).lower() for f in found}
    missing = [n for n in names if n.lower() not in have]
    if missing:
        print(f"  {len(missing)} not found by ID, trying name redirects...")
        for i in range(0, len(missing), 25):
            chunk = missing[i:i + 25]
            found += cargo(session, tables="PlayerRedirects=PR,Players=P",
                           join_on="PR.OverviewPage=P.OverviewPage",
                           fields="PR.AllName=lp_id,P.OverviewPage=lp_page,"
                                  "P.Image=lp_image,P.Team=lp_team",
                           where=f"PR.AllName IN ({_in_list(chunk)})")
            time.sleep(3)

    lp = pd.DataFrame(found, columns=["lp_id", "lp_page", "lp_image", "lp_team"])
    lp.columns = ["name", "page", "image", "team"]
    lp["key"] = lp["name"].fillna("").str.lower()

    # choose one Leaguepedia page per player (same handle can be several people)
    picked = []
    for _, p in wp.iterrows():
        cands = lp[lp["key"] == p["playername"].lower()].drop_duplicates("page")
        if len(cands) > 1:
            same = cands[cands["team"].fillna("").str.lower() == p["teamname"].lower()]
            if len(same):
                cands = same
        picked.append({**p.to_dict(),
                       "leaguepedia_page": cands.iloc[0]["page"] if len(cands) else ""})
    out = pd.DataFrame(picked)

    # photos live in the PlayerImages table, keyed by the player's page (Link)
    pages = [pg for pg in out["leaguepedia_page"].unique() if pg]
    imgs = []
    for i in range(0, len(pages), 8):  # players have many photos; keep under 500 rows
        chunk = pages[i:i + 8]
        imgs += cargo(session, tables="PlayerImages",
                      fields="PlayerImages.FileName=file,PlayerImages.Link=link,"
                             "PlayerImages.Tournament=tournament",
                      where=f"PlayerImages.Link IN ({_in_list(chunk)})")
        time.sleep(3)
    im = pd.DataFrame(imgs, columns=["file", "link", "tournament"]).fillna("")

    def score(r):  # newest photo wins; Worlds photos break ties
        text = f"{r['file']} {r['tournament']}"
        years = [int(y) for y in re.findall(r"20[12]\d", text)]
        return (max(years) if years else 0, "worlds" in text.lower(), text)

    best = {}
    for _, r in im.iterrows():
        if r["file"] and (r["link"] not in best or score(r) > score(best[r["link"]])):
            best[r["link"]] = r
    out["image_file"] = out["leaguepedia_page"].map(lambda pg: best[pg]["file"] if pg in best else "")
    return out


def resolve_file_urls(session, files):
    """File names -> {file: (original_url, thumb_url, size_kb)}.
    Tableau's Image Role needs a URL ending in .png/.jpg and a file under 200 KB,
    so we keep the original .png link and its size; the 200px thumbnail link
    (which doesn't end in .png) is only used for downloading."""
    urls, files = {}, [f for f in files if isinstance(f, str) and f]
    for i in range(0, len(files), 50):
        chunk = files[i:i + 50]
        r = session.get(LP_API, headers=UA, timeout=60, params={
            "action": "query", "format": "json", "prop": "imageinfo", "iiprop": "url|size",
            "iiurlwidth": 200,  # small thumbnails load faster in Tableau
            "titles": "|".join("File:" + f for f in chunk)}).json()
        norm = {n["to"]: n["from"] for n in r["query"].get("normalized", [])}
        for page in r["query"]["pages"].values():
            info = page.get("imageinfo")
            if info:
                title = norm.get(page["title"], page["title"])
                i0 = info[0]
                urls[title[len("File:"):]] = (i0["url"].split("/revision/")[0],
                                              i0.get("thumburl") or i0["url"],
                                              round(i0.get("size", 0) / 1024))
        time.sleep(1)
    return urls


# ---------------------------------------------------------------- download
def to_png(raw, path, size=200):
    """Save image bytes as a real PNG, whatever format the server sent
    (Fandom often serves .webp, which Tableau custom shapes can't read)."""
    from io import BytesIO
    from PIL import Image
    img = Image.open(BytesIO(raw)).convert("RGBA")
    img.thumbnail((size, size))
    img.save(path, "PNG", optimize=True)


def download(session, df, url_col, name_col, folder):
    os.makedirs(folder, exist_ok=True)
    for _, r in df.iterrows():
        if not isinstance(r[url_col], str) or not r[url_col]:
            continue
        safe = re.sub(r"[^A-Za-z0-9 _.-]", "", str(r[name_col]))
        path = os.path.join(folder, f"{safe}.png")
        if os.path.exists(path):
            continue
        resp = session.get(r[url_col], headers=UA, timeout=60)
        if resp.ok:
            try:
                to_png(resp.content, path)
            except Exception as e:  # unreadable image: skip, report
                print(f"  ! couldn't convert {r[name_col]}: {e}")
        time.sleep(0.3)
    print(f"  saved PNGs to {folder}")


# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    here = os.path.dirname(os.path.abspath(__file__))
    ap.add_argument("csv", nargs="?", help="Oracle's Elixir CSV (default: search this folder)")
    ap.add_argument("--out", default=here)
    ap.add_argument("--offline", action="store_true")
    ap.add_argument("--download", action="store_true")
    a = ap.parse_args()

    if not a.csv:  # no path given (e.g. VS Code Run button): look next to the script
        hits = sorted(
            os.path.join(root, f)
            for root, _, files in os.walk(here)
            if ".venv" not in root
            for f in files
            if f.lower().endswith(".csv") and "oracleselixir" in f.lower()
        )
        if not hits:
            sys.exit("Couldn't find the Oracle's Elixir CSV. Put it in this folder "
                     "or run: python fetch_icons.py \"path\\to\\file.csv\"")
        a.csv = hits[0]
        print("Using", a.csv)

    df, players = load(a.csv)
    roles = champion_roles(players)
    session = None
    if not a.offline:
        import requests
        session = requests.Session()
        session.headers.update(UA)

    champs = build_champions(champions_needed(df), roles, session)
    champs.to_csv(os.path.join(a.out, "champions.csv"), index=False)
    print(f"champions.csv: {len(champs)} champions")

    wp = worlds_players(players)
    if session is None:
        wp.assign(leaguepedia_page="", image_file="", image_url="").to_csv(
            os.path.join(a.out, "players.csv"), index=False)
        print(f"players.csv: {len(wp)} players (offline: no images)")
        return

    pl = lp_player_images(session, wp)
    info = resolve_file_urls(session, pl["image_file"].tolist())
    get = lambda f, k: info[f][k] if f in info else ""
    pl["original_url"] = pl["image_file"].map(lambda f: get(f, 0))
    pl["thumb_url"] = pl["image_file"].map(lambda f: get(f, 1))
    pl["image_kb"] = pl["image_file"].map(lambda f: get(f, 2))
    small = pl["image_kb"].apply(lambda k: k != "" and k < 200)
    pl["image_url"] = pl["original_url"].where(small, "")  # only URLs Tableau can render
    pl.to_csv(os.path.join(a.out, "players.csv"), index=False)

    nophoto = pl[pl["original_url"] == ""]["playername"].tolist()
    big = pl[(pl["original_url"] != "") & ~small]["playername"].tolist()
    print(f"players.csv: {len(pl)} players, {int(small.sum())} usable with Image Role")
    if big:
        print(f"  {len(big)} photos are over Tableau's 200 KB limit (image_url left blank):", big)
        print("  -> run with --download and use the files in player_photos/ as custom shapes")
    if nophoto:
        print("  ! no photo on Leaguepedia:", nophoto)

    if a.download:
        download(session, champs, "icon_url", "champion", os.path.join(a.out, "champion_icons"))
        download(session, pl, "thumb_url", "playername", os.path.join(a.out, "player_photos"))


if __name__ == "__main__":
    sys.exit(main())
