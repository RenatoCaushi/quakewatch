# QuakeWatch

**Live demo:** https://earthquakewatch.onrender.com

Dashboard tërmetesh në kohë reale me Django. Të dhënat vijnë nga API-ja publike e USGS.

## Funksionet
- Marrje automatike e tërmeteve nga USGS (`fetch_earthquakes`)
- Filtra sipas magnitudës, periudhës dhe vendit
- Hartë interaktive (Leaflet) me pika sipas magnitudës
- Grafik me tërmetet për ditë (Chart.js)
- Panel administrimi në Django Admin

## Teknologjitë
Python, Django, SQLite/PostgreSQL, Leaflet, Chart.js, USGS GeoJSON API

## Instalimi
```bash
git clone https://github.com/RenatoCaushi/quakewatch.git
cd quakewatch
python -m venv myEnv
myEnv\Scripts\activate        # Windows
pip install -r requirements.txt
python manage.py migrate
python manage.py fetch_earthquakes
python manage.py runserver
```
Hape http://127.0.0.1:8000/

## Përditësimi i të dhënave
`python manage.py fetch_earthquakes --feed 2.5_week`

Komanda fshin gjithashtu tërmetet më të vjetra se 35 ditë (faqja tregon maksimumi 30). Për t'i mbajtur të gjitha: `--keep-days 0`.

## Testet
```bash
python manage.py test
```
Testet mbulojnë filtrat, parametrat e gabuar, grafikun ditor dhe komandën `fetch_earthquakes` (me USGS të simuluar, pa internet).

## Deploy në Render
- **Build Command:** `bash build.sh` (instalon paketat, `collectstatic`, `migrate`, merr të dhënat)
- **Start Command:** `gunicorn config.wsgi`
- **Python:** versioni merret nga `.python-version` (3.13).
- **Environment:** `SECRET_KEY` (i detyrueshëm), `DATABASE_URL` (PostgreSQL). `DEBUG` është i fikur automatikisht në Render.
- **Përditësim automatik:** një Render Cron Job që ekzekuton `python manage.py fetch_earthquakes --feed 2.5_day` çdo 15 minuta.

## Burimi i të dhënave
USGS Earthquake Hazards Program
