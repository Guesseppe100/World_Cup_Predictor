# WC2026 Scraping Pipeline

Builds `wc2026.db`: the last 50 matches of every qualified national team
(FBref) + the FIFA-ratified final 26-man squads of all 48 teams (Wikipedia,
mirroring the official FIFA list published June 2, 2026).

## Setup & run
    pip install -r requirements.txt
    python run_all.py

Or step by step:
    python scrape_squads.py     # 1 request  -> data/clean/squads_2026.csv
    python scrape_matches.py    # ~300 requests, rate-limited -> matches_recent.csv
    python build_db.py          # -> wc2026.db

## Important
- FBref bans IPs that exceed ~10 requests/minute for 24h. The client enforces
  a 7-second spacing -- do NOT lower REQUEST_INTERVAL_SECONDS in config.py.
  First full run takes ~35 minutes; every page is cached in data/raw/, so
  re-runs are instant and crash-safe.
- FIFA.com is JavaScript-rendered and returns empty HTML to scrapers; that is
  why squads come from the Wikipedia mirror of the official FIFA list.

## Database contents
- teams            48 teams + confederation
- players          ~1,248 players: position, DOB, age, caps, goals, club, captain, coach
- matches          one row per (team, match), last 50 completed games each
- team_kpis        ppg, win/draw rate, GF/GA per game, last-10 form,
                   clean-sheet rate, ppg vs other WC-2026 teams
- squad_kpis       avg age, avg/total caps, total international goals, forwards' scoring
- pairing_features SQL view: any two teams -> KPI differentials (form_diff,
                   ppg_diff, gd_diff, exp_diff...) ready for W/D/L modeling

## Example queries
    -- strongest recent form
    SELECT team, ppg, ppg_last10, gd_pg FROM team_kpis ORDER BY ppg DESC LIMIT 10;

    -- feature row for a specific matchup
    SELECT * FROM pairing_features WHERE home_team='Mexico' AND away_team='South Africa';
