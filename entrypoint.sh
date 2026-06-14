#!/bin/sh
set -e

export DEBUG="${DEBUG:-False}"

python manage.py migrate --noinput
python manage.py collectstatic --noinput

exec gunicorn backend.wsgi:application \
    --bind 0.0.0.0:8000 \
    --workers 2 \
    --access-logfile -