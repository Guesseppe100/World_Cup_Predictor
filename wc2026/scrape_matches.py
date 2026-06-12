"""Scrape the last N completed matches of every WC2026 national team from FBref.

Strategy
--------
1. Fetch the FBref 2026 World Cup competition page once; it links every
   participating national team's page (URL pattern /en/squads/<id>/...).
2. For each team, open its "Scores & Fixtures" (match logs) page.
3. National teams play ~10-14 games a year, so 50 games spans ~4 seasons:
   follow the "Previous Season" link and keep collecting completed matches
   until MATCHES_PER_TEAM are gathered.

FBref policy: < 10 requests/minute or a 24h IP ban. The http_client enforces
a 7s spacing, and every page is disk-cached, so a re-run after a crash only
fetches what is missing. Full first run: roughly 250-300 requests (~35 min).

Output: data/clean/matches_recent.csv -- one row per (team, match):
  team, date, comp, round, venue, result, gf, ga, opponent, is_wc2026_opponent
"""
import logging
import re
from io import StringIO

import pandas as pd
from bs4 import BeautifulSoup

from config import (CLEAN_DIR, FBREF_BASE, FBREF_WC2026_URL,
                    MATCHES_PER_TEAM, TEAMS, canonical_team)
from http_client import get

log = logging.getLogger(__name__)

SQUAD_HREF_RE = re.compile(r"^/en/squads/[0-9a-f]{8}/")


def discover_team_urls() -> dict[str, str]:
    """Map canonical team name -> FBref national-team page URL."""
    html = get(FBREF_WC2026_URL)
    soup = BeautifulSoup(html, "lxml")
    urls: dict[str, str] = {}
    for a in soup.find_all("a", href=SQUAD_HREF_RE):
        team = canonical_team(re.sub(r"\s+(men|national team)$", "", 
                                     a.get_text(strip=True), flags=re.I))
        if team and team not in urls:
            urls[team] = FBREF_BASE + a["href"]
    missing = set(TEAMS) - set(urls)
    if missing:
        log.warning("FBref links not found for: %s", sorted(missing))
    log.info("discovered %d/%d team URLs", len(urls), len(TEAMS))
    return urls


def _find_fixtures_url(team_page_html: str) -> str | None:
    soup = BeautifulSoup(team_page_html, "lxml")
    a = soup.find("a", string=re.compile(r"Scores\s*&\s*Fixtures", re.I))
    if a is None:
        a = soup.find("a", href=re.compile(r"/matchlogs/"))
    return FBREF_BASE + a["href"] if a else None


def _find_prev_season_url(fixtures_html: str) -> str | None:
    soup = BeautifulSoup(fixtures_html, "lxml")
    a = soup.find("a", class_="prev") or \
        soup.find("a", string=re.compile(r"Previous Season", re.I))
    return FBREF_BASE + a["href"] if a else None


def _parse_fixtures_table(html: str) -> pd.DataFrame | None:
    """Extract the schedule table (the one with an Opponent column)."""
    try:
        for df in pd.read_html(StringIO(html)):
            if "Opponent" in df.columns and "Result" in df.columns:
                return df
    except ValueError:
        pass
    return None


def scrape_team_matches(team: str, team_url: str) -> pd.DataFrame:
    rows: list[pd.DataFrame] = []
    collected = 0
    page_html = get(team_url)
    fixtures_url = _find_fixtures_url(page_html)
    for _ in range(8):  # at most 8 seasons back
        if fixtures_url is None:
            break
        fix_html = get(fixtures_url)
        table = _parse_fixtures_table(fix_html)
        if table is not None:
            done = table[table["Result"].isin(["W", "D", "L"])].copy()
            rows.append(done)
            collected += len(done)
            if collected >= MATCHES_PER_TEAM:
                break
        fixtures_url = _find_prev_season_url(fix_html)

    if not rows:
        log.error("%s: no fixtures parsed", team)
        return pd.DataFrame()

    df = pd.concat(rows, ignore_index=True)
    keep = [c for c in ["Date", "Comp", "Round", "Venue", "Result",
                        "GF", "GA", "Opponent"] if c in df.columns]
    df = df[keep].rename(columns=str.lower)
    df["date"] = pd.to_datetime(df["date"], errors="coerce")
    df = (df.dropna(subset=["date"]).sort_values("date", ascending=False)
            .head(MATCHES_PER_TEAM))
    # Penalty shootouts appear as e.g. "1 (4)" -- keep the 90/120-min score.
    for col in ("gf", "ga"):
        df[col] = pd.to_numeric(df[col].astype(str).str.extract(r"^(\d+)")[0],
                                errors="coerce")
    df.insert(0, "team", team)
    df["opponent_canonical"] = df["opponent"].map(
        lambda x: canonical_team(re.sub(r"^[a-z]{2,3}\s+", "", str(x))))
    df["is_wc2026_opponent"] = df["opponent_canonical"].notna().astype(int)
    log.info("%s: %d matches (%s -> %s)", team, len(df),
             df["date"].min().date(), df["date"].max().date())
    return df


def scrape_all() -> pd.DataFrame:
    urls = discover_team_urls()
    frames = []
    for team in sorted(TEAMS):
        if team not in urls:
            log.error("skipping %s -- no FBref URL discovered", team)
            continue
        try:
            frames.append(scrape_team_matches(team, urls[team]))
        except Exception:
            log.exception("failed scraping %s; continuing", team)
    df = pd.concat([f for f in frames if not f.empty], ignore_index=True)
    CLEAN_DIR.mkdir(parents=True, exist_ok=True)
    out = CLEAN_DIR / "matches_recent.csv"
    df.to_csv(out, index=False)
    log.info("wrote %d team-match rows -> %s", len(df), out)
    return df


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    scrape_all()
