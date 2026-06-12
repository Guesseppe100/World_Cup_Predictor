"""One-command pipeline: scrape squads, scrape matches, build the database."""
import logging

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

from scrape_squads import scrape_squads
from scrape_matches import scrape_all
import build_db

if __name__ == "__main__":
    scrape_squads()      # 1 request  (~5 s)
    scrape_all()         # ~250-300 requests, rate-limited (~35 min first run)
    build_db.main()      # builds wc2026.db with KPI tables
