# Exoplanet catalogue: discoveries from 2025

This project uses Selenium to collect the NASA Exoplanet Archive's PSCompPars
table, cleans the records and stores them in SQLite. It takes all planets shown
for **Discovery Year = 2025**. One complete year gives a clear selection rule
and keeps the live demonstration manageable; the whole archive is outside this scope.

Source: [interactive table](https://exoplanetarchive.ipac.caltech.edu/cgi-bin/TblView/nph-tblView?app=ExoTbls&config=PSCompPars)
and [column definitions](https://exoplanetarchive.ipac.caltech.edu/docs/API_PS_columns.html).
The browser enters the year filter, scrolls the grid and reads rendered DOM
cells. It does not collect through API/TAP requests or CSV downloads.

## Files and execution order

| File | Job |
| --- | --- |
| `main.py` | Run the three stages manually |
| `src/scraper.py` | Filter the page, wait for new rows and save raw observations |
| `src/cleaner.py` | Normalize text, convert numbers, remove repeated observations and check the selected year |
| `src/loader.py` | Replace the SQLite table in one transaction and compare stored values with cleaned input |
| `sql/schema.sql` | Define the table and its constraints |
| `dags/airflow_dag.py` | Call the same three functions as separate Airflow tasks |
| `compose.yaml`, `Dockerfile` | Run Airflow and a Chrome browser locally in Docker |
| `tests/test_pipeline.py` | Check parsing, duplicates, scope and safe database updates using synthetic records |

The DAG calls the same functions in this order: `scraping → cleaning → loading`.
Each task passes its run folder path to the next task. The records stay in files,
so the DAG does not need a second implementation of the processing logic.

## Manual run

Install Python and Google Chrome, then open PowerShell in `Final`:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python main.py
python -m unittest discover -s tests -v
```

On the first run, Selenium may download a driver that matches Chrome. The
default year is 2025. To select 2024, use `python main.py --year 2024`; this
replaces the database with the 2024 catalogue. Collection must be complete and
produce at least 200 cleaned records before it can replace the database.

If the browser cannot start or collection fails, the error is saved in
`FAILED.json` in the run folder. The exception stops the later stages and lets
Airflow retry the task. All eleven tests passed in Windows and Docker on
2 December 2026. They check browser errors and database rollback, including a
failed final SQLite integrity check. Browser-error tests use a simulated browser
and do not contact NASA.

## Data and cleaning choices

`data/runs/<UTC timestamp>/` contains `raw.json`, `collection.json`, `cleaned.json`,
`cleaning.json`, `loading.json` and a table screenshot. `data/output.db` contains
the latest successful selected-year catalogue in the `planets` table.

Scrolling reads some rows more than once. Cleaning keeps one record per planet
name and raises an error if copies disagree. These repeats come from collection;
they do not mean NASA lists a planet twice. Whitespace is normalized while names
and discovery categories are preserved.

Missing measurements become `NULL`, while real zeros remain zero. The displayed
uncertainty text is kept, and missing values are not filled with an average.
Loading replaces the database rows in one transaction. An insertion error rolls
back the change, and loading the same data again adds no duplicates.

| Column | SQLite type | Meaning and missing-value rule |
| --- | --- | --- |
| `planet_name` | TEXT | Non-empty primary key; planet identifier |
| `host_name` | TEXT | Required host name |
| `discovery_method` | TEXT | Required discovery method |
| `discovery_facility` | TEXT | Required discovery facility |
| `star_count` | INTEGER | Required system star count, at least 0 |
| `planet_count` | INTEGER | Required system planet count, at least 1 |
| `discovery_year` | INTEGER | Required selected discovery year; checked during cleaning |
| `controversial_flag` | INTEGER | Required NASA controversy flag: 0 or 1 |
| `orbital_period_days` | REAL | Non-negative orbital period in days; NULL if missing |
| `orbital_period_days_qualifier` | TEXT | `=`, `<` or `>`; NULL if the period is missing |
| `orbital_period_days_raw` | TEXT | Normalized displayed period and uncertainty; empty if missing |
| `radius_earth` | REAL | Non-negative radius in Earth radii; NULL if missing |
| `radius_earth_qualifier` | TEXT | `=`, `<` or `>`; NULL if the radius is missing |
| `radius_earth_raw` | TEXT | Normalized displayed radius and uncertainty; empty if missing |
| `distance_pc` | REAL | Non-negative distance in parsecs; NULL if missing |
| `distance_pc_qualifier` | TEXT | `=`, `<` or `>`; NULL if the distance is missing |
| `distance_pc_raw` | TEXT | Normalized displayed distance and uncertainty; empty if missing |
| `collected_at_utc` | TEXT | Required ISO 8601 timestamp of completed collection, with UTC offset |

The original displayed cells remain in `raw.json`. The measurement `_raw`
columns retain normalized display text; they are not replacements for that file.
For example, GJ 508.2 b has period `>5300`: the value is 5300.0, the qualifier
is `>` and the raw display is `>5300`. This is a lower bound, not an exact period.

SQLite constraints do not replace cleaning. `CREATE TABLE IF NOT EXISTS` creates
the table but does not migrate an existing table to a changed schema.

## Airflow

The local Docker setup uses Airflow's development `standalone` mode and a
separate Selenium Chrome container. The DAG schedules a run at 00:00 UTC each
day, disables historical catchup, allows one active run and retries a failed
task twice with a one-minute delay. The browser's own requests are part of normal
page rendering; the Python collector reads the DOM through Selenium.

Start Docker Desktop, then run from `Final`:

```powershell
docker compose up -d --build
docker compose exec airflow airflow dags list
docker compose exec airflow airflow dags unpause exoplanet_catalogue
docker compose exec airflow airflow dags list-runs exoplanet_catalogue --output json
```

Docker needs time to download and build images on the first startup. Wait for
`exoplanet_catalogue` to appear in `airflow dags list`, then unpause it. Airflow
follows the daily timetable. Restarting the containers does not necessarily
start another run immediately.

Open `http://localhost:8080`, log in as `admin`, then open the DAG and its task
logs. To read the generated local password in your own terminal:

```powershell
docker compose exec airflow cat /opt/airflow/simple_auth_manager_passwords.json.generated
```

Keep that password file out of the repository. For an intentional manual test,
use `docker compose exec airflow airflow dags trigger exoplanet_catalogue`.
Manual tests are separate from the automatic daily schedule.
Use `docker compose stop` to stop the containers without deleting their state.

## Verified result

The scheduled run completed on 2 December 2026 (Asia/Qyzylorda), with actual
execution from 21:24:51 to 21:25:58 UTC on 1 December. It collected 2,859 row
observations, removed 2,613 scrolling overlaps and stored 246 unique planets.
All three tasks succeeded on their first attempt. Missing values remained in
28 orbital periods, 3 radii and 2 distances; one orbital period was a lower bound.
These are field-level missing counts and can overlap across planets.

Every stored value matched the cleaned JSON. A separate replay of the saved raw
data produced the same cleaned records. Loading them twice into a temporary
database left 246 rows and 246 distinct names, with SQLite integrity reported as
`ok`. All 11 tests passed in both Windows and Docker. Browser failures are
simulated in the tests; the scheduled-run evidence shows successful live scraping.

The report and slides describe `data/runs/20261201T212459580383Z/`.
Its DAG status, task states, three original task logs and stored-value comparison
are in `data/evidence/20261201T212459580383Z/`.

The current `data/output.db` matches the later successful collection in
`data/runs/20261202T074857587977Z/`, completed at 07:49:50 UTC on 2 December 2026.
It contains the same 246 planets and measurement values, with a later collection
timestamp. It also has 2,859 observations and 2,613 overlaps. Both run folders
are included so the report evidence and current database can be checked.
Other earlier experiments are kept locally; scrolling overlaps can vary between runs.

The live table is not a simultaneous scientific snapshot, and PSCompPars can
combine parameters from different studies. This dataset describes 2025
discoveries only. Source counts can change, and a changed page layout can require
selector maintenance. A fresh installation on another computer has not been
demonstrated. The earlier pilot is separate from the submission files.

## Report and presentation

- [Report (PDF)](report/project_report.pdf)
- [Editable report (Word)](report/project_report.docx)
- [Presentation (PowerPoint, 8 slides)](presentation/project_presentation.pptx)
- [Presentation (PDF)](presentation/project_presentation.pdf)

Speaker notes in PowerPoint provide explanation prompts and sources. The report
covers collection, cleaning, SQLite updates, scheduling, results and limitations.
The title page includes the student name and ID.

## References used for implementation patterns

- [Selenium explicit waits and Python examples](https://www.selenium.dev/documentation/webdriver/waits/): wait for an observable page change.
- [Apache Airflow's minimal DAG on GitHub](https://github.com/apache/airflow/blob/main/airflow-core/src/airflow/example_dags/example_simplest_dag.py): small tasks defined with decorators.
- [Airflow TaskFlow tutorial](https://airflow.apache.org/docs/apache-airflow/stable/tutorial/taskflow.html): pass task results to express dependencies.
- [Airflow standalone quick start](https://airflow.apache.org/docs/apache-airflow/stable/start.html) and [Selenium Docker repository](https://github.com/SeleniumHQ/docker-selenium): local runtime setup.
