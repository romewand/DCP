"""Collect NASA planets discovered in one year from the interactive table."""
import argparse
import json
import logging
import os
import re
from datetime import datetime, timezone
from pathlib import Path

from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support.ui import WebDriverWait

URL = 'https://exoplanetarchive.ipac.caltech.edu/cgi-bin/TblView/nph-tblView?app=ExoTbls&config=PSCompPars'
ROW_LINKS = 'table.obj a[href*="/overview/"]'
HEADERS = {
    'planet_name': 'Planet Name', 'host_name': 'Host Name',
    'star_count': 'Number of Stars', 'planet_count': 'Number of Planets',
    'discovery_method': 'Discovery Method', 'discovery_year': 'Discovery Year',
    'discovery_facility': 'Discovery Facility', 'controversial_flag': 'Controversial Flag',
    'orbital_period_days': 'Orbital Period [days]',
    'radius_earth': 'Planet Radius [Earth Radius]', 'distance_pc': 'Distance [pc]',
}

# Read table cells, including the central value inside asymmetric error notation.
READ_ROWS = """
return Array.from(document.querySelectorAll('table.obj > tbody > tr'))
 .filter(row => row.querySelector('a[href*="/overview/"]'))
 .map(row => {
   const record = {};
   for (const [name, index] of Object.entries(arguments[0])) {
     const cell = row.children[index];
     record[name] = {text: cell.textContent.trim(),
       central: cell.querySelector('.supersubNumber')?.textContent.trim() ?? null};
   }
   return record;
 });
"""


def write_json(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False), encoding='utf-8')


def table_counts(driver):
    footer = driver.find_element(By.TAG_NAME, 'body').text
    match = re.search(r'Showing records\s+[\d,]+\s+to\s+[\d,]+\s+of\s+([\d,]+)\s*\(([\d,]+) total\)', footer)
    if not match:
        raise ValueError('The table record count is unavailable')
    return tuple(int(value.replace(',', '')) for value in match.groups())


def scrape(output, year=2025):
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    options = webdriver.ChromeOptions()
    options.add_argument('--headless=new')
    options.add_argument('--window-size=1600,1000')
    remote_url = os.environ.get('SELENIUM_REMOTE_URL')
    driver = None
    observations, names = [], set()
    try:
        driver = webdriver.Remote(command_executor=remote_url, options=options) if remote_url else webdriver.Chrome(options=options)
        driver.set_page_load_timeout(60)
        driver.get(URL)
        wait = WebDriverWait(driver, 60)
        wait.until(lambda d: d.find_elements(By.CSS_SELECTOR, ROW_LINKS))
        labels = driver.execute_script("return Array.from(document.querySelectorAll('table.hdr > tbody > tr:nth-child(2) > td')).map(c => c.querySelector('.hdrcell > div')?.textContent.trim() ?? '');")
        indices = {name: labels.index(label) for name, label in HEADERS.items()}
        year_column = indices['discovery_year'] + 1
        year_filter = driver.find_element(By.CSS_SELECTOR, f'table.hdr > tbody > tr:nth-child(3) > td:nth-child({year_column}) input')
        year_filter.send_keys(str(year), Keys.ENTER)

        def year_filter_ready(browser):
            rows = browser.execute_script(READ_ROWS, indices)
            return rows and all(row['discovery_year']['text'] == str(year) for row in rows)

        wait.until(year_filter_ready)
        expected, archive_total = table_counts(driver)
        if expected < 200:
            raise ValueError(f'Year {year} has only {expected} rows; at least 200 are required')
        logging.info('Discovery year %s: table shows %s planets', year, expected)
        for step in range(200):
            rows = driver.execute_script(READ_ROWS, indices)
            observations.extend(rows)
            names.update(row['planet_name']['text'] for row in rows)
            logging.info('Scroll %s: collected %s/%s distinct names', step, len(names), expected)
            if len(names) == expected:
                break
            previous_count = len(driver.find_elements(By.CSS_SELECTOR, ROW_LINKS))
            grid = driver.find_element(By.CSS_SELECTOR, 'div.objbox')
            driver.execute_script('arguments[0].scrollTop += arguments[0].clientHeight / 2;', grid)
            wait.until(lambda d: len(d.find_elements(By.CSS_SELECTOR, ROW_LINKS)) > previous_count)
        else:
            raise ValueError('The scroll limit was reached before collecting every filtered row')
        if table_counts(driver)[0] != expected:
            raise ValueError('The source count changed during collection; run again')
        write_json(output / 'raw.json', observations)
        write_json(output / 'collection.json', {
            'complete': True, 'source_url': URL, 'discovery_year': year,
            'collected_at_utc': datetime.now(timezone.utc).isoformat(),
            'displayed_total': expected, 'archive_total': archive_total,
            'observations': len(observations), 'unique_planets': len(names),
            'method': 'Selenium: year filter, grid scrolling and DOM cell extraction',
        })
        driver.save_screenshot(str(output / 'table.png'))
        logging.info('Collection complete: %s planets from %s', len(names), year)
        return str(output)
    except Exception as error:
        write_json(output / 'FAILED.json', {'error': str(error), 'unique_planets': len(names)})
        raise
    finally:
        if driver is not None:
            driver.quit()


if __name__ == '__main__':
    logging.basicConfig(level=logging.INFO, format='%(levelname)s %(message)s')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--year', type=int, default=2025)
    args = parser.parse_args()
    scrape(args.output, args.year)
