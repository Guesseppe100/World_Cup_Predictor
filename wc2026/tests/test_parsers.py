"""Offline tests for the parsers, using miniature HTML samples that copy the
real structure of the sources (verified June 2026)."""
import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from bs4 import BeautifulSoup

from scrape_squads import parse_squad_table
from scrape_matches import _parse_fixtures_table

WIKI_SAMPLE = """
<table class="wikitable">
<tr><th>No.</th><th>Pos.</th><th>Player</th><th>Date of birth (age)</th>
    <th>Caps</th><th>Goals</th><th>Club</th></tr>
<tr><td>1</td><td><a>GK</a></td><th scope="row"><a>Guillermo Ochoa</a></th>
    <td><span class="bday">(1985-07-13)</span>July 13, 1985 (aged 40)</td>
    <td>152</td><td>0</td><td><a>AEL Limassol</a></td></tr>
<tr><td>10</td><td><a>MF</a></td><th scope="row"><a>Edson Álvarez</a> (captain)</th>
    <td><span class="bday">(1997-10-24)</span>October 24, 1997 (aged 28)</td>
    <td>97</td><td>7</td><td><a>Fenerbahçe</a></td></tr>
</table>
"""

FBREF_SAMPLE = """
<table><thead><tr><th>Date</th><th>Comp</th><th>Round</th><th>Venue</th>
<th>Result</th><th>GF</th><th>GA</th><th>Opponent</th></tr></thead><tbody>
<tr><td>2026-03-31</td><td>Friendly</td><td></td><td>Home</td>
<td>W</td><td>2</td><td>1</td><td>pt Portugal</td></tr>
<tr><td>2025-11-18</td><td>WCQ</td><td>Group</td><td>Away</td>
<td>D</td><td>1 (4)</td><td>1 (2)</td><td>xx Atlantis</td></tr>
<tr><td>2026-06-20</td><td>World Cup</td><td>Group</td><td>Neutral</td>
<td></td><td></td><td></td><td>br Brazil</td></tr>
</tbody></table>
"""


def test_wiki_squad_parser():
    soup = BeautifulSoup(WIKI_SAMPLE, "lxml")
    players = parse_squad_table(soup.find("table"), "Mexico", "Javier Aguirre")
    assert len(players) == 2
    ochoa, edson = players
    assert ochoa["position"] == "GK" and ochoa["caps"] == 152
    assert ochoa["dob"] == "1985-07-13" and ochoa["age"] == 40
    assert edson["is_captain"] == 1 and edson["player_name"] == "Edson Álvarez"
    assert edson["goals"] == 7


def test_fbref_fixtures_parser():
    df = _parse_fixtures_table(FBREF_SAMPLE)
    assert df is not None and "Opponent" in df.columns
    done = df[df["Result"].isin(["W", "D", "L"])]
    assert len(done) == 2  # the unplayed WC fixture is excluded


if __name__ == "__main__":
    test_wiki_squad_parser()
    test_fbref_fixtures_parser()
    print("all parser tests passed")
