"""
World Cup database ETL
Builds worldcup.db from the repo's raw sources:
  - Bases/archive-3/matches_1930_2022.csv      -> matches (master fact table)
  - Bases/archive/wcmatches.csv                -> cross-validation of outcomes
  - futbol_players_scrapper/*.xlsx             -> squad_players (scraped player data)
  - Bases/archive-3/fifa_ranking_2022-10-06.csv-> fifa_ranking (snapshot)
Then derives:
  - team_tournament_features (squad aggregates per team per World Cup)
  - elo history + match_features (model-ready table with W/D/L label)

Usage: python etl.py <repo_root> <output_db_path>
"""
import sys
import sqlite3
from pathlib import Path

import numpy as np
import pandas as pd

REPO = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("repo/WorldCup")
DB_PATH = Path(sys.argv[2]) if len(sys.argv) > 2 else Path("worldcup.db")

SCRAPER = REPO / "futbol_players_scrapper"

# ---------------------------------------------------------------------------
# 1. Canonical team names: Spanish (scraped player files) -> English (matches)
# ---------------------------------------------------------------------------
ES_TO_EN = {
    "Alemania": "Germany", "Alemania Federal": "West Germany",
    "Alemania Occidental": "West Germany", "Alemania Oriental": "Germany DR",
    "Angola": "Angola", "Arabia Saudita": "Saudi Arabia", "Argelia": "Algeria",
    "Argentina": "Argentina", "Australia": "Australia", "Austria": "Austria",
    "Bolivia": "Bolivia", "Bosnia Herzegovina": "Bosnia and Herzegovina",
    "Brasil": "Brazil", "Bulgaria": "Bulgaria", "Bélgica": "Belgium",
    "Camerún": "Cameroon", "Canadá": "Canada", "Checoslovaquia": "Czechoslovakia",
    "Chile": "Chile", "China": "China PR", "Colombia": "Colombia",
    "Corea del Norte": "Korea DPR", "Corea del Sur": "Korea Republic",
    "Costa Rica": "Costa Rica", "Costa de Marfil": "Côte d'Ivoire",
    "Croacia": "Croatia", "Dinamarca": "Denmark", "Ecuador": "Ecuador",
    "Egipto": "Egypt", "El Salvador": "El Salvador", "Escocia": "Scotland",
    "Eslovenia": "Slovenia", "España": "Spain", "Estados Unidos": "United States",
    "Francia": "France", "Ghana": "Ghana", "Grecia": "Greece", "Haití": "Haiti",
    "Honduras": "Honduras", "Hungría": "Hungary", "Inglaterra": "England",
    "Irak": "Iraq", "Irlanda": "Republic of Ireland",
    "Irlanda del Norte": "Northern Ireland", "Irán": "IR Iran",
    "Islandia": "Iceland", "Israel": "Israel", "Italia": "Italy",
    "Jamaica": "Jamaica", "Japón": "Japan", "Marruecos": "Morocco",
    "México": "Mexico", "Nigeria": "Nigeria", "Noruega": "Norway",
    "Panamá": "Panama", "Paraguay": "Paraguay", "Países Bajos": "Netherlands",
    "Perú": "Peru", "Polonia": "Poland", "Portugal": "Portugal",
    "RF de Yugoslavia": "FR Yugoslavia", "República Checa": "Czech Republic",
    "Rumania": "Romania", "Rumanía": "Romania", "Rusia": "Russia",
    "Senegal": "Senegal", "Serbia": "Serbia",
    "Serbia y Montenegro": "Serbia and Montenegro", "Sudáfrica": "South Africa",
    "Suecia": "Sweden", "Suiza": "Switzerland", "Togo": "Togo",
    "Trinidad y Tobago": "Trinidad and Tobago", "Turquía": "Türkiye",
    "Túnez": "Tunisia", "Ucrania": "Ukraine", "Unión Soviética": "Soviet Union",
    "Emiratos Árabes Unidos": "United Arab Emirates",
    "Uruguay": "Uruguay", "Yugoslavia": "Yugoslavia", "Zaire": "Zaire",
}

POSITION_ES_TO_CODE = {
    "Portero": "GK", "Defensa": "DF", "Centrocampista": "MF",
    "Mediocampista": "MF", "Delantero": "FW",
}


def load_matches() -> pd.DataFrame:
    m = pd.read_csv(REPO / "Bases/archive-3/matches_1930_2022.csv")
    m = m.rename(columns={
        "Year": "year", "Date": "date", "Round": "round",
        "Attendance": "attendance", "Venue": "venue", "Host": "host",
    })
    keep = [
        "year", "date", "round", "home_team", "away_team",
        "home_score", "away_score", "home_penalty", "away_penalty",
        "home_xg", "away_xg", "attendance", "venue", "host",
    ]
    m = m[keep].copy()
    m["date"] = pd.to_datetime(m["date"], errors="coerce")
    m = m.sort_values("date").reset_index(drop=True)
    m.insert(0, "match_id", range(1, len(m) + 1))

    group_rounds = m["round"].str.contains("Group|First group|Second group|First round", case=False, na=False)
    m["stage_type"] = np.where(group_rounds, "group", "knockout")

    # Outcome from home perspective on the played score (draws possible in
    # knockouts that went to a shootout -- the shootout is stored separately).
    m["outcome"] = np.select(
        [m["home_score"] > m["away_score"], m["home_score"] < m["away_score"]],
        ["H", "A"], default="D",
    )
    m["shootout_winner"] = np.select(
        [m["home_penalty"] > m["away_penalty"], m["home_penalty"] < m["away_penalty"]],
        [m["home_team"], m["away_team"]], default=None,
    )
    return m


def cross_validate_outcomes(matches: pd.DataFrame) -> str:
    wc = pd.read_csv(REPO / "Bases/archive/wcmatches.csv")
    wc["date"] = pd.to_datetime(wc["date"], errors="coerce")
    merged = matches.merge(
        wc[["date", "home_team", "away_team", "outcome"]],
        on=["date", "home_team", "away_team"], how="inner", suffixes=("", "_wc"),
    )
    agree = (merged["outcome"] == merged["outcome_wc"]).mean()
    return f"{len(merged)} matches matched against wcmatches.csv, outcome agreement {agree:.1%}"


def load_squads() -> pd.DataFrame:
    base = pd.read_excel(SCRAPER / "Mundial_Historic_players.xlsx")

    # 1990 exists only in the per-year enriched file -- union it into the base.
    extra_1990 = pd.read_excel(SCRAPER / "World_cup_players/LINK_Datos_1990.xlsx")
    base_cols = ["pais", "Nombre_jugador", "Posicion", "Edad", "Partidos_jugados", "Club", "Año"]
    missing_years = set(extra_1990["Año"].unique()) - set(base["Año"].unique())
    if missing_years:
        base = pd.concat([base[base_cols], extra_1990[base_cols]], ignore_index=True)
    else:
        base = base[base_cols]

    # Enrichment (height, debut year) from every per-year file that has it.
    enrich_files = sorted((SCRAPER / "World_cup_players").glob("LINK_Datos_*.xlsx"))
    enrich_files += [SCRAPER / "LINK_Datos_2002.xlsx", SCRAPER / "Football_Pyers_data.xlsx"]
    frames = []
    for f in enrich_files:
        df = pd.read_excel(f)
        cols = [c for c in ["pais", "Nombre_jugador", "Año", "player_altura", "debut_year"] if c in df.columns]
        if "player_altura" in cols or "debut_year" in cols:
            frames.append(df[cols])
    enrich = pd.concat(frames, ignore_index=True)
    enrich = enrich.drop_duplicates(subset=["pais", "Nombre_jugador", "Año"], keep="first")

    sq = base.merge(enrich, on=["pais", "Nombre_jugador", "Año"], how="left")

    sq = sq.rename(columns={
        "pais": "team_es", "Nombre_jugador": "player_name", "Posicion": "position_es",
        "Edad": "age", "Partidos_jugados": "caps", "Club": "club", "Año": "year",
        "player_altura": "height_m",
    })
    sq["team"] = sq["team_es"].map(ES_TO_EN)
    sq["position"] = sq["position_es"].map(POSITION_ES_TO_CODE).fillna("OTHER")
    sq["age"] = pd.to_numeric(sq["age"], errors="coerce")
    sq["caps"] = pd.to_numeric(sq["caps"], errors="coerce")
    sq["height_m"] = pd.to_numeric(
        sq["height_m"].astype(str).str.replace(",", ".", regex=False), errors="coerce"
    )
    sq.loc[(sq["height_m"] < 1.5) | (sq["height_m"] > 2.2), "height_m"] = np.nan
    sq.loc[(sq["age"] < 15) | (sq["age"] > 45), "age"] = np.nan
    sq.loc[(sq["caps"] < 0) | (sq["caps"] > 200), "caps"] = np.nan
    sq["debut_year"] = pd.to_numeric(sq.get("debut_year"), errors="coerce")
    sq["experience_years"] = (sq["year"] - sq["debut_year"]).clip(lower=0, upper=30)
    return sq[["year", "team", "team_es", "player_name", "position", "age",
               "caps", "height_m", "experience_years", "club"]]


def squad_features(squads: pd.DataFrame) -> pd.DataFrame:
    g = squads.groupby(["year", "team"])
    feat = g.agg(
        n_players=("player_name", "count"),
        avg_age=("age", "mean"),
        avg_caps=("caps", "mean"),
        total_caps=("caps", "sum"),
        avg_height=("height_m", "mean"),
        avg_experience=("experience_years", "mean"),
    ).reset_index()
    fw_caps = (squads[squads["position"] == "FW"].groupby(["year", "team"])["caps"]
               .mean().rename("avg_caps_forwards").reset_index())
    return feat.merge(fw_caps, on=["year", "team"], how="left").round(2)


def compute_elo(matches: pd.DataFrame, k: float = 32.0, start: float = 1500.0):
    """Pre-match Elo for both teams of every match, chronological, WC matches only."""
    ratings: dict[str, float] = {}
    home_pre, away_pre = [], []
    for row in matches.itertuples(index=False):
        ra = ratings.get(row.home_team, start)
        rb = ratings.get(row.away_team, start)
        home_pre.append(ra)
        away_pre.append(rb)
        exp_a = 1.0 / (1.0 + 10 ** ((rb - ra) / 400.0))
        score_a = {"H": 1.0, "D": 0.5, "A": 0.0}[row.outcome]
        margin = abs(row.home_score - row.away_score)
        mult = 1.0 if margin <= 1 else 1.0 + 0.5 * np.log1p(margin - 1)
        ratings[row.home_team] = ra + k * mult * (score_a - exp_a)
        ratings[row.away_team] = rb + k * mult * ((1 - score_a) - (1 - exp_a))
    return home_pre, away_pre, ratings


def build_match_features(matches: pd.DataFrame, tf: pd.DataFrame) -> pd.DataFrame:
    mf = matches[["match_id", "year", "date", "stage_type", "round",
                  "home_team", "away_team", "outcome"]].copy()
    h_pre, a_pre, _ = compute_elo(matches)
    mf["elo_home"], mf["elo_away"] = np.round(h_pre, 1), np.round(a_pre, 1)
    mf["elo_diff"] = (mf["elo_home"] - mf["elo_away"]).round(1)

    for side in ("home", "away"):
        side_tf = tf.add_prefix(f"{side}_").rename(
            columns={f"{side}_year": "year", f"{side}_team": f"{side}_team"})
        mf = mf.merge(side_tf, on=["year", f"{side}_team"], how="left")

    for col in ("avg_age", "avg_caps", "avg_height", "avg_experience"):
        mf[f"{col}_diff"] = (mf[f"home_{col}"] - mf[f"away_{col}"]).round(2)
    mf["host_is_home"] = (mf["home_team"] == matches["host"]).astype(int)
    return mf


def main():
    matches = load_matches()
    print("matches:", len(matches), "| years:", matches["year"].min(), "-", matches["year"].max())
    print("cross-validation:", cross_validate_outcomes(matches))

    squads = load_squads()
    unmapped = squads[squads["team"].isna()]["team_es"].unique().tolist()
    print("squad players:", len(squads), "| tournaments:", sorted(squads['year'].unique()))
    print("unmapped country names:", unmapped or "none")

    tf = squad_features(squads)
    mf = build_match_features(matches, tf)
    covered = mf[["home_n_players", "away_n_players"]].notna().all(axis=1).mean()
    print(f"match_features rows: {len(mf)} | squad features on both sides: {covered:.1%}")

    rankings = pd.read_csv(REPO / "Bases/archive-3/fifa_ranking_2022-10-06.csv")
    tournaments = pd.read_csv(REPO / "Bases/archive-3/world_cup.csv").rename(
        columns=str.lower)

    con = sqlite3.connect(DB_PATH)
    matches.to_sql("matches", con, if_exists="replace", index=False)
    squads.to_sql("squad_players", con, if_exists="replace", index=False)
    tf.to_sql("team_tournament_features", con, if_exists="replace", index=False)
    mf.to_sql("match_features", con, if_exists="replace", index=False)
    rankings.to_sql("fifa_ranking_2022", con, if_exists="replace", index=False)
    tournaments.to_sql("tournaments", con, if_exists="replace", index=False)
    cur = con.cursor()
    cur.executescript("""
        CREATE INDEX IF NOT EXISTS ix_matches_year ON matches(year);
        CREATE INDEX IF NOT EXISTS ix_squad_team_year ON squad_players(team, year);
        CREATE INDEX IF NOT EXISTS ix_mf_year ON match_features(year);
    """)
    con.commit()

    print("\n--- Descriptive baseline (what the model must beat) ---")
    print(mf["outcome"].value_counts(normalize=True).round(3).to_string())
    print("\nDraw rate by stage:")
    print(mf.groupby("stage_type")["outcome"].apply(lambda s: (s == "D").mean()).round(3).to_string())
    mf_elo = mf[mf["elo_diff"].abs() > 0].copy()
    mf_elo["elo_bucket"] = pd.cut(mf_elo["elo_diff"], [-1000, -100, -25, 25, 100, 1000],
                                  labels=["away ++", "away +", "even", "home +", "home ++"])
    print("\nHome win rate by Elo gap:")
    print(mf_elo.groupby("elo_bucket", observed=True)["outcome"]
          .apply(lambda s: (s == "H").mean()).round(3).to_string())
    higher_elo_wins = np.where(mf["elo_diff"] > 0, mf["outcome"] == "H", mf["outcome"] == "A").mean()
    print(f"\nNaive baseline 'higher Elo wins': {higher_elo_wins:.1%} accuracy")
    con.close()
    print(f"\nDatabase written to {DB_PATH.resolve()}")


if __name__ == "__main__":
    main()
