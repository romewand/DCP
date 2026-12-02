"""Run the three project stages locally, without Airflow."""
import argparse
import logging
from datetime import datetime, timezone
from pathlib import Path

from src.scraper import scrape
from src.cleaner import clean
from src.loader import load


if __name__ == '__main__':
    logging.basicConfig(level=logging.INFO, format='%(levelname)s %(message)s')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--year', type=int, default=2025)
    args = parser.parse_args()
    run_dir = Path('data/runs') / datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    scrape(run_dir, args.year)
    clean(run_dir)
    load(run_dir, 'data/output.db')
    logging.info('Finished. Evidence: %s; database: data/output.db', run_dir)
