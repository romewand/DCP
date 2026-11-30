# Final: exoplanet catalogue

Planned pipeline: NASA interactive table → Selenium → cleaning → SQLite → Airflow.
The assignment requires at least 200 cleaned records and an Airflow schedule no
more frequent than once per day.

Current stage: the SQLite table schema. The complete pipeline is not ready.
Full live collection has not passed verification; no complete dataset or
successful Airflow run is claimed.

## Source

- [NASA PSCompPars interactive table](https://exoplanetarchive.ipac.caltech.edu/cgi-bin/TblView/nph-tblView?app=ExoTbls&config=PSCompPars)
- [Column definitions](https://exoplanetarchive.ipac.caltech.edu/docs/API_PS_columns.html)

Collection will read the JavaScript-rendered table with Selenium, without direct
API/TAP requests or CSV downloads. `assessment/` contains earlier feasibility
scripts and sample evidence, not a completed pipeline.

## Database schema

`sql/schema.sql` creates a `planets` table with one record per planet.

| Columns | Purpose |
| --- | --- |
| `planet_name` | Unique, nonempty planet name; primary key |
| `host_name` | Host name |
| `discovery_method`, `discovery_facility`, `discovery_year` | Discovery details |
| `star_count`, `planet_count` | Numbers of stars and planets in the system |
| `controversial_flag` | NASA's 0/1 controversy flag |
| `orbital_period_days`, `radius_earth`, `distance_pc` | Measurements in days, Earth radii and parsecs |
| Each measurement's `_qualifier` | `=`, `<` or `>`; null when the measurement is missing |
| Each measurement's `_raw` | Displayed text, including uncertainty information |
| `collected_at_utc` | Collection timestamp |

Missing measurements remain `NULL`; zero is a value, not a missing-value marker.
The extra qualifier and text columns prevent an upper limit or uncertainty from
being lost when the central value is converted to a number. Cleaning must keep
these fields consistent; SQL constraints alone do not perform that work.

To create an empty database, run this in PowerShell from `Final` with Python installed:

```powershell
python -c "from pathlib import Path; import sqlite3; Path('data').mkdir(exist_ok=True); db=sqlite3.connect('data/output.db'); db.executescript(Path('sql/schema.sql').read_text()); db.close()"
```

This creates the structure only; it does not collect or insert NASA records.
`CREATE TABLE IF NOT EXISTS` preserves an existing table and does not migrate an
older schema.

Next steps: verify the scraper, add cleaning and loading, then run the complete
Airflow DAG and prepare the report from actual results.
