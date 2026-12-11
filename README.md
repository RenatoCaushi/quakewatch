# QuakeWatch

[![Tests](https://github.com/RenatoCaushi/quakewatch/actions/workflows/tests.yml/badge.svg)](https://github.com/RenatoCaushi/quakewatch/actions/workflows/tests.yml)

**Live demo:** https://earthquakewatch.onrender.com

A real-time earthquake dashboard built with Django. It imports the public USGS earthquake feed, shows it on a map and a chart, offers a JSON API, and emails registered users when a quake hits near a place they care about.

## Features
- **Live data:** a management command imports the USGS GeoJSON feed; a GitHub Actions schedule runs it every 15 minutes.
- **Dashboard:** filter by magnitude, period and place; interactive Leaflet map, quakes-per-day chart (Chart.js), latest quakes and summary stats.
- **Email alerts:** users sign up, draw a zone on a map (center + radius + minimum magnitude) and get an email for every new quake inside it. Each quake is emailed only once per zone, and failed emails are retried on the next run.
- **JSON API:** read-only, paginated, with the same filters as the website.
- **Admin:** earthquakes, alerts and sent notifications in the Django admin.

## Tech stack
Python 3.13 · Django 6.1 · Django REST Framework · PostgreSQL (SQLite locally) · Leaflet · Chart.js · GitHub Actions · Render

## Run locally
```bash
git clone https://github.com/RenatoCaushi/quakewatch.git
cd quakewatch
python -m venv myEnv
myEnv\Scripts\activate          # Windows  (macOS/Linux: source myEnv/bin/activate)
pip install -r requirements.txt
python manage.py migrate
python manage.py fetch_earthquakes
python manage.py runserver
```
Open http://127.0.0.1:8000/. Locally, alert emails are printed to the terminal instead of being sent.

## API
| Endpoint | Description |
|---|---|
| `GET /api/earthquakes/` | Earthquakes, newest first, 100 per page |
| `GET /api/earthquakes/<usgs_id>/` | A single earthquake |

Query parameters: `min_mag` (2.5, 3, 4, 5, 6), `days` (1, 7, 30), `q` (text in the place name), `page`, `page_size` (max 500). Values outside the options snap to the nearest lower one; the response's `filters` field shows what was applied.

```bash
curl "https://earthquakewatch.onrender.com/api/earthquakes/?min_mag=5&days=7&format=json"
```
```json
{
  "count": 42,
  "next": "…?page=2",
  "previous": null,
  "results": [
    {"usgs_id": "us6000uei4", "magnitude": 6.8, "place": "4 km ESE of Nueva Palestina, Mexico",
     "time": "2026-11-30T13:36:01.024000Z", "latitude": 16.475, "longitude": -93.598,
     "depth_km": 138.61, "url": "https://earthquake.usgs.gov/earthquakes/eventpage/us6000uei4"}
  ],
  "filters": {"min_mag": 5.0, "days": 7, "q": ""}
}
```
Anonymous clients are limited to 120 requests per minute.

## Importing data
```bash
python manage.py fetch_earthquakes --feed 2.5_day
```
| Option | Default | Meaning |
|---|---|---|
| `--feed` | `2.5_month` | Any [USGS summary feed](https://earthquake.usgs.gov/earthquakes/feed/v1.0/geojson.php), e.g. `2.5_week`, `4.5_month`, `all_day` |
| `--keep-days` | `35` | Delete quakes older than this many days (`0` keeps everything) |
| `--no-alerts` | – | Import without sending alert emails |

After importing, the command emails every active alert that matches a quake from the last 24 hours.

## Tests
```bash
python manage.py test
```
58 tests cover the dashboard filters, the API, sign-up/login, alert matching (distance, magnitude, time window, duplicates, failed sends), alert permissions, and the USGS import with a mocked feed. GitHub Actions runs them against PostgreSQL on every push and pull request.

## Deployment
- **Web service (Render):** build command `bash build.sh` (installs packages, `collectstatic`, `migrate`, loads data); start command `gunicorn config.wsgi`; Python version from `.python-version`.
- **Database:** PostgreSQL on [Neon](https://neon.tech), shared by the web service and the import job.
- **Scheduled import:** `.github/workflows/import.yml` runs `fetch_earthquakes --feed 2.5_day` on GitHub Actions (free for public repos), which also sends the alert emails.

### 15-minute trigger
GitHub's built-in `schedule` is best-effort and can fire only a few times a day, so an external scheduler starts the workflow through the GitHub API. The built-in schedule stays as a backup; overlapping runs queue up, and alerts are never emailed twice.

1. Create a fine-grained token at GitHub → Settings → Developer settings → Fine-grained tokens: repository access **only quakewatch**, permission **Actions: Read and write**. Note its expiry date; the trigger stops when it expires.
2. On [cron-job.org](https://cron-job.org), create a job running every 15 minutes:
   - **URL:** `https://api.github.com/repos/RenatoCaushi/quakewatch/actions/workflows/import.yml/dispatches`
   - **Method:** `POST`, **body:** `{"ref":"main"}`
   - **Headers:** `Authorization: Bearer <token>`, `Accept: application/vnd.github+json`, `X-GitHub-Api-Version: 2022-11-28`, `Content-Type: application/json`
3. Use the job's test run: GitHub answers `204 No Content`, and a new run appears on the Actions tab.

Environment variables:

| Variable | Required | Purpose |
|---|---|---|
| `SECRET_KEY` | yes | Django secret key |
| `DATABASE_URL` | yes | PostgreSQL connection string |
| `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD` | for alerts | SMTP server (e.g. Gmail with an app password, Brevo, Mailgun). Without `EMAIL_HOST`, emails go to the log. |
| `DEFAULT_FROM_EMAIL` | for alerts | Sender, e.g. `QuakeWatch <you@example.com>` |
| `DEBUG` | no | Off automatically on Render |

The scheduled import on GitHub Actions needs `DATABASE_URL` and the `EMAIL_*` / `DEFAULT_FROM_EMAIL` values as repository secrets (Settings → Secrets and variables → Actions). The web service on Render only needs `SECRET_KEY` and `DATABASE_URL`.

## Project structure
```
config/        settings and root URLs
earthquakes/   model, dashboard view, API, USGS import command
accounts/      sign-up, login, logout
alerts/        alert zones, matching + email sending, distance math
templates/     shared base layout and auth pages
```

## Data source
[USGS Earthquake Hazards Program](https://earthquake.usgs.gov/)
