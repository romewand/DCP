"""Synthetic cases for parsing, duplicate conflicts and safe snapshot updates."""
import copy
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from selenium.common.exceptions import WebDriverException

from src.cleaner import clean_records, measurement
from src.loader import load
from src.scraper import scrape


def observation(name='Test planet'):
    values = dict(planet_name=name, host_name='Test star', discovery_method='Transit',
                  discovery_facility='Test facility', star_count='1', planet_count='1',
                  discovery_year='2020', controversial_flag='0', orbital_period_days='3.2',
                  radius_earth='', distance_pc='10')
    return {key: {'text': value, 'central': None} for key, value in values.items()}


class ScrapingFailureTests(unittest.TestCase):
    def test_browser_start_failure_is_recorded(self):
        with tempfile.TemporaryDirectory() as folder:
            run_dir = Path(folder) / 'run'
            with patch.dict('os.environ', {'SELENIUM_REMOTE_URL': ''}), \
                 patch('src.scraper.webdriver.Chrome', side_effect=WebDriverException('Browser unavailable')):
                with self.assertRaisesRegex(WebDriverException, 'Browser unavailable'):
                    scrape(run_dir)
            failure = json.loads((run_dir / 'FAILED.json').read_text(encoding='utf-8'))
            self.assertIn('Browser unavailable', failure['error'])
            self.assertEqual(failure['unique_planets'], 0)
            self.assertFalse((run_dir / 'collection.json').exists())

    def test_page_failure_is_recorded_and_browser_closed(self):
        with tempfile.TemporaryDirectory() as folder:
            run_dir = Path(folder) / 'run'
            with patch.dict('os.environ', {'SELENIUM_REMOTE_URL': ''}), \
                 patch('src.scraper.webdriver.Chrome') as browser:
                browser.return_value.get.side_effect = WebDriverException('Page unavailable')
                with self.assertRaisesRegex(WebDriverException, 'Page unavailable'):
                    scrape(run_dir)
                browser.return_value.quit.assert_called_once()
            failure = json.loads((run_dir / 'FAILED.json').read_text(encoding='utf-8'))
            self.assertIn('Page unavailable', failure['error'])
            self.assertFalse((run_dir / 'collection.json').exists())


class CleaningTests(unittest.TestCase):
    def test_scientific_display(self):
        self.assertEqual(measurement({'text': ''}), (None, None, ''))
        self.assertEqual(measurement({'text': '< 2.5'}), (2.5, '<', '< 2.5'))
        self.assertEqual(measurement({'text': '3.1±0.2'}), (3.1, '=', '3.1±0.2'))
        self.assertEqual(measurement({'text': '3.1+0.2−0.1', 'central': '3.1'}),
                         (3.1, '=', '3.1+0.2-0.1'))
        self.assertEqual(measurement({'text': '0'}), (0.0, '=', '0'))

    def test_invalid_numbers_stop_cleaning(self):
        for text in ('NaN', 'unknown', '-2', '1e999'):
            with self.subTest(text=text), self.assertRaises(ValueError):
                measurement({'text': text})

    def test_normalized_duplicate_and_missing_value(self):
        first = observation(' Test   planet ')
        second = observation('Test planet')
        rows, duplicates = clean_records([first, second], '2026-11-30T00:00:00+00:00')
        self.assertEqual((len(rows), duplicates), (1, 1))
        self.assertIsNone(rows[0]['radius_earth'])
        self.assertEqual(rows[0]['controversial_flag'], 0)

    def test_conflicting_duplicate_stops_cleaning(self):
        first, second = observation(), observation()
        second['distance_pc']['text'] = '11'
        with self.assertRaisesRegex(ValueError, 'Conflicting'):
            clean_records([first, second], '2026-11-30T00:00:00+00:00')


class LoadingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name)
        self.database = self.folder / 'test.db'
        self.rows, _ = clean_records([observation(f'Test {i:03}') for i in range(200)],
                                     '2026-11-30T00:00:00+00:00')
        (self.folder / 'collection.json').write_text(json.dumps({'complete': True, 'displayed_total': 200, 'discovery_year': 2020}))
        self.save_rows(self.rows)

    def save_rows(self, rows):
        (self.folder / 'cleaned.json').write_text(json.dumps(rows))

    def read_database(self):
        with closing(sqlite3.connect(self.database)) as connection:
            return connection.execute('SELECT * FROM planets ORDER BY planet_name').fetchall()

    def test_repeat_then_changed_snapshot(self):
        load(self.folder, self.database)
        first = self.read_database()
        load(self.folder, self.database)
        self.assertEqual(self.read_database(), first)
        changed = copy.deepcopy(self.rows)
        changed[0]['planet_name'] = 'New test planet'
        changed[1]['distance_pc'] = 12.0
        changed[1]['distance_pc_raw'] = '12'
        self.save_rows(changed)
        load(self.folder, self.database)
        with closing(sqlite3.connect(self.database)) as connection:
            self.assertEqual(connection.execute('SELECT COUNT(*) FROM planets').fetchone()[0], 200)
            self.assertIsNone(connection.execute("SELECT 1 FROM planets WHERE planet_name='Test 000'").fetchone())
            self.assertEqual(connection.execute("SELECT distance_pc FROM planets WHERE planet_name='Test 001'").fetchone()[0], 12)

    def test_failed_insert_rolls_back_previous_snapshot(self):
        load(self.folder, self.database)
        first = self.read_database()
        invalid = copy.deepcopy(self.rows)
        invalid[-1]['planet_count'] = -1
        self.save_rows(invalid)
        with self.assertRaises(sqlite3.IntegrityError):
            load(self.folder, self.database)
        self.assertEqual(self.read_database(), first)

    def test_failed_integrity_check_rolls_back_snapshot(self):
        load(self.folder, self.database)
        first = self.read_database()
        self.rows[0]['host_name'] = 'Changed host'
        self.save_rows(self.rows)

        # Use a real transaction, but simulate a failed final integrity check.
        class FailedIntegrityConnection(sqlite3.Connection):
            def execute(self, sql, parameters=()):
                if sql == 'PRAGMA integrity_check':
                    return super().execute("SELECT 'simulated integrity error'")
                return super().execute(sql, parameters)

        connection = sqlite3.connect(self.database, factory=FailedIntegrityConnection)
        with patch('src.loader.sqlite3.connect', return_value=connection):
            with self.assertRaisesRegex(ValueError, 'simulated integrity error'):
                load(self.folder, self.database)
        self.assertEqual(self.read_database(), first)

    def test_incomplete_snapshot_is_rejected(self):
        load(self.folder, self.database)
        first = self.read_database()
        self.save_rows(self.rows[:-1])
        with self.assertRaisesRegex(ValueError, 'incomplete'):
            load(self.folder, self.database)
        self.assertEqual(self.read_database(), first)

    def test_wrong_year_is_rejected(self):
        load(self.folder, self.database)
        first = self.read_database()
        self.rows[-1]['discovery_year'] = 2021
        self.save_rows(self.rows)
        with self.assertRaisesRegex(ValueError, 'Discovery year'):
            load(self.folder, self.database)
        self.assertEqual(self.read_database(), first)


if __name__ == '__main__':
    unittest.main()
