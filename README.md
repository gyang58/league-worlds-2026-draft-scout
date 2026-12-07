# Worlds 2026 Draft Scout

An interactive Tableau dashboard for League of Legends coaches and players preparing drafts at the 2026 World Championship. It shows draft priorities (picks and bans) by region, side and objective win rates, player champion pools, player win rates by champion, and the most dominant player on the top-5 priority champions.

ISOM 675 Data Visualization: final project.

- **Live dashboard (Tableau Public):** https://public.tableau.com:9443/views/worlds_2026_draft_scout/Worlds2026DraftScout?:language=en-US&:sid=&:redirect=auth&publish=yes&showOnboarding=true&:display_count=n&:origin=viz_share_link 
- **Workbook:** `tableau/league_viz.twbx` (packaged, includes the data)

## Repository contents

| Path | What it is |
|---|---|
| `tableau/league_viz.twbx` | Final packaged Tableau workbook (open with Tableau Desktop or Tableau Public) |
| `fetch_icons.py` | Builds `champions.csv` (champion icon URLs and main role) and `players.csv` (player photo links) |
| `download_photos.py` | Downloads player photos as 200 px PNGs into `player_photos/` for Tableau custom shapes |
| `champions.csv` | Champion → Data Dragon icon URL, main role, share of games in that role |
| `players.csv` | Worlds player → team, position, Leaguepedia page, photo URLs |
| `player_photos/` | Player photo PNGs used as custom shapes (can be regenerated, see below) |
| `requirements.txt` | Python packages needed to rerun the scripts |

## Data sources

- **Match data:** Oracle's Elixir, *2026 League of Legends Esports Match Data*, https://oracleselixir.com/tools/downloads. Filtered in Tableau to `league = WLDs` and games on or after 2026-10-15 (the Worlds main event; 12 earlier LPL qualifier games labelled WLDs are excluded).
- **Champion icons:** Riot Games Data Dragon, https://developer.riotgames.com/docs/lol#data-dragon
- **Player photos:** Leaguepedia, https://lol.fandom.com (Cargo `PlayerImages` table)

The raw Oracle's Elixir CSV (about 80 MB, all 2026 leagues) is not stored in this repository; download it from the link above. The packaged `.twbx` contains a trimmed copy with only the 1,320 Worlds (`WLDs`) rows and all original columns, so the dashboard opens on its own. `champions.csv` (main role, games played) was computed from the full 2026 file before trimming.

## How to reproduce

1. **Get the data.** Download `2026_LoL_esports_match_data_from_OraclesElixir.csv` from Oracle's Elixir and place it in this folder.
2. **Install Python 3.10+ and the packages:**
   ```bash
   python -m pip install -r requirements.txt
   ```
3. **Build the lookup tables** (needs internet access to Data Dragon and Leaguepedia):
   ```bash
   python fetch_icons.py
   ```
   This writes `champions.csv` and `players.csv`. Leaguepedia rate-limits requests, so the player step takes a minute or two.
4. **Download player photos** (optional, used as custom shapes on the champion pool chart):
   ```bash
   python download_photos.py
   ```
   Then copy `player_photos/` into `Documents/My Tableau Repository/Shapes/` and reload shapes in Tableau.
5. **Open the workbook** `tableau/league_viz.twbx`. To point it at freshly built files, use *Data → Edit Data Source* and relate `champions.csv` and `players.csv` as described below.

## How the workbook is built

- **Data sources:** (1) the match CSV related to `champions.csv` (on champion) and `players.csv` (on player name); (2) a pivoted copy of the match data where `ban1–5` and `pick1–5` become rows (`Pivot Field Values` = champion), related to `champions.csv` for each champion's main role.
- **Key calculations:**
  - *Draft Rate:* picks/bans ÷ team-games in that region; the Overall column uses all team-games.
  - *Top 5 draft priorities:* Top-N filter by formula, so the ranking respects the selected role.
  - *Objective Trade (team):* `{ FIXED [gameid], [teamname] : MAX([Objective Trade]) }` copies team-level dragon/grub results onto player rows.
  - *Most Dominant Player:* best win rate (minimum 3 games) on the current top-5 priority champions.
- **Interactions:** 10 dashboard actions (filter actions and set actions for multi-select role and region). Each action's name in the workbook describes what it does.

## Use of generative AI

Claude (Anthropic) was used to help write the Python scripts (Data Dragon and Leaguepedia API lookups, name matching, image conversion), to design and debug Tableau calculations (LOD expressions, table calculations, set and filter actions), and to edit workbook layout and formatting. All outputs were reviewed and tested in Tableau by the author.
