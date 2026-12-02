"""Update the selected-year catalogue once a day."""
from datetime import datetime, timedelta, timezone
from pathlib import Path

from airflow.sdk import dag, task
from src.scraper import scrape
from src.cleaner import clean
from src.loader import load


@dag(
    dag_id='exoplanet_catalogue',
    start_date=datetime(2026, 11, 1, tzinfo=timezone.utc),
    schedule='0 0 * * *',
    catchup=False,
    max_active_runs=1,
    default_args={'retries': 2, 'retry_delay': timedelta(minutes=1)},
)
def exoplanet_catalogue():
    @task
    def scraping():
        run_dir = Path('data/runs') / datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
        return scrape(run_dir, year=2025)

    @task
    def cleaning(run_dir):
        return clean(run_dir)

    @task
    def loading(run_dir):
        return load(run_dir, 'data/output.db')

    raw_folder = scraping()
    cleaned_folder = cleaning(raw_folder)
    loading(cleaned_folder)


exoplanet_catalogue()
