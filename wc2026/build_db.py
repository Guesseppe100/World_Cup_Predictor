"""Build wc2026.db from the scraped CSVs, with validation and KPI tables.

Tables
------
teams            48 qualified teams + confederation
players          1 row per squad player (FIFA-ratified final lists)
matches          1 row per (team, match) -- each team's last 50 games
team_kpis        per-team form KPIs from the last 50 / last 10 games
squad_kpis       per-team squad-composition aggregates
match_features   head-to-head feature rows for any pairing (built on demand)

Run after the scrapers:  python build_db.py
Running it before scraping still creates the schema + seeded teams table.
"""
import logging
import sqlite3

import numpy as np
import pandas as pd

from config import CLEAN_DIR, DB_PATH, MATCHES_PER_TEAM, TEAMS

log = logging.getLogger(__name__)

SCHEMA = """
CREATE TABLE IF NOT EXISTS teams (
    team           TEXT PRIMARY KEY,
    confederation  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS players (
    team        TEXT NOT NULL REFERENCES teams(team),
    player_name TEXT NOT NULL,
    position    TEXT CHECK (position IN ('GK','DF','MF','FW')),
    dob         TEXT,
    age         INTEGER CHECK (age BETWEEN 15 AND 50),
    caps        INTEGER CHECK (caps >= 0),
    goals       INTEGER CHECK (goals >= 0),
    club        TEXT,
    is_captain  INTEGER DEFAULT 0,
    coach       TEXT
);
CREATE TABLE IF NOT EXISTS matches (
    team               TEXT NOT NULL REFERENCES teams(team),
    date               TEXT NOT NULL,
    comp               TEXT,
    round              TEXT,
    venue              TEXT,
    result             TEXT CHECK (result IN ('W','D','L')),
    gf                 INTEGER,
    ga                 INTEGER,
    opponent           TEXT,
    opponent_canonical TEXT,
    is_wc2026_opponent INTEGER
);
CREATE INDEX IF NOT EXISTS ix_players_team ON players(team);
CREATE INDEX IF NOT EXISTS ix_matches_team_date ON matches(team, date);
"""


def validate_squads(df: pd.DataFrame) -> pd.DataFrame:
    sizes = df.groupby("team").size()
    bad = sizes[(sizes < 23) | (sizes > 26)]
    if len(bad):
        log.warning("teams with unexpected squad size:\n%s", bad.to_string())
    gk = df[df.position == "GK"].groupby("team").size()
    no3gk = gk[gk < 3]
    if len(no3gk):
        log.warning("teams with <3 goalkeepers parsed:\n%s", no3gk.to_string())
    return df[df["team"].isin(TEAMS)]


def compute_team_kpis(matches: pd.DataFrame) -> pd.DataFrame:
    matches = matches.sort_values("date")
    pts = matches["result"].map({"W": 3, "D": 1, "L": 0})
    matches = matches.assign(points=pts,
                             win=(matches.result == "W").astype(int),
                             draw=(matches.result == "D").astype(int),
                             clean_sheet=(matches.ga == 0).astype(int))

    def agg(g: pd.DataFrame) -> pd.Series:
        last10 = g.tail(10)
        vs_wc = g[g.is_wc2026_opponent == 1]
        return pd.Series({
            "games": len(g),
            "ppg": g.points.mean(),
            "win_rate": g.win.mean(),
            "draw_rate": g.draw.mean(),
            "gf_pg": g.gf.mean(),
            "ga_pg": g.ga.mean(),
            "gd_pg": (g.gf - g.ga).mean(),
            "clean_sheet_rate": g.clean_sheet.mean(),
            "ppg_last10": last10.points.mean(),
            "gd_pg_last10": (last10.gf - last10.ga).mean(),
            "ppg_vs_wc_teams": vs_wc.points.mean() if len(vs_wc) else np.nan,
            "games_vs_wc_teams": len(vs_wc),
            "first_match": g.date.min(),
            "last_match": g.date.max(),
        })

    return matches.groupby("team").apply(agg, include_groups=False).round(3).reset_index()


def compute_squad_kpis(players: pd.DataFrame) -> pd.DataFrame:
    g = players.groupby("team")
    kpis = g.agg(
        n_players=("player_name", "count"),
        avg_age=("age", "mean"),
        avg_caps=("caps", "mean"),
        total_caps=("caps", "sum"),
        total_intl_goals=("goals", "sum"),
        max_caps=("caps", "max"),
    )
    fw = players[players.position == "FW"].groupby("team")
    kpis["fw_goals"] = fw["goals"].sum()
    kpis["fw_goals_per_cap"] = (fw["goals"].sum() / fw["caps"].sum()).replace(
        [np.inf, -np.inf], np.nan)
    return kpis.round(3).reset_index()


def build_match_features(con: sqlite3.Connection) -> None:
    """Pairwise feature view: every KPI as a home-away differential."""
    con.executescript("""
    DROP VIEW IF EXISTS pairing_features;
    CREATE VIEW pairing_features AS
    SELECT  h.team AS home_team, a.team AS away_team,
            h.ppg - a.ppg                        AS ppg_diff,
            h.ppg_last10 - a.ppg_last10          AS form_diff,
            h.gd_pg - a.gd_pg                    AS gd_diff,
            h.ppg_vs_wc_teams - a.ppg_vs_wc_teams AS wc_strength_diff,
            sh.avg_caps - sa.avg_caps            AS exp_diff,
            sh.avg_age - sa.avg_age              AS age_diff
    FROM team_kpis h
    JOIN team_kpis a  ON a.team != h.team
    JOIN squad_kpis sh ON sh.team = h.team
    JOIN squad_kpis sa ON sa.team = a.team;
    """)


def main() -> None:
    con = sqlite3.connect(DB_PATH)
    con.executescript(SCHEMA)
    teams = pd.DataFrame(sorted(TEAMS.items()), columns=["team", "confederation"])
    teams.to_sql("teams", con, if_exists="replace", index=False)
    log.info("teams table seeded with %d teams", len(teams))

    squads_csv = CLEAN_DIR / "squads_2026.csv"
    if squads_csv.exists():
        players = validate_squads(pd.read_csv(squads_csv))
        players.drop(columns=["confederation"], errors="ignore") \
               .to_sql("players", con, if_exists="replace", index=False)
        compute_squad_kpis(players).to_sql("squad_kpis", con,
                                           if_exists="replace", index=False)
        log.info("players: %d rows | squad_kpis: %d teams",
                 len(players), players["team"].nunique())
    else:
        log.warning("squads_2026.csv not found -- run scrape_squads.py first")

    matches_csv = CLEAN_DIR / "matches_recent.csv"
    if matches_csv.exists():
        m = pd.read_csv(matches_csv, parse_dates=["date"])
        m = m[m["team"].isin(TEAMS)]
        short = m.groupby("team").size()
        short = short[short < MATCHES_PER_TEAM]
        if len(short):
            log.warning("teams with fewer than %d matches:\n%s",
                        MATCHES_PER_TEAM, short.to_string())
        m.to_sql("matches", con, if_exists="replace", index=False)
        compute_team_kpis(m).to_sql("team_kpis", con,
                                    if_exists="replace", index=False)
        build_match_features(con)
        log.info("matches: %d rows | team_kpis ready | pairing_features view ready",
                 len(m))
    else:
        log.warning("matches_recent.csv not found -- run scrape_matches.py first")

    con.commit()
    con.close()
    log.info("database written to %s", DB_PATH)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    main()
