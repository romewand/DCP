"""Replace the current catalogue atomically only after a complete collection."""
import argparse
import json
import logging
import sqlite3
from pathlib import Path

COLUMNS = ['planet_name', 'host_name', 'discovery_method', 'discovery_facility',
           'star_count', 'planet_count', 'discovery_year', 'controversial_flag',
           'orbital_period_days', 'orbital_period_days_qualifier', 'orbital_period_days_raw',
           'radius_earth', 'radius_earth_qualifier', 'radius_earth_raw',
           'distance_pc', 'distance_pc_qualifier', 'distance_pc_raw', 'collected_at_utc']


def load(run_dir, database):
    run_dir, database = Path(run_dir), Path(database)
    manifest = json.loads((run_dir / 'collection.json').read_text(encoding='utf-8'))
    records = json.loads((run_dir / 'cleaned.json').read_text(encoding='utf-8'))
    expected = manifest['displayed_total']
    if manifest['complete'] is not True or len(records) != expected or expected < 200:
        raise ValueError('Refusing incomplete catalogue replacement')
    if len({r['planet_name'] for r in records}) != expected:
        raise ValueError('Duplicate planet names in cleaned input')
    if any(r['discovery_year'] != manifest['discovery_year'] for r in records):
        raise ValueError('Discovery year does not match the collection scope')
    rows = [tuple(r[column] for column in COLUMNS) for r in records]
    database.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(database)
    try:
        connection.executescript((Path(__file__).resolve().parents[1] / 'sql/schema.sql').read_text())
        with connection:
            before = connection.execute('SELECT COUNT(*) FROM planets').fetchone()[0]
            connection.execute('DELETE FROM planets')
            connection.executemany(f"INSERT INTO planets ({','.join(COLUMNS)}) VALUES ({','.join('?' for _ in COLUMNS)})", rows)
            actual = connection.execute(f"SELECT {','.join(COLUMNS)} FROM planets ORDER BY planet_name").fetchall()
            if actual != sorted(rows, key=lambda r: r[0]):
                raise ValueError('Stored values differ from cleaned values')
            integrity = connection.execute('PRAGMA integrity_check').fetchone()[0]
            if integrity != 'ok':
                raise ValueError(f'SQLite integrity check: {integrity}')
    finally:
        connection.close()
    summary = {'previous_records': before, 'stored_records': len(rows),
               'matches_cleaned_values': True, 'sqlite_integrity': integrity,
               'discovery_year': manifest['discovery_year'],
               'policy': 'Replace the selected-year catalogue in one transaction.'}
    (run_dir / 'loading.json').write_text(json.dumps(summary, indent=2), encoding='utf-8')
    logging.info('Stored %s planets (previous snapshot: %s)', len(rows), before)
    return summary


if __name__ == '__main__':
    logging.basicConfig(level=logging.INFO)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run-dir', type=Path, required=True)
    parser.add_argument('--database', type=Path, default=Path('data/output.db'))
    args = parser.parse_args()
    load(args.run_dir, args.database)
