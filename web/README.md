# Metrics dashboard

A Flask app that shows the results of the last `python metrics.py` run. It reads `summary.parquet` and `detail.parquet`. It never runs a metric and doesn't need posture's source files.

Started with `--admin`, it also has pages that set up posture's collectors.

## Quick start

```bash
python metrics.py        # from the repo root, to write the results
python dashboard.py      # http://127.0.0.1:5000
python dashboard.py --admin   # with the collector pages
```

## Pages

Where several `.sql` files share a `metric_id`, the dashboard shows them as one metric and adds up their compliant and total resources.

| Page | Address | Shows |
|------|---------|-------|
| Overview | `/` | The weighted score, its trend by day, how many metrics have each status, and a score for each domain, weakest first. Click a domain to open it, or a status to list its metrics |
| Domain | `/domain/<name>`, such as `/domain/user-security` | The same for one domain, with its metrics and their scores. Click a status to show only those metrics, and again to show all |
| Metric list | `/metrics` | The metrics with one status or tag, across every domain. Opened from a status on the overview or a tag on a metric |
| Metric | `/metric/<metric_id>` | The score, trend, description, each file's score where there are several, and every resource. Filter by compliance or text, and sort by any column |

All but the metric page can be filtered by type and tags. With several tags chosen, a metric needs only one of them.

The gauges, score tracks and trend use the same [three red, amber and green blocks](../metrics/README.md#scores) as `metrics.py`. They are SVG drawn on the server.

The trend comes from the daily history in `summary.parquet`, so it needs runs on at least two days to draw a line. It shows the last 14 days up to the latest run, or 30, 90, 180 or 365 days, or all time (`?days=`).

Only metrics that returned rows are in the results, so skipped and failed metrics aren't shown.

## Collector settings

`python dashboard.py --admin` adds a Collectors page at `/admin/`. It lists the collectors with something saved, and **Add collector** lists every source posture has. Saved values go to `.env` in clear text, and secrets are never shown again.

The pages have no sign-in, so with `--admin` the app listens on `127.0.0.1` only, whatever `DASHBOARD_HOST` says, and Flask debug mode is off. Without the flag the pages don't exist, and there is no environment variable that turns them on, so a server running `dashboard:app` never has them.

### Collector health

A collector's page has a **Tables** tab, showing the age of each table's parquet file and a box that is ticked while it is collected. Unticked tables are saved in `POSTURE_EXCLUDE`, so `posturecollect` skips them and they don't count towards health. Click a table that has been collected to page through its rows.

The collector takes the status of its worst table: never collected, stale (older than `COLLECTOR_STALE_HOURS`) or fresh. Age can't say why a table is old. `posturecollect` keeps the old file when a table fails, and also when it returns no records.

### Collecting

While `python dashboard.py --admin` is running, it runs `collect.py`, which runs `posturecollect` and then `metrics.py`:

- once a day, just after midnight UTC, and at start-up if neither the last full run nor the files themselves are from today (UTC)
- for one collector, as soon as its required credentials are saved or changed
- when you press **Run now** or **Run all now**

**Run metrics** on the Metrics page runs `metrics.py` on its own (`collect.py --metrics-only`).

During a run a collector shows **Queued** until it starts and **Running** while it is being collected, as read from the run's log.

Runs go one at a time, and each reads `.env` as it is then. **Last run** shows the log. Nothing is collected while the dashboard is stopped: to cover that, have a task scheduler run `python collect.py`. A lock stops it overlapping a run from the dashboard.

## Metric editor

`python dashboard.py --admin` also serves `/admin/metrics/`, which lists every file in `METRICS_PATH` and edits it. The list filters by domain, and by With data, No data or In error (failed in the last `metrics.py` run, as recorded in `errors.json`). **Save** overwrites the `.sql` file. An inactive metric has `active: false` in its front matter, and `metrics.py` leaves it out unless you name it with `--metric`.

**Run** executes what is in the editor, saved or not, as a single `SELECT` that can read the collected parquet files and nothing else on the machine.

## Configuration

Read from the environment or the repository's `.env`.

| Variable | Default | Purpose |
|----------|---------|---------|
| `METRICS_OUTPUT` | `data` | Folder holding the result files; relative to the repository root |
| `DASHBOARD_PAGE_SIZE` | `50` | Rows per page on a metric |
| `DASHBOARD_HOST` | `127.0.0.1` | Address to listen on |
| `DASHBOARD_PORT` | `5000` | Port to listen on |
| `FLASK_DEBUG` | `false` | Flask debug mode |
| `DASHBOARD_SECRET_KEY` | random per process | Signs flash messages |
| `METRICS_PATH` | `metrics` | Folder of metric files that `metrics.py` runs and the editor overwrites |
| `ADMIN_ENV_FILE` | `.env` | File the collector pages read and write |
| `COLLECTOR_STALE_HOURS` | `26` | Age at which a table is stale |

There is no sign-in, so keep it on your own machine or behind something that authenticates.

## Layout

| Path | Purpose |
|------|---------|
| `../dashboard.py` | What you run: loads `.env` and starts the app |
| `config.py` | Settings from the environment |
| `results.py` | Reads the parquet files |
| `scorecard.py`, `detail.py` | Scoring, filtering and paging |
| `charts.py` | Works out the positions for the gauge and trend |
| `routes.py`, `templates/`, `static/` | The pages |
| `admin/`, `templates/admin/` | The collector pages and the metric editor |
| `../collect.py` | Runs `posturecollect` and then `metrics.py` |
| `../env_store.py` | Reads and writes the collector settings |

Tests are in `tests/test_dashboard.py`, `tests/test_admin.py`, `tests/test_collect.py` and `tests/test_metric_editor.py`.
