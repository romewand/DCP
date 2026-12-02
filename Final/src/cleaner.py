"""Normalize observed cells while retaining missing values and scientific limits."""
import argparse
import json
import logging
import math
import re
from datetime import datetime
from pathlib import Path

TEXT_FIELDS = ['planet_name', 'host_name', 'discovery_method', 'discovery_facility']
INTEGER_FIELDS = ['star_count', 'planet_count', 'discovery_year', 'controversial_flag']
MEASUREMENTS = ['orbital_period_days', 'radius_earth', 'distance_pc']
NUMBER = r'[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?'


def normalize(value):
    return ' '.join(value.replace('\u2212', '-').split())


def measurement(cell):
    raw = normalize(cell['text'])
    if not raw:
        return None, None, raw
    qualifier = raw[0] if raw[0] in '<>' else '='
    central = normalize(cell['central']) if cell.get('central') else raw
    # Asymmetric errors have a separate central DOM span. Symmetric errors
    # remain in the displayed text after the plus/minus symbol.
    central = central.split('±', 1)[0].lstrip('<>').strip()
    if re.fullmatch(NUMBER, central) is None:
        raise ValueError(f'Unrecognized measurement: {raw!r}')
    value = float(central)
    if not math.isfinite(value) or value < 0:
        raise ValueError(f'Invalid physical value: {raw!r}')
    return value, qualifier, raw


def clean_records(observations, collected_at):
    unique = {}
    duplicates = 0
    current_year = datetime.fromisoformat(collected_at).year
    for position, source in enumerate(observations):
        try:
            row = {field: normalize(source[field]['text']) for field in TEXT_FIELDS}
            if not all(row.values()):
                raise ValueError('Missing identifying or discovery text')
            for field in INTEGER_FIELDS:
                row[field] = int(normalize(source[field]['text']))
            if row['star_count'] < 0 or row['planet_count'] < 1:
                raise ValueError('Invalid system counts')
            if not 1800 <= row['discovery_year'] <= current_year or row['controversial_flag'] not in (0, 1):
                raise ValueError('Invalid discovery year or controversy flag')
            for field in MEASUREMENTS:
                row[field], row[field + '_qualifier'], row[field + '_raw'] = measurement(source[field])
            row['collected_at_utc'] = collected_at
            name = row['planet_name']
            if name in unique:
                if unique[name] != row:
                    raise ValueError(f'Conflicting repeated observations for {name}')
                duplicates += 1
            else:
                unique[name] = row
        except (KeyError, ValueError, TypeError) as error:
            raise ValueError(f'Observation {position}: {error}') from error
    return list(unique.values()), duplicates


def clean(run_dir):
    run_dir = Path(run_dir)
    manifest = json.loads((run_dir / 'collection.json').read_text(encoding='utf-8'))
    if manifest['complete'] is not True:
        raise ValueError('Collection is incomplete')
    observations = json.loads((run_dir / 'raw.json').read_text(encoding='utf-8'))
    if len(observations) != manifest['observations']:
        raise ValueError('Observation count does not match manifest')
    records, duplicates = clean_records(observations, manifest['collected_at_utc'])
    if len(records) < 200 or len(records) != manifest['displayed_total']:
        raise ValueError('Cleaned count must match the filtered table and contain at least 200 rows')
    if any(row['discovery_year'] != manifest['discovery_year'] for row in records):
        raise ValueError('A planet does not match the selected discovery year')
    summary = {'observations': len(observations), 'duplicates_removed': duplicates,
               'cleaned_records': len(records),
               'missing_measurements': {field: sum(r[field] is None for r in records) for field in MEASUREMENTS},
               'limited_measurements': {field: sum(r[field + '_qualifier'] in ('<', '>') for r in records) for field in MEASUREMENTS},
               'policy': 'Retain missing measurements as null; preserve limits and displayed uncertainty text. Conflicting or malformed rows stop the run.'}
    for filename, value in [('cleaned.json', records), ('cleaning.json', summary)]:
        (run_dir / filename).write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False), encoding='utf-8')
    logging.info('Cleaned %s planets; removed %s overlapping observations', len(records), duplicates)
    return str(run_dir)


if __name__ == '__main__':
    logging.basicConfig(level=logging.INFO)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run-dir', type=Path, required=True)
    clean(parser.parse_args().run_dir)
