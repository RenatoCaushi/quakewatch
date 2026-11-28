#!/usr/bin/env bash
# Render build script. In Render → Settings → Build Command, put:  bash build.sh
set -o errexit

pip install -r requirements.txt
python manage.py collectstatic --no-input
python manage.py migrate
# Load fresh data on every deploy; don't fail the deploy if USGS is briefly down.
python manage.py fetch_earthquakes --feed 2.5_month || echo "USGS fetch failed, continuing deploy"
