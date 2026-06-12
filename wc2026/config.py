"""Central configuration for the WC2026 scraping pipeline."""
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
RAW_DIR = BASE_DIR / "data" / "raw"
CLEAN_DIR = BASE_DIR / "data" / "clean"
DB_PATH = BASE_DIR / "wc2026.db"

# --- Sources -----------------------------------------------------------------
# Official FIFA-ratified final squads (FIFA confirmed all 48 on June 2, 2026;
# this page mirrors the official list incl. position, DOB, caps, goals, club).
WIKIPEDIA_SQUADS_URL = "https://en.wikipedia.org/wiki/2026_FIFA_World_Cup_squads"

# FBref: match histories. The 2026 World Cup competition page links every
# participating national team's page, from which we follow "Scores & Fixtures".
FBREF_BASE = "https://fbref.com"
FBREF_WC2026_URL = "https://fbref.com/en/comps/1/2026/2026-World-Cup-Stats"

# FBref/Sports-Reference scraping policy: stay UNDER 10 requests per minute
# or your IP gets blocked for 24h. 7 seconds between live requests is safe.
REQUEST_INTERVAL_SECONDS = 7.0
USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36 wc2026-research-pipeline"
)

MATCHES_PER_TEAM = 50  # most recent completed games to keep per team

# --- The 48 qualified teams (verified June 2026) ------------------------------
# name -> confederation. Names follow Wikipedia/FBref English conventions.
TEAMS = {
    # Hosts + CONCACAF
    "Canada": "CONCACAF", "Mexico": "CONCACAF", "United States": "CONCACAF",
    "Panama": "CONCACAF", "Curaçao": "CONCACAF", "Haiti": "CONCACAF",
    # CONMEBOL
    "Argentina": "CONMEBOL", "Brazil": "CONMEBOL", "Ecuador": "CONMEBOL",
    "Uruguay": "CONMEBOL", "Colombia": "CONMEBOL", "Paraguay": "CONMEBOL",
    # UEFA
    "Austria": "UEFA", "Belgium": "UEFA", "Bosnia and Herzegovina": "UEFA",
    "Croatia": "UEFA", "Czech Republic": "UEFA", "England": "UEFA",
    "France": "UEFA", "Germany": "UEFA", "Netherlands": "UEFA",
    "Norway": "UEFA", "Portugal": "UEFA", "Scotland": "UEFA",
    "Spain": "UEFA", "Sweden": "UEFA", "Switzerland": "UEFA", "Türkiye": "UEFA",
    # CAF
    "Algeria": "CAF", "Cape Verde": "CAF", "Egypt": "CAF", "Ghana": "CAF",
    "Côte d'Ivoire": "CAF", "Morocco": "CAF", "Senegal": "CAF",
    "South Africa": "CAF", "Tunisia": "CAF", "DR Congo": "CAF",
    # AFC
    "Australia": "AFC", "IR Iran": "AFC", "Japan": "AFC", "Jordan": "AFC",
    "Qatar": "AFC", "Saudi Arabia": "AFC", "South Korea": "AFC",
    "Uzbekistan": "AFC", "Iraq": "AFC",
    # OFC
    "New Zealand": "OFC",
}

# Wikipedia / FBref sometimes use variant spellings; map aliases -> canonical.
TEAM_ALIASES = {
    "Czechia": "Czech Republic",
    "Turkey": "Türkiye",
    "Korea Republic": "South Korea",
    "Iran": "IR Iran",
    "Ivory Coast": "Côte d'Ivoire",
    "USA": "United States",
    "Congo DR": "DR Congo",
    "Democratic Republic of the Congo": "DR Congo",
    "Cabo Verde": "Cape Verde",
    "Curacao": "Curaçao",
}


def canonical_team(name: str) -> str | None:
    """Return the canonical team name, or None if not a WC2026 team."""
    name = name.strip()
    name = TEAM_ALIASES.get(name, name)
    return name if name in TEAMS else None
