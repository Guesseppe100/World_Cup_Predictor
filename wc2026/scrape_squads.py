"""Scrape the FIFA-ratified final squads of all 48 WC2026 teams.

Source: the Wikipedia consolidated squads page, which mirrors the official
FIFA squad list (position per FIFA list, age as of June 11 2026, caps/goals
before the tournament, last club played for). One HTTP request covers all
1,248 players -- no Selenium, no per-team scraping.

Output: data/clean/squads_2026.csv
Columns: team, confederation, player_name, position, dob, age, caps, goals,
         club, is_captain, coach
"""
import logging
import re

import pandas as pd
from bs4 import BeautifulSoup

from config import CLEAN_DIR, TEAMS, WIKIPEDIA_SQUADS_URL, canonical_team
from http_client import get

log = logging.getLogger(__name__)

DOB_RE = re.compile(r"\((\d{4}-\d{2}-\d{2})\)")
AGE_RE = re.compile(r"aged?\s+(\d+)")
VALID_POSITIONS = {"GK", "DF", "MF", "FW"}


def _clean_int(text: str) -> int | None:
    digits = re.sub(r"[^\d]", "", text or "")
    return int(digits) if digits else None


def parse_squad_table(table, team: str, coach: str) -> list[dict]:
    """Parse one team's wikitable into player dicts."""
    players = []
    for row in table.find_all("tr"):
        cells = row.find_all(["td", "th"])
        if len(cells) < 7:
            continue
        pos_cell = cells[1].get_text(" ", strip=True)
        pos = next((p for p in VALID_POSITIONS if p in pos_cell), None)
        if pos is None:  # header row or malformed
            continue
        name_cell = cells[2]
        name = name_cell.get_text(" ", strip=True)
        is_captain = "captain" in name.lower()
        name = re.sub(r"\s*\(captain\)\s*", "", name, flags=re.I).strip()

        dob_text = cells[3].get_text(" ", strip=True)
        dob_match = DOB_RE.search(str(cells[3])) or DOB_RE.search(dob_text)
        age_match = AGE_RE.search(dob_text)
        players.append({
            "team": team,
            "confederation": TEAMS.get(team),
            "player_name": name,
            "position": pos,
            "dob": dob_match.group(1) if dob_match else None,
            "age": int(age_match.group(1)) if age_match else None,
            "caps": _clean_int(cells[4].get_text(strip=True)),
            "goals": _clean_int(cells[5].get_text(strip=True)),
            "club": cells[6].get_text(" ", strip=True),
            "is_captain": int(is_captain),
            "coach": coach,
        })
    return players


def scrape_squads() -> pd.DataFrame:
    html = get(WIKIPEDIA_SQUADS_URL)
    soup = BeautifulSoup(html, "lxml")
    all_players: list[dict] = []
    seen_teams: set[str] = set()

    # Team sections are h3 headings (inside div.mw-heading on current
    # Wikipedia markup); each is followed by coach info and a wikitable.
    for heading in soup.find_all(["h3", "h4"]):
        team = canonical_team(heading.get_text(" ", strip=True))
        if team is None or team in seen_teams:
            continue
        # Walk forward to the squad table, capturing the coach on the way.
        node, coach, table = heading.parent, None, None
        for _ in range(30):
            node = node.find_next(["p", "table", "h3", "h4"])
            if node is None or node.name in ("h3", "h4"):
                break
            if node.name == "p" and coach is None and "Coach" in node.get_text():
                coach = node.get_text(" ", strip=True).replace("Coach:", "").strip()
            if node.name == "table" and "wikitable" in (node.get("class") or []):
                table = node
                break
        if table is None:
            log.warning("no squad table found for %s", team)
            continue
        squad = parse_squad_table(table, team, coach)
        if 23 <= len(squad) <= 26:
            all_players.extend(squad)
            seen_teams.add(team)
        else:
            log.warning("%s: parsed %d players (expected 23-26) -- skipped",
                        team, len(squad))

    missing = set(TEAMS) - seen_teams
    if missing:
        log.warning("teams missing from squad scrape: %s", sorted(missing))

    df = pd.DataFrame(all_players)
    CLEAN_DIR.mkdir(parents=True, exist_ok=True)
    out = CLEAN_DIR / "squads_2026.csv"
    df.to_csv(out, index=False)
    log.info("wrote %d players for %d teams -> %s", len(df), len(seen_teams), out)
    return df


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    scrape_squads()
